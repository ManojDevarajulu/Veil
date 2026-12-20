from evals.notes import DECOYS, generate, layout_names, planted, planted_with_layout
from evals.run import score
from veil.types import Category, Span


def test_same_seed_gives_same_notes():
    assert generate(3, 20, held_out=False) == generate(3, 20, held_out=False)
    assert generate(3, 20, held_out=False) != generate(4, 20, held_out=False)


def test_each_planted_span_matches_its_text():
    for held_out in (False, True):
        for text, items in planted(5, 40, held_out=held_out):
            assert items
            for span, value in items:
                assert text[span.start:span.end] == value
                assert value == value.strip()


def test_held_out_layouts_differ_from_the_rest():
    assert set(layout_names(False)).isdisjoint(layout_names(True))
    used_dev = {layout for layout, _, _ in planted_with_layout(9, 60, held_out=False)}
    used_held = {layout for layout, _, _ in planted_with_layout(9, 60, held_out=True)}
    assert used_dev == set(layout_names(False)) and used_held == set(layout_names(True))


def test_notes_put_medical_eponyms_beside_a_doctor_of_that_name():
    notes = [text for text, _ in generate(1, 200, held_out=False)]
    both = [t for t in notes if "Parkinson's disease" in t and "Dr. Parkinson" in t]
    assert both
    for text, spans in generate(1, 200, held_out=False):
        for decoy in DECOYS:
            i = text.find(decoy)
            if i >= 0:
                assert not any(s.start < i + len(decoy) and i < s.end for s in spans), "a disease name is not an identifier"


def test_one_missed_name_is_a_leak():
    truth = [[Span(0, 4, Category.NAME, 1.0, "rules"), Span(10, 20, Category.DATE, 1.0, "rules")]]
    found = [[Span(10, 20, Category.DATE, 0.9, "rules")]]
    result = score(truth, found)
    assert result["notes_with_leak"] == 1.0
    assert result["recall"][Category.NAME.value] == 0.0
    assert result["recall"][Category.DATE.value] == 1.0


def test_full_catch_is_no_leak_and_false_finds_lower_precision():
    truth = [[Span(0, 4, Category.NAME, 1.0, "rules")]]
    found = [[Span(0, 4, Category.NAME, 0.9, "model"), Span(30, 35, Category.NAME, 0.9, "model")]]
    result = score(truth, found)
    assert result["notes_with_leak"] == 0.0
    assert result["precision"][Category.NAME.value] == 0.5


def test_partial_cover_still_leaks():
    truth = [[Span(0, 10, Category.NAME, 1.0, "rules")]]
    found = [[Span(0, 4, Category.NAME, 0.9, "model")]]
    assert score(truth, found)["notes_with_leak"] == 1.0
