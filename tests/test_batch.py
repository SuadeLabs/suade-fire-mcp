from __future__ import annotations

from fire_mcp import batch, loader


def test_validate_batch_clean_batch_has_no_referential_issues():
    example = loader.load_example("encumbered_loan")
    records = [
        {"entity": entity, "record": r}
        for entity, recs in example["data"].items()
        for r in recs
    ]
    result = batch.validate_batch(records)
    assert result.referential_issues == []


def test_validate_batch_flags_missing_customer_id_reference():
    records = [
        {
            "entity": "loan",
            "record": {
                "id": "L1",
                "date": "2020-01-01T00:00:00Z",
                "customer_id": "C-missing",
            },
        },
    ]
    result = batch.validate_batch(records)
    assert any(
        i.field == "customer_id"
        and i.missing_id == "C-missing"
        and i.expected_entity == "customer"
        for i in result.referential_issues
    )


def test_validate_batch_resolves_reference_present_in_same_batch():
    records = [
        {"entity": "customer", "record": {"id": "C1", "date": "2020-01-01T00:00:00Z"}},
        {
            "entity": "loan",
            "record": {"id": "L1", "date": "2020-01-01T00:00:00Z", "customer_id": "C1"},
        },
    ]
    result = batch.validate_batch(records)
    assert result.referential_issues == []


def test_validate_batch_checks_plural_id_array_fields():
    records = [
        {"entity": "loan", "record": {"id": "L1", "date": "2020-01-01T00:00:00Z"}},
        {
            "entity": "collateral",
            "record": {
                "id": "COL1",
                "date": "2020-01-01T00:00:00Z",
                "value": 100,
                "loan_ids": ["L1", "L-missing"],
            },
        },
    ]
    result = batch.validate_batch(records)
    missing = [i for i in result.referential_issues if i.field == "loan_ids"]
    assert len(missing) == 1
    assert missing[0].missing_id == "L-missing"


def test_validate_batch_reports_bad_items_without_failing_the_batch():
    records = [
        {"entity": "loan"},
        {"entity": "not_an_entity", "record": {}},
        {"entity": "loan", "record": {"id": "L1", "date": "2020-01-01T00:00:00Z"}},
    ]
    result = batch.validate_batch(records)
    kinds = {r.index: [i.kind for i in r.issues] for r in result.records}
    assert kinds == {0: ["invalid_item"], 1: ["unknown_entity"], 2: []}


def test_validate_batch_does_not_split_a_string_ids_field_into_characters():
    records = [
        {
            "entity": "collateral",
            "record": {
                "id": "COL1",
                "date": "2020-01-01T00:00:00Z",
                "value": 100,
                "loan_ids": "L12",
            },
        },
    ]
    result = batch.validate_batch(records)
    assert result.referential_issues == []
    assert any(i.kind == "type_mismatch" for i in result.records[0].issues)


def test_validate_batch_ignores_boolean_ids_in_referential_checks():
    records = [
        {"entity": "customer", "record": {"id": True, "date": "2020-01-01T00:00:00Z"}},
        {
            "entity": "loan",
            "record": {
                "id": "L1",
                "date": "2020-01-01T00:00:00Z",
                "customer_id": False,
            },
        },
    ]
    result = batch.validate_batch(records)
    assert result.referential_issues == []
    assert any(i.kind == "type_mismatch" for i in result.records[0].issues)
    assert any(i.kind == "type_mismatch" for i in result.records[1].issues)
