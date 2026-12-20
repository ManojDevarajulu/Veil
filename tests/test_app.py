import logging
import re
import socket
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from veil.app import create_app
from veil.types import Category, Span

NOTE = "Patient Mary Jones seen. Ref 908172. Nurse said fine."
SECRET = "Mary Jones"


def fake_rules(text):
    i = text.find(SECRET)
    return [Span(i, i + len(SECRET), Category.NAME, 0.85, "rules")] if i >= 0 else []


def fake_model(text):
    i = text.find("Nurse")
    return [Span(i, i + 5, Category.OCCUPATION, 0.6, "model")] if i >= 0 else []


@pytest.fixture
def client():
    return TestClient(create_app(rules=fake_rules, model=fake_model))


def redact(client, text=NOTE, profile="us"):
    r = client.post("/api/redact", json={"text": text, "profile": profile})
    assert r.status_code == 200, r.text
    return r.json()


def test_redact_returns_findings_output_and_label(client):
    body = redact(client)
    assert "[NAME]" in body["output"] and SECRET not in body["output"]
    assert body["label"] == "Safe Harbor identifiers removed where detected"
    review = [f for f in body["findings"] if f["needs_review"]]
    assert {f["category"] for f in review} == {"OTHER_ID", "OCCUPATION"}
    assert all(set(f["sources"]) <= {"rules", "model"} for f in body["findings"])


def test_eu_label(client):
    assert redact(client, profile="eu")["label"] == "De-identified, still treat as personal data"


def test_export_is_blocked_while_undecided(client):
    review = [f for f in redact(client)["findings"] if f["needs_review"]]
    partial = {review[0]["id"]: "remove"}
    r = client.post("/api/export", json={"text": NOTE, "profile": "us", "decisions": partial, "added": []})
    assert r.status_code == 409
    assert SECRET not in r.text


def decide_all(client, choice, profile="us"):
    return {f["id"]: choice for f in redact(client, profile=profile)["findings"] if f["needs_review"]}


def test_keep_leaves_the_value_in(client):
    r = client.post("/api/export", json={"text": NOTE, "profile": "us", "decisions": decide_all(client, "keep"), "added": []})
    assert r.status_code == 200
    out = r.json()["output"]
    assert "908172" in out and "[NAME]" in out


def test_remove_takes_the_value_out(client):
    r = client.post("/api/export", json={"text": NOTE, "profile": "eu", "decisions": decide_all(client, "remove", "eu"), "added": []})
    out = r.json()["output"]
    assert "908172" not in out and "Nurse" not in out and "[NAME_1]" in out


def test_added_span_is_removed(client):
    start = NOTE.index("fine")
    added = [{"start": start, "end": start + 4, "category": "OTHER_ID"}]
    r = client.post("/api/export", json={"text": NOTE, "profile": "us", "decisions": decide_all(client, "keep"), "added": added})
    assert r.status_code == 200
    assert r.json()["output"].endswith("said [OTHER_ID].")


def test_added_span_outside_the_text_is_rejected(client):
    added = [{"start": 0, "end": len(NOTE) + 5, "category": "NAME"}]
    r = client.post("/api/export", json={"text": NOTE, "profile": "us", "decisions": decide_all(client, "keep"), "added": added})
    assert r.status_code == 422
    assert SECRET not in r.text


@pytest.mark.parametrize("text", ["", "   ", "\r\n\t"])
def test_empty_note_gives_no_findings(client, text):
    body = redact(client, text=text)
    assert body["findings"] == [] and body["output"] == text


def test_too_long_note_is_rejected_without_echo(client):
    text = SECRET + "x" * 100_001
    r = client.post("/api/redact", json={"text": text, "profile": "us"})
    assert r.status_code == 422
    assert SECRET not in r.text


def test_bad_profile_error_does_not_echo_the_note(client):
    r = client.post("/api/redact", json={"text": NOTE, "profile": "uk"})
    assert r.status_code == 422
    assert SECRET not in r.text and "uk" not in r.text


