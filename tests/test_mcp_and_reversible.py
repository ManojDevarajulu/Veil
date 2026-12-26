"""Tests for Veil's reversible redaction helpers and zero-dependency MCP server."""

from __future__ import annotations

import json

import pytest

from veil import mcp_server
from veil.reversible import audit_summary, redact_reversible, restore
from veil.rules import detect_rules
from veil.service import Pipeline
from veil.types import Category, Finding


def _rules_only_loader() -> tuple[Pipeline, str]:
    return Pipeline(detect_rules, lambda _text: []), "rules-only"


def test_reversible_round_trip_is_byte_exact() -> None:
    text = (
        "Patient: Alice Carter (MRN: 123456) called 555-234-5678 and emailed "
        "alice@example.org. Follow up with Alice Carter."
    )
    pipeline, _ = _rules_only_loader()
    findings = pipeline.find(text)
    result = redact_reversible(text, findings)

    assert "Alice Carter" not in result.redacted_text
    assert "555-234-5678" not in result.redacted_text
    assert "alice@example.org" not in result.redacted_text
    assert result.token_map

    restored, count = restore(result.redacted_text, result.token_map)
    assert restored == text
    assert count >= len(result.token_map)


def test_restore_handles_double_digit_tokens_without_collision() -> None:
    token_map = {f"[NAME_{i}]": f"Person {i}" for i in range(1, 12)}
    reply = "Summary for [NAME_1] and [NAME_10] and [NAME_11]."
    restored, count = restore(reply, token_map)
    assert restored == "Summary for Person 1 and Person 10 and Person 11."
    assert count == 3


def test_audit_summary_never_contains_raw_phi() -> None:
    text = "Patient: Alice Carter, SSN 123-45-6789, alice@example.org."
    pipeline, _ = _rules_only_loader()
    findings = pipeline.find(text)
    summary = audit_summary(text, findings)
    serialized = json.dumps(summary)
    assert "Alice Carter" not in serialized
    assert "123-45-6789" not in serialized
    assert "alice@example.org" not in serialized
    assert len(str(summary["sha256"])) == 64
    assert summary["total_findings"] == len(findings)


def test_redact_reversible_rejects_overlapping_findings() -> None:
    overlapping = [
        Finding.make(0, 5, Category.NAME, needs_review=False, reason="r", sources=("rules",)),
        Finding.make(3, 8, Category.NAME, needs_review=False, reason="r", sources=("rules",)),
    ]
    with pytest.raises(ValueError, match="overlap"):
        redact_reversible("0123456789", overlapping)


def test_mcp_initialize_and_tools_list() -> None:
    init_reply = mcp_server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init_reply is not None
    assert init_reply["result"]["serverInfo"]["name"] == "veil-mcp"

    list_reply = mcp_server.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert list_reply is not None
    names = {t["name"] for t in list_reply["result"]["tools"]}
    assert names == {"veil_detect", "veil_redact", "veil_restore", "veil_audit"}

    assert mcp_server.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None


def test_mcp_redact_and_restore_round_trip() -> None:
    note = "Patient: Jane Doe, email jane@example.com, phone 555-010-9999."
    redact_msg = {
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {"name": "veil_redact", "arguments": {"text": note}},
    }
    reply = mcp_server.handle_message(redact_msg, pipeline_loader=_rules_only_loader)
    assert reply is not None
    assert reply["result"]["isError"] is False
    data = json.loads(reply["result"]["content"][0]["text"])
    assert "jane@example.com" not in data["redacted_text"]
    assert data["token_map"]

    restore_msg = {
        "jsonrpc": "2.0",
        "id": 4,
        "method": "tools/call",
        "params": {
            "name": "veil_restore",
            "arguments": {"text": data["redacted_text"], "token_map": data["token_map"]},
        },
    }
    restore_reply = mcp_server.handle_message(restore_msg, pipeline_loader=_rules_only_loader)
    assert restore_reply is not None
    restored = json.loads(restore_reply["result"]["content"][0]["text"])
    assert restored["restored_text"] == note


def test_mcp_strict_review_blocks_ambiguous_spans() -> None:
    from veil.types import Span

    def uncertain_model(_text: str) -> list[Span]:
        return [Span(0, 5, Category.NAME, 0.60, "model")]

    def uncertain_loader() -> tuple[Pipeline, str]:
        return Pipeline(lambda _text: [], uncertain_model), "rules+model"

    payload, is_error = mcp_server.call_tool(
        "veil_redact",
        {"text": "Patel came in today.", "strict_review": True},
        pipeline_loader=uncertain_loader,
    )
    assert is_error is True
    assert payload["blocked"] is True
    assert "redacted_text" not in payload
    assert payload["needs_review_count"] == 1


def test_mcp_fails_closed_when_detector_raises() -> None:
    def broken(_text: str):
        raise RuntimeError("detector crashed")

    def broken_loader():
        return Pipeline(broken, lambda _text: []), "broken"

    payload, is_error = mcp_server.call_tool(
        "veil_redact",
        {"text": "SECRET_PHI_VALUE"},
        pipeline_loader=broken_loader,
    )
    assert is_error is True
    assert payload["blocked"] is True
    assert "SECRET_PHI_VALUE" not in json.dumps(payload)
