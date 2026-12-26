"""Lexical candidate retrieval for one selected reference snapshot."""

import math
import re
from collections import Counter
from decimal import Decimal
from heapq import nsmallest
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.boq.parser import UNIT_ALIASES
from app.reference_data import normalize

RateType = Literal["material_reference_rate", "schedule_work_item_rate"]
STOP = {
    "a",
    "an",
    "the",
    "of",
    "in",
    "with",
    "on",
    "to",
    "for",
    "and",
    "demo",
    "only",
    "supply",
    "item",
    "including",
    "per",
    "no",
    "mm",
    "cm",
    "kg",
    "m",
    "m2",
    "m3",
}
MEASURE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(mm|cm|m|kg|mpa)\b")
TOKEN = re.compile(r"\d+(?:\.\d+)?[a-z]*|[^\W\d_]+\d*", re.UNICODE)


class MatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    description: str = Field(min_length=1, max_length=2000)
    unit: str = Field(min_length=1, max_length=50)
    rate_type: RateType
    k: int = Field(default=3, ge=1, le=10)


class Candidate(BaseModel):
    code: str
    description: str
    unit: str
    page: int
    score: float
    shared_terms: list[str]
    warnings: list[str]
    status: Literal["needs_review"] = "needs_review"


class Results(BaseModel):
    method: str = "tfidf-cosine-v1"
    candidates: list[Candidate]
    excluded: dict[str, int]


def terms(text: str) -> Counter[str]:
    text = MEASURE.sub(lambda m: format(Decimal(m[1]).normalize(), "f") + m[2], normalize(text))
    words = TOKEN.findall(text)
    aliases = {"bars": "bar", "bricks": "brick"}
    if "steel" in words and "reinforcement" in words:
        aliases.update({"rod": "bar", "rods": "bar"})
    return Counter(aliases.get(w, w) for w in words if w not in STOP)


def specifications(words: Counter[str]) -> set[str]:
    return {w for w in words if any(c.isdigit() for c in w)}


def rank(query: MatchRequest, reference_type: RateType, rows: list[dict]) -> Results:
    excluded = Counter()
    if query.rate_type != reference_type:
        return Results(candidates=[], excluded={"rate_type": len(rows)})
    unit = UNIT_ALIASES.get(query.unit.casefold())
    documents = []
    frequency = Counter()
    for row in rows:
        if not unit or row["unit"] != unit:
            excluded["unit"] += 1
            continue
        tokens = terms(row["description"])
        documents.append((row, tokens))
        frequency.update(tokens.keys())

    def vector(tokens: Counter[str]) -> dict[str, float]:
        # Smoothed IDF. Keep unseen query terms so extra wording reduces similarity.
        weights = {
            w: count * (1 + math.log((len(documents) + 1) / (frequency[w] + 1)))
            for w, count in tokens.items()
        }
        norm = math.sqrt(sum(value * value for value in weights.values()))
        return {w: value / norm for w, value in weights.items()}

    words = terms(query.description)
    query_vector = vector(words)
    specs = specifications(words)

    def matches():
        for row, tokens in documents:
            other = specifications(tokens)
            if specs and other and specs != other:
                excluded["specification"] += 1
                continue
            shared = sorted(tokens.keys() & words.keys())
            if not any(w.isalpha() for w in shared):
                excluded["wording"] += 1
                continue
            candidate = vector(tokens)
            score = sum(query_vector[w] * candidate[w] for w in shared)
            warnings = []
            if specs != other:
                warnings.append("A numeric specification appears on only one side.")
            if tokens.keys() != words.keys():
                warnings.append("Some description terms differ.")
            yield Candidate(
                code=row["code"],
                description=row["description"],
                unit=row["unit"],
                page=row["page"],
                score=round(min(score, 1.0), 6),
                shared_terms=shared,
                warnings=warnings,
            )

    top = nsmallest(query.k, matches(), key=lambda item: (-item.score, item.code))
    return Results(candidates=top, excluded=dict(excluded))
