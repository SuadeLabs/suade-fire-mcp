"""Validate a record against a FIRE entity schema, without any network access.

Formats are checked as well as types: FIRE declares ``"format": "date-time"`` on
every date field (and ``"uri"`` on one), and jsonschema only enforces a format
when a checker for it is installed. ``rfc3339-validator`` is a dependency so
``date-time`` is always checked; ``uri`` is not, since the extra package it needs
isn't worth pulling in for one field."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Literal

import jsonschema
import jsonschema.exceptions

from . import catalog, loader, refs

IssueKind = Literal[
    "missing_required",
    "type_mismatch",
    "enum_mismatch",
    "format_mismatch",
    "unknown_field",
    "other",
    # Only from validate_batch: an item that isn't {"entity", "record"}, or
    # names an entity FIRE doesn't have.
    "invalid_item",
    "unknown_entity",
]


@dataclass
class ValidationIssue:
    path: str
    message: str
    kind: IssueKind
    expected: Any = None
    got: Any = None


# Issues echo back part of the caller's record. Keep each echo short: a missing
# required field's jsonschema "instance" is the whole record, and a 1000-record
# batch of those would blow far past an assistant's tool result limit.
_MAX_ECHO_CHARS = 200


class UnknownJurisdictionError(ValueError):
    def __init__(self, jurisdiction: str, known: list[str]):
        super().__init__(
            f"Unknown jurisdiction {jurisdiction!r}. Known jurisdictions: "
            f"{', '.join(known) or 'none'}."
        )
        self.jurisdiction = jurisdiction


@lru_cache(maxsize=None)
def known_jurisdictions() -> tuple[str, ...]:
    """Every jurisdiction any extension field is tagged with, across all entities."""
    found: set[str] = set()
    for entity in loader.list_extension_names():
        extension = loader.load_extension_schema(entity) or {}
        for spec in extension.get("properties", {}).values():
            found.update(spec.get("jurisdictions") or [])
    return tuple(sorted(found))


def canonical_jurisdiction(jurisdiction: str) -> str:
    by_upper = {name.upper(): name for name in known_jurisdictions()}
    try:
        return by_upper[jurisdiction.upper()]
    except KeyError:
        raise UnknownJurisdictionError(
            jurisdiction, list(known_jurisdictions())
        ) from None


def _truncate(text: str) -> str:
    if len(text) <= _MAX_ECHO_CHARS:
        return text
    return f"{text[:_MAX_ECHO_CHARS]}... ({len(text)} characters)"


def _compact(value: Any) -> Any:
    if isinstance(value, str):
        return _truncate(value)
    if isinstance(value, (dict, list)):
        if len(json.dumps(value, default=str)) <= _MAX_ECHO_CHARS:
            return value
        kind = "object" if isinstance(value, dict) else "array"
        return f"<{kind} with {len(value)} items>"
    return value


def _issue_kind(error: jsonschema.exceptions.ValidationError) -> IssueKind:
    if error.validator == "required":
        return "missing_required"
    if error.validator == "type":
        return "type_mismatch"
    if error.validator == "enum":
        return "enum_mismatch"
    if error.validator == "format":
        return "format_mismatch"
    return "other"


def _schema_for(entity: str, jurisdiction: str | None) -> dict:
    schema = loader.load_schema(entity)
    if jurisdiction is None:
        return schema
    extension = loader.load_extension_schema(entity)
    if extension is None:
        return schema
    merged_properties = dict(schema.get("properties", {}))
    for name, spec in extension.get("properties", {}).items():
        if jurisdiction in (spec.get("jurisdictions") or []):
            merged_properties[name] = spec
    return {**schema, "properties": merged_properties}


@lru_cache(maxsize=None)
def _validator_for(entity: str, jurisdiction: str | None) -> jsonschema.Draft7Validator:
    return jsonschema.Draft7Validator(
        _schema_for(entity, jurisdiction),
        registry=refs.REGISTRY,
        format_checker=jsonschema.Draft7Validator.FORMAT_CHECKER,
    )


@lru_cache(maxsize=None)
def _known_fields_for(entity: str, jurisdiction: str | None) -> frozenset[str]:
    base = set(refs.resolve_entity_schema(entity, with_extension=False)["properties"])
    if jurisdiction is None:
        return frozenset(base)
    extension = loader.load_extension_schema(entity) or {}
    ext_fields = {
        name
        for name, spec in extension.get("properties", {}).items()
        if jurisdiction in (spec.get("jurisdictions") or [])
    }
    return frozenset(base | ext_fields)


def validate_record(
    entity: str,
    record: dict,
    jurisdiction: str | None = None,
    strict: bool = False,
) -> list[ValidationIssue]:
    catalog.ensure_known_entity(entity)
    if jurisdiction is not None:
        jurisdiction = canonical_jurisdiction(jurisdiction)
    validator = _validator_for(entity, jurisdiction)

    issues = []
    for error in validator.iter_errors(record):
        path = "/".join(str(part) for part in error.absolute_path) or "<root>"
        kind = _issue_kind(error)
        issues.append(
            ValidationIssue(
                path=path,
                message=_truncate(error.message),
                kind=kind,
                expected=_compact(error.validator_value),
                # For "required", the instance is the parent object -- the
                # message already names the missing field.
                got=None if kind == "missing_required" else _compact(error.instance),
            )
        )

    if strict:
        # FIRE's own schemas set additionalProperties: true, so jsonschema
        # never flags unrecognised keys -- diff manually against the
        # inheritance-complete (allOf-merged) field set for the active
        # jurisdiction (base only when jurisdiction is None). Only top-level
        # keys are checked; this does not recurse into nested objects/arrays.
        known_fields = _known_fields_for(entity, jurisdiction)
        extension_props = (loader.load_extension_schema(entity) or {}).get(
            "properties", {}
        )
        for key in sorted(set(record) - known_fields):
            if key in extension_props:
                jurs = ", ".join(extension_props[key].get("jurisdictions") or [])
                message = (
                    f"{key!r} is a jurisdiction extension field on {entity!r} "
                    f"({jurs}), not validated without matching jurisdiction."
                )
            else:
                message = (
                    f"{key!r} is not a recognised FIRE field on {entity!r} "
                    "(base schema or any jurisdiction extension)."
                )
            issues.append(
                ValidationIssue(
                    path=key,
                    message=message,
                    kind="unknown_field",
                )
            )
    return issues