def test_note_never_reaches_the_logs(client, caplog, capsys):
    caplog.set_level(logging.DEBUG)
    redact(client)
    client.post("/api/redact", json={"text": NOTE, "profile": "uk"})
    client.post("/api/redact", json={"text": NOTE, "profile": "us", "extra": NOTE})
    client.post("/api/export", json={"text": NOTE, "profile": "us", "decisions": {}, "added": []})
    client.post("/api/export", content=NOTE.encode(), headers={"content-type": "application/json"})
    captured = capsys.readouterr()
    for out in (caplog.text, captured.out, captured.err):
        assert SECRET not in out


def test_replies_never_name_the_libraries(client):
    bodies = [
        client.post("/api/redact", json={"text": NOTE, "profile": "us"}).text,
        client.post("/api/redact", json={"text": NOTE, "profile": "x"}).text,
        client.post("/api/export", json={"text": NOTE, "profile": "us", "decisions": {}, "added": []}).text,
        client.post("/api/export", json={"text": NOTE, "profile": "us", "decisions": decide_all(client, "keep"), "added": []}).text,
    ]
    for body in bodies:
        assert "presidio" not in body.lower() and "openmed" not in body.lower()


def test_wrong_decision_value_is_rejected(client):
    decisions = {k: "maybe" for k in decide_all(client, "keep")}
    r = client.post("/api/export", json={"text": NOTE, "profile": "us", "decisions": decisions, "added": []})
    assert r.status_code == 422


def test_server_binds_to_localhost_only():
    from veil import app as app_module
    assert app_module.HOST == "127.0.0.1"


@pytest.mark.model
def test_redact_works_offline_with_real_detectors(monkeypatch):
    from veil.model import local_model_path
    from veil.rules import detect_rules

    local_model_path()  # the model must already be cached
    detect_rules("warm up")

    # Loopback stays open: on Windows the event loop itself uses a local socket pair.
    attempts = []
    real_connect, real_connect_ex = socket.socket.connect, socket.socket.connect_ex

    def outside(address):
        host = address[0] if isinstance(address, tuple) else str(address)
        return host not in ("127.0.0.1", "::1", "localhost")

    def guarded_connect(self, address):
        if outside(address):
            attempts.append(address)
            raise OSError("network blocked by test")
        return real_connect(self, address)

    def guarded_connect_ex(self, address):
        if outside(address):
            attempts.append(address)
            raise OSError("network blocked by test")
        return real_connect_ex(self, address)

    def refuse_create(address, *args, **kwargs):
        attempts.append(address)
        raise OSError("network blocked by test")

    monkeypatch.setattr(socket, "create_connection", refuse_create)
    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)
    client = TestClient(create_app())
    text = "Patient Mary Jones, MRN: 55812934, email jo@example.org, seen 03/04/2026."
    r = client.post("/api/redact", json={"text": text, "profile": "us"})
    assert r.status_code == 200
    body = r.json()
    for value in ("Mary Jones", "55812934", "jo@example.org", "03/04"):
        assert value not in body["output"]
    assert "presidio" not in r.text.lower() and "openmed" not in r.text.lower()
    assert attempts == []


FRONTEND_SRC = Path(__file__).parents[1] / "frontend" / "src"
HTML_SINKS = ("dangerouslySetInnerHTML", "innerHTML", "insertAdjacentHTML", "document.write")


@pytest.fixture
def built(client):
    """The page and every asset it loads, keyed by address."""
    page = client.get("/")
    assert page.status_code == 200, "build the interface first: make ui"
    paths = re.findall(r'(?:src|href)="(/assets/[^"]+)"', page.text)
    assert any(p.endswith(".js") for p in paths) and any(p.endswith(".css") for p in paths)
    return {"/": page, **{p: client.get(p) for p in paths}}


def test_page_and_assets_are_served_with_strict_headers(built):
    types = {".js": "text/javascript", ".css": "text/css", "/": "text/html"}
    for path, r in built.items():
        assert r.status_code == 200, path
        assert r.headers["x-content-type-options"] == "nosniff"
        policy = r.headers["content-security-policy"]
        assert "script-src 'self';" in policy and "frame-ancestors 'none'" in policy
        assert r.headers["content-type"].startswith(types[Path(path).suffix or "/"])


def test_page_has_no_inline_script(built):
    scripts = re.findall(r"<script([^>]*)>(.*?)</script>", built["/"].text, re.S)
    assert scripts and all("src=" in attrs and not body.strip() for attrs, body in scripts)


