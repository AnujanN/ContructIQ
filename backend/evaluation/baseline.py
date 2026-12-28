"""Reproduce lexical retrieval metrics without a database or network connection."""

import csv
import hashlib
import io
import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from app.boq.parser import UNIT_ALIASES
from app.matching import MatchRequest, RateType, Results, rank
from app.reference_data import Source, extract, normalize, validate

BACKEND = Path(__file__).resolve().parents[1]
FIXTURES = BACKEND / "evaluation/v1"
OUTPUT = BACKEND.parent / "artifacts/evaluation/v1"


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, str_min_length=1)

    id: str
    description: str
    unit: str
    rate_type: RateType
    expected: str
    reason: str

    def query(self) -> MatchRequest:
        return MatchRequest(
            description=self.description, unit=self.unit, rate_type=self.rate_type, k=3
        )


def read_fixed(path: Path, hashes: dict[str, str]) -> bytes:
    data = path.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != hashes[path.name]:
        raise ValueError(f"Snapshot mismatch for {path.name}. Check the fixture version.")
    return data


def check_cases(cases: list[Case], references: list[dict], kind: RateType, seen: set) -> None:
    by_code = {row["code"]: row["unit"] for row in references}
    for case in cases:
        unit = UNIT_ALIASES.get(case.unit.casefold())
        identity = (normalize(case.description), unit or normalize(case.unit), case.rate_type)
        if case.id in seen or identity in seen:
            raise ValueError(f"Repeated evaluation ID or query at {case.id}")
        seen.update((case.id, identity))
        if case.expected not in {"NONE", "AMBIGUOUS"} and (
            case.expected not in by_code or by_code[case.expected] != unit or case.rate_type != kind
        ):
            raise ValueError(f"Incompatible reference label at {case.id}")


def outcome(case: Case, result: Results) -> dict:
    codes = [candidate.code for candidate in result.candidates]
    position = codes.index(case.expected) + 1 if case.expected in codes else None
    if case.expected == "AMBIGUOUS":
        verdict = "ambiguous"
    elif case.expected == "NONE":
        verdict = "false_suggestion" if codes else "correct_abstention"
    elif position is None:
        verdict = "miss"
    else:
        verdict = "first" if position == 1 else "lower_rank"
    return {
        **case.model_dump(),
        "verdict": verdict,
        "rank": position,
        "candidates": [item.model_dump() for item in result.candidates],
        "excluded": result.excluded,
    }


def ratio(numerator: float, denominator: int) -> float | None:
    return round(numerator / denominator, 6) if denominator else None


def metrics(rows: list[dict]) -> dict:
    ranks = [r["rank"] for r in rows if r["expected"] not in {"NONE", "AMBIGUOUS"}]
    negatives = [r for r in rows if r["expected"] == "NONE"]
    ambiguous = [r for r in rows if r["expected"] == "AMBIGUOUS"]
    first = ranks.count(1)
    found = sum(position is not None for position in ranks)
    refused = sum(not r["candidates"] for r in negatives)
    abstained = sum(not r["candidates"] for r in rows)
    review = sum(any(c["status"] == "needs_review" for c in r["candidates"]) for r in rows)
    return {
        "queries": len(rows),
        "positive_queries": len(ranks),
        "first": first,
        "found_in_three": found,
        "precision_at_1": ratio(first, len(ranks)),
        "recall_at_3": ratio(found, len(ranks)),
        "mrr_at_3": ratio(sum(1 / r for r in ranks if r), len(ranks)),
        "no_match_queries": len(negatives),
        "correct_abstentions": refused,
        "false_suggestions": len(negatives) - refused,
        "no_match_rejection_rate": ratio(refused, len(negatives)),
        "ambiguous_queries": len(ambiguous),
        "ambiguous_with_candidates": sum(bool(r["candidates"]) for r in ambiguous),
        "abstained": abstained,
        "abstention_rate": ratio(abstained, len(rows)),
        "review": review,
        "review_rate": ratio(review, len(rows)),
        "auto_accept_precision": None,
    }


