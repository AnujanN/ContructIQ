"""Cross-check offline matching metrics with known ranks and no-match decisions."""

import pytest

from app.matching import Candidate, Results
from evaluation.baseline import Case, check_cases, evaluate, markdown, metrics, outcome, read_fixed

TYPE = "material_reference_rate"


def example(expected="A"):
    return Case(
        id="test",
        description="Steel",
        unit="kg",
        rate_type=TYPE,
        expected=expected,
        reason="Test label",
    )


def score(expected, *codes):
    candidates = [
        Candidate(
            code=c,
            description="Steel",
            unit="kg",
            page=1,
            score=0.5,
            shared_terms=["steel"],
            warnings=[],
        )
        for c in codes
    ]
    return outcome(example(expected), Results(candidates=candidates, excluded={}))


def test_rank_metrics_count_misses_and_separate_negatives():
    rows = [
        score("A", "A"),
        score("A", "B", "A"),
        score("A", "B", "C", "A"),
        score("A"),
        score("NONE"),
        score("NONE", "B"),
        score("AMBIGUOUS", "B"),
        score("AMBIGUOUS"),
    ]
    result = metrics(rows)
    assert result["precision_at_1"] == 1 / 4
    assert result["recall_at_3"] == 3 / 4
    assert result["mrr_at_3"] == pytest.approx((1 + 1 / 2 + 1 / 3) / 4, abs=1e-6)
    assert result["no_match_rejection_rate"] == 1 / 2
    assert result["ambiguous_with_candidates"] == 1
    assert result["abstention_rate"] == 3 / 8
    assert result["review_rate"] == 5 / 8
    assert result["auto_accept_precision"] is None


def test_absent_denominators_stay_undefined():
    result = metrics([score("AMBIGUOUS")])
    for name in ("precision_at_1", "mrr_at_3", "recall_at_3", "no_match_rejection_rate"):
        assert result[name] is None


def test_split_overlap_and_invalid_positive_labels_are_rejected():
    refs = [{"code": "A", "unit": "kg"}]
    seen = set()
    check_cases([example()], refs, TYPE, seen)
    repeat = example().model_copy(
        update={"id": "other", "unit": "kilogram", "description": " STEEL "}
    )
    with pytest.raises(ValueError, match="Repeated"):
        check_cases([repeat], refs, TYPE, seen)
    with pytest.raises(ValueError, match="Incompatible"):
        check_cases([example("unknown")], refs, TYPE, set())


def test_tampered_input_fails_before_scoring(tmp_path):
    path = tmp_path / "cases.csv"
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="Snapshot mismatch"):
        read_fixed(path, {path.name: "0" * 64})


def test_snapshot_repeats_with_full_coverage():
    report = evaluate()
    assert evaluate() == report
    assert report["method"] == "tfidf-cosine-v1"
    assert report["splits"]["development"]["metrics"]["queries"] == 10
    held_out = report["splits"]["held_out"]
    assert held_out["references"] == 16
    assert len(held_out["cases"]) == 22
    assert held_out["metrics"]["positive_queries"] == 12
    assert held_out["metrics"]["no_match_queries"] == 6
    assert held_out["metrics"]["ambiguous_queries"] == 4
    assert "MRR@3" in markdown(report)
