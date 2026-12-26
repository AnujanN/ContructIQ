from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import references
from app.main import app, settings
from app.matching import MatchRequest, rank

MATERIAL = "material_reference_rate"
STEEL = "Reinforcement steel bars 12mm"


def row(code, description, unit="kg"):
    return {
        "code": code,
        "description": description,
        "unit": unit,
        "page": 2,
        "rate_type": MATERIAL,
    }


def search(rows, description=STEEL, unit="kilogram", k=3):
    return rank(
        MatchRequest(description=description, unit=unit, rate_type=MATERIAL, k=k), MATERIAL, rows
    )


def test_reordered_terms_spacing_and_contextual_alias():
    result = search(
        [
            row("A", "12 mm steel reinforcement rods"),
            row("B", "16mm steel reinforcement bars"),
            row("C", STEEL, "m"),
            row("D", "12mm plywood"),
        ]
    )
    assert [r.code for r in result.candidates] == ["A"]
    first = result.candidates[0]
    assert first.score == 1
    assert first.status == "needs_review"
    assert first.shared_terms == ["12mm", "bar", "reinforcement", "steel"]
    assert result.excluded == {"specification": 1, "unit": 1, "wording": 1}


def test_ranking_stable_on_ties_and_missing_spec_requires_review():
    rows = [row("Z", "steel"), row("B", STEEL), row("A", STEEL)]
    assert [r.code for r in search(rows, k=2).candidates] == ["A", "B"]
    result = search(rows).candidates
    assert result[2].warnings and result[2].score < result[0].score


@pytest.mark.parametrize(
    ("description", "unit"),
    [
        ("steel bars 12.5mm", "kg"),
        ("demo only", "kg"),
        ("12mm", "kg"),
        ("steel", "unknown"),
    ],
)
def test_abstention(description, unit):
    assert not search([row("A", STEEL)], description, unit).candidates


def test_endpoint_uses_stored_type_and_rejects_bad_input(monkeypatch):
    monkeypatch.setattr(references, "rates", lambda _: [row("A", STEEL)])
    path = f"/api/v1/local/references/{uuid4()}/matches"
    body = {"description": STEEL, "unit": "kg", "rate_type": "schedule_work_item_rate"}
    with TestClient(app) as client:
        result = client.post(path, json=body).json()
        assert result["excluded"] == {"rate_type": 1}
        assert result["candidates"] == []
        assert client.post(path, json={**body, "k": 11}).status_code == 422
        response = client.post(path, json={**body, "rate_type": MATERIAL})
        assert response.json()["candidates"][0]["code"] == "A"
        monkeypatch.setattr(settings, "local_workbench_enabled", False)
        assert client.post(path, json=body).status_code == 404