def evaluate() -> dict:
    manifest = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
    hashes = manifest["sha256"]
    source = Source.model_validate_json(
        read_fixed(BACKEND / "examples/reference-demo.json", hashes)
    )
    inputs = extract(read_fixed(BACKEND / "examples/reference-demo.csv", hashes), ".csv", source)
    seen = set()
    splits = {}
    methods = set()
    for name in ("development", "held_out"):
        if name == "held_out":
            inputs += extract(
                read_fixed(FIXTURES / "additional_materials.csv", hashes), ".csv", source
            )
        materials, rejects, _ = validate(inputs, source)
        if rejects or not source.synthetic:
            raise ValueError("Evaluation requires a valid synthetic snapshot.")
        # Match the API projection, including the original description.
        references = [{**r, "description": r["original"]["description"]} for r in materials]
        data = read_fixed(FIXTURES / f"{name}.csv", hashes).decode("utf-8")
        cases = [Case.model_validate(row) for row in csv.DictReader(io.StringIO(data), strict=True)]
        check_cases(cases, references, source.rate_type, seen)
        if not cases:
            raise ValueError(f"Empty split: {name}")
        rows = []
        for case in cases:
            result = rank(case.query(), source.rate_type, references)
            methods.add(result.method)
            rows.append(outcome(case, result))
        splits[name] = {"references": len(references), "metrics": metrics(rows), "cases": rows}
    if len(methods) != 1:
        raise ValueError("Inconsistent matching methods across cases.")
    return {**manifest, "method": methods.pop(), "splits": splits}


def markdown(report: dict) -> str:
    lines = [
        "# ConstructIQ matching evaluation",
        "",
        f"Dataset {report['version']} · {report['method']} · top three",
        "",
        report["labels"],
        "",
        "Development uses the four application samples. Held-out queries use those samples "
        "plus twelve synthetic alternatives. Each unit has four candidates in that pool. "
        "The two splits differ in difficulty. They do not measure progress over time.",
        "",
        "Precision@1 and Recall@3 use queries with one intended item. MRR@3 averages the "
        "reciprocal position, with zero for a miss. No-match cases are scored separately. "
        "Ambiguous cases have no single correct answer. Review and abstention rates cover "
        "all queries. Auto-accept precision is undefined because no item is auto-approved.",
        "",
    ]
    for name, split in report["splits"].items():
        m = split["metrics"]
        lines.extend(
            [
                "## " + name.replace("_", " ").title(),
                "",
                f"{m['queries']} queries · {split['references']} reference items",
                "",
                "| Measure | Count | Value |",
                "| --- | ---: | ---: |",
            ]
        )
        for title, metric, num, den in [
            ("Precision@1", "precision_at_1", "first", "positive_queries"),
            ("Recall@3", "recall_at_3", "found_in_three", "positive_queries"),
            (
                "Correct no-match decisions",
                "no_match_rejection_rate",
                "correct_abstentions",
                "no_match_queries",
            ),
            ("Abstention", "abstention_rate", "abstained", "queries"),
            ("Sent for review", "review_rate", "review", "queries"),
        ]:
            value = "—" if m[metric] is None else f"{m[metric]:.1%}"
            lines.append(f"| {title} | {m[num]}/{m[den]} | {value} |")
        lines.extend(
            [
                f"| MRR@3 | {m['positive_queries']} queries | {m['mrr_at_3']} |",
                "",
                "Ambiguous cases with candidates · "
                f"{m['ambiguous_with_candidates']}/{m['ambiguous_queries']}",
                "",
                "### Errors and lower-ranked results",
                "",
                "| Case | Description | Expected | Returned in order | Reason for label |",
                "| --- | --- | --- | --- | --- |",
            ]
        )
        for row in split["cases"]:
            if row["verdict"] in {"miss", "lower_rank", "false_suggestion"}:
                codes = (
                    ", ".join(f"{c['code']} ({c['description']})" for c in row["candidates"])
                    or "No candidate"
                )
                lines.append(
                    f"| {row['id']} | {row['description']} | {row['expected']} "
                    f"| {codes} | {row['reason']} |"
                )
        lines.append("")
    lines.append(
        "See [per-query evidence](report.json) for scores, warnings, exclusions and input hashes."
    )
    return "\n".join(lines) + "\n"


def main():
    report = evaluate()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "report.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (OUTPUT / "report.md").write_text(markdown(report), encoding="utf-8")
    for name, split in report["splits"].items():
        print(name, json.dumps(split["metrics"], indent=2))
    print(OUTPUT / "report.md")


if __name__ == "__main__":
    main()
