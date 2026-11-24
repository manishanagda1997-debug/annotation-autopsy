"""Task 1.6: the generated JSON Schema agrees with the design tables."""

from __future__ import annotations

from typing import Any

from annotation_autopsy.report.decision_format import decision_json_schema
from annotation_autopsy.report.dossier_format import dossier_json_schema
from tests.support.expected_fields import ENUMS, FIELDS, REASON_CODE_ENUM, REASON_CODE_FIELDS

FORBIDDEN_TOKENS = {"gender", "race", "ethnicity", "age", "religion", "nationality", "orientation"}


def definitions() -> dict[str, dict[str, Any]]:
    """Every model of both schemas by title. The root model is included under its own title."""
    found: dict[str, dict[str, Any]] = {}
    for schema in (dossier_json_schema(), decision_json_schema()):
        found[schema["title"]] = schema
        found.update(schema.get("$defs", {}))
    return found


def enum_values(prop: dict[str, Any]) -> tuple[str, ...] | None:
    """Enumerated values of a property, looking through ``anyOf``/``$ref`` wrappers for nullable fields."""
    if "enum" in prop:
        return tuple(prop["enum"])
    if "const" in prop:
        return (prop["const"],)
    for option in prop.get("anyOf", []):
        values = enum_values(option)
        if values is not None:
            return values
    return None


def test_every_expected_model_exists_in_the_schema() -> None:
    assert set(FIELDS) <= set(definitions())


def test_dossier_schema_fields_match_design_tables() -> None:
    defs = definitions()
    for model, fields in FIELDS.items():
        assert set(defs[model]["properties"]) == set(fields), model


def test_dossier_schema_required_flags_match_design_tables() -> None:
    defs = definitions()
    for model, fields in FIELDS.items():
        required = set(defs[model].get("required", []))
        assert required == {name for name, is_required in fields.items() if is_required}, model


def test_dossier_schema_enumerations_match_design_tables() -> None:
    defs = definitions()
    for (model, field), expected in ENUMS.items():
        assert enum_values(defs[model]["properties"][field]) == expected, (model, field)
    for model, field in REASON_CODE_FIELDS:
        assert enum_values(defs[model]["properties"][field]) == REASON_CODE_ENUM, (model, field)


def test_decision_schema_fields_match_design_table() -> None:
    schema = decision_json_schema()
    assert set(schema["properties"]) == set(FIELDS["DecisionFile"])
    assert set(schema["required"]) == {n for n, r in FIELDS["DecisionFile"].items() if r}


def test_schema_has_no_demographic_property() -> None:
    for model, schema in definitions().items():
        for name in schema.get("properties", {}):
            assert not (set(name.split("_")) & FORBIDDEN_TOKENS), (model, name)


def test_schema_forbids_additional_properties_everywhere() -> None:
    for model, schema in definitions().items():
        if "properties" in schema:
            assert schema.get("additionalProperties") is False, model


def test_dossier_schema_has_no_human_decision_property() -> None:
    assert "human_decision" not in dossier_json_schema()["properties"]
