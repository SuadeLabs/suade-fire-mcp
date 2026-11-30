"""An index over FIRE's worked examples, for `find_examples` and mapping evidence.

The examples are SME-reviewed FIRE records for common products (a buy-to-let
mortgage, an FX swap, ...). They record what a correct FIRE representation looks
like, not which client field it came from, so they can't inform name matching
directly. What they do give us:

- product-level lookup: "how do I represent a bridging loan" -> the example, plus
  the classification (enum) values the SMEs chose for it
- field-level evidence: how many examples actually populate a given field on an
  entity, and which values they use
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

from rapidfuzz import fuzz

# typing_extensions, not typing: Pydantic needs its TypedDict on Python < 3.12
# to build the tool output schema.
from typing_extensions import NotRequired, TypedDict

from . import catalog, loader, refs
from .text import normalise


@dataclass
class ExampleMatch:
    name: str
    comment: str | None
    score: float
    entities: list[str]
    # Enum-typed fields set on the example's records, e.g. {"loan": {"type":
    # ["mortgage"], "purpose": ["buy_to_let"]}} -- the part of a mapping that is
    # hardest to get right and most worth copying from a reviewed example.
    classification: dict[str, dict[str, list[str]]]


class ExampleEvidence(TypedDict):
    """How FIRE's worked examples use one field. A TypedDict rather than a
    dataclass so absent keys stay absent: suggest_mapping returns up to 300 of
    these, and nulls on every unused field would cost result space."""

    used_in_examples: int
    example_names: NotRequired[list[str]]
    # Only for enum fields: every value the examples set it to.
    example_values: NotRequired[list[str]]


@dataclass
class FieldUsage:
    examples: list[str] = field(default_factory=list)
    values: set[str] = field(default_factory=set)


@lru_cache(maxsize=None)
def _enum_fields(entity: str) -> frozenset[str]:
    resolved = refs.resolve_entity_schema(entity, with_extension=True)
    return frozenset(
        name for name, spec in resolved.get("properties", {}).items() if "enum" in spec
    )


def _records(example: dict) -> list[tuple[str, dict]]:
    return [
        (entity, record)
        for entity, records in example.get("data", {}).items()
        if catalog.is_known_entity(entity)
        for record in records
    ]


@lru_cache(maxsize=None)
def _classification(name: str) -> dict[str, dict[str, list[str]]]:
    out: dict[str, dict[str, set[str]]] = {}
    for entity, record in _records(loader.load_example(name)):
        enum_fields = _enum_fields(entity)
        for key, value in record.items():
            if key in enum_fields and isinstance(value, str):
                out.setdefault(entity, {}).setdefault(key, set()).add(value)
    return {
        entity: {key: sorted(values) for key, values in fields.items()}
        for entity, fields in out.items()
    }


@lru_cache(maxsize=None)
def field_usage() -> dict[tuple[str, str], FieldUsage]:
    """(entity, field) -> which examples populate it and with which scalar values."""
    usage: dict[tuple[str, str], FieldUsage] = {}
    for name in loader.list_example_names():
        for entity, record in _records(loader.load_example(name)):
            for key, value in record.items():
                entry = usage.setdefault((entity, key), FieldUsage())
                if name not in entry.examples:
                    entry.examples.append(name)
                if isinstance(value, str):
                    entry.values.add(value)
    return usage


@lru_cache(maxsize=None)
def entity_example_count(entity: str) -> int:
    """How many examples contain at least one record of `entity`."""
    return sum(
        1
        for name in loader.list_example_names()
        if loader.load_example(name).get("data", {}).get(entity)
    )


def find_examples(
    query: str, entity: str | None = None, limit: int = 5
) -> list[ExampleMatch]:
    if entity is not None:
        catalog.ensure_known_entity(entity)
    scored = []
    for name in loader.list_example_names():
        example = loader.load_example(name)
        entities = sorted(
            e for e in example.get("data", {}) if catalog.is_known_entity(e)
        )
        if entity is not None and entity not in entities:
            continue
        # Normalised like search/suggest_mapping, so "FX_SWAP", "FX Swap" and
        # "fx swap" all match the fx_swap example equally.
        score = max(
            fuzz.token_set_ratio(query, name, processor=normalise),
            fuzz.token_set_ratio(
                query, example.get("comment") or "", processor=normalise
            )
            * 0.9,
        )
        # token_set_ratio scores any name containing every query word at 100, so
        # "buy to let mortgage" ties buy_to_let_mortgage with
        # buy_to_let_construction_mortgage. Break ties by penalising extra words.
        closeness = fuzz.token_sort_ratio(query, name, processor=normalise)
        scored.append((score, closeness, name, example, entities))
    scored.sort(key=lambda row: (row[0], row[1]), reverse=True)
    return [
        ExampleMatch(
            name=name,
            comment=example.get("comment"),
            score=round(score, 1),
            entities=entities,
            classification=_classification(name),
        )
        for score, _, name, example, entities in scored[:limit]
    ]


def evidence_for(
    entity: str, field_name: str, max_examples: int = 1
) -> ExampleEvidence:
    """Compact example evidence for one candidate field, for suggest_mapping.

    One example name by default: it's a pointer for get_example, and every
    extra name costs ~45 characters on each of up to 300 candidates per call.
    find_examples lists the rest.
    """
    usage = field_usage().get((entity, field_name))
    if usage is None:
        return {"used_in_examples": 0}
    evidence: ExampleEvidence = {
        "used_in_examples": len(usage.examples),
        "example_names": usage.examples[:max_examples],
    }
    if field_name in _enum_fields(entity):
        evidence["example_values"] = sorted(usage.values)
    return evidence