def test_built_interface_has_no_outside_addresses_sinks_or_claims(built):
    for path, r in built.items():
        text = r.text
        assert re.findall(r"https?://", text) == [], path
        assert [s for s in HTML_SINKS if s in text] == [], path
        lowered = text.lower().replace("<anonymous>", "")  # a stack-frame label inside React
        assert "presidio" not in lowered and "openmed" not in lowered, path
        for claim in ("hipaa compliant", "gdpr compliant", "anonymous", "anonymised", "anonymized"):
            assert claim not in lowered, (path, claim)


def test_every_built_file_is_clean_even_if_the_page_does_not_link_it():
    from veil.app import WEB

    for file in WEB.rglob("*"):
        if file.is_file():
            text = file.read_text(encoding="utf-8")
            assert not re.search(r"https?://", text) and not [s for s in HTML_SINKS if s in text], file.name


@pytest.mark.skipif(not FRONTEND_SRC.parent.exists(), reason="the image ships only the built interface")
def test_frontend_source_inserts_note_text_as_text_only():
    files = [f for f in FRONTEND_SRC.rglob("*") if f.suffix in (".ts", ".tsx", ".css")]
    assert files
    for file in files:
        text = file.read_text(encoding="utf-8")
        assert [s for s in HTML_SINKS if s in text] == [], file.name
        assert not re.search(r"https?://", text), file.name


def test_missing_build_is_reported(client, monkeypatch, tmp_path):
    from veil import app as app_module

    monkeypatch.setattr(app_module, "PAGE", tmp_path / "index.html")
    r = client.get("/")
    assert r.status_code == 503 and "make ui" in r.text


@pytest.mark.parametrize("ready", [True, False])
def test_health_says_whether_the_model_is_available(ready):
    client = TestClient(create_app(rules=fake_rules, model=fake_model, model_ready=lambda: ready))
    body = client.get("/api/health").json()
    assert body == {"status": "ok", "detectors": {"rules": True, "model": ready}}


def test_offsets_count_code_points_after_emoji(client):
    text = "\U0001F642 Patient Mary Jones \U0001FA7A seen, said fine."
    found = [f for f in redact(client, text=text)["findings"] if f["category"] == "NAME"]
    assert [text[f["start"] : f["end"]] for f in found] == [SECRET]
    assert found[0]["start"] == 10  # one per emoji, not two as in UTF-16
    start = text.index("fine")
    added = [{"start": start, "end": start + 4, "category": "OTHER_ID"}]
    decisions = {f["id"]: "keep" for f in redact(client, text=text)["findings"] if f["needs_review"]}
    r = client.post("/api/export", json={"text": text, "profile": "us", "decisions": decisions, "added": added})
    assert r.status_code == 200
    assert r.json()["output"] == "\U0001F642 Patient [NAME] \U0001FA7A seen, said [OTHER_ID]."


def test_export_accepts_more_than_ten_thousand_decisions(client):
    decisions = {f"{i}-{i + 1}": "keep" for i in range(20_000)}
    decisions.update(decide_all(client, "keep"))
    r = client.post("/api/export", json={"text": NOTE, "profile": "us", "decisions": decisions, "added": []})
    assert r.status_code == 200


def test_export_still_caps_decisions(client):
    decisions = {f"{i}-{i + 1}": "keep" for i in range(50_001)}
    r = client.post("/api/export", json={"text": NOTE, "profile": "us", "decisions": decisions, "added": []})
    assert r.status_code == 422


def test_remove_takes_out_a_kind_the_us_rules_would_keep(client):
    r = client.post("/api/export", json={"text": NOTE, "profile": "us", "decisions": decide_all(client, "remove"), "added": []})
    assert "Nurse" not in r.json()["output"]


@pytest.mark.parametrize("category,value", [("SENSITIVE_TRAIT", "fine"), ("OCCUPATION", "fine"), ("AGE", "54")])
def test_a_hand_marked_range_is_always_removed(client, category, value):
    text = f"Note: {value} today."
    start = text.index(value)
    added = [{"start": start, "end": start + len(value), "category": category}]
    r = client.post("/api/export", json={"text": text, "profile": "us", "decisions": {}, "added": added})
    assert value not in r.json()["output"]
