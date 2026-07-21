"""Validate an academic figure reconstruction specification."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TypeAlias, cast

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

JsonScalar: TypeAlias = None | bool | int | float | str
JsonValue: TypeAlias = JsonScalar | list["JsonValue"] | dict[str, "JsonValue"]
JsonObject: TypeAlias = dict[str, JsonValue]

DEFAULT_SCHEMA_PATH = (
    Path(__file__).resolve().parents[1]
    / "assets"
    / "figure-reconstruction.schema.json"
)
PROJECT_ROOT = Path(__file__).resolve().parents[4]
ARTIFACTS_ROOT = PROJECT_ROOT / "artifacts"


class SpecValidationError(Exception):
    """Report a file, JSON, or Schema problem that prevents validation."""


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    """Describe one validation problem at a JSON path."""

    path: str
    message: str

    def __str__(self) -> str:
        return f"{self.path}: {self.message}"


def load_json_object(path: Path) -> JsonObject:
    """Load a UTF-8 JSON object from *path* with actionable errors."""
    try:
        with path.open("r", encoding="utf-8") as stream:
            value = cast(JsonValue, json.load(stream))
    except FileNotFoundError as exc:
        raise SpecValidationError(f"file not found: {path}") from exc
    except PermissionError as exc:
        raise SpecValidationError(f"permission denied: {path}") from exc
    except OSError as exc:
        raise SpecValidationError(f"cannot read {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise SpecValidationError(
            f"invalid JSON in {path} at line {exc.lineno}, column {exc.colno}: "
            f"{exc.msg}"
        ) from exc

    if not isinstance(value, dict):
        raise SpecValidationError(f"top-level JSON value must be an object: {path}")
    return value


def _format_json_path(parts: Sequence[object]) -> str:
    path = "$"
    for part in parts:
        if isinstance(part, int):
            path += f"[{part}]"
        else:
            path += f".{part}"
    return path


def _schema_issues(specification: JsonObject, schema: JsonObject) -> list[ValidationIssue]:
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        raise SpecValidationError(f"invalid JSON Schema: {exc.message}") from exc

    validator = Draft202012Validator(schema)
    errors = sorted(
        validator.iter_errors(specification),
        key=lambda error: tuple(str(part) for part in error.absolute_path),
    )
    return [
        ValidationIssue(_format_json_path(tuple(error.absolute_path)), error.message)
        for error in errors
    ]


def _mapping_items(value: JsonValue | None) -> list[Mapping[str, JsonValue]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _collection_ids(
    specification: JsonObject,
    collection_name: str,
) -> tuple[set[str], list[ValidationIssue]]:
    identifiers: set[str] = set()
    issues: list[ValidationIssue] = []
    for index, item in enumerate(_mapping_items(specification.get(collection_name))):
        identifier = item.get("id")
        if not isinstance(identifier, str):
            continue
        if identifier in identifiers:
            issues.append(
                ValidationIssue(
                    f"$.{collection_name}[{index}].id",
                    f"duplicate id {identifier!r} in {collection_name}",
                )
            )
        identifiers.add(identifier)
    return identifiers, issues


def _bbox_issues(specification: JsonObject) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    for collection_name in ("regions", "elements"):
        for index, item in enumerate(_mapping_items(specification.get(collection_name))):
            bbox = item.get("bbox")
            if not (
                isinstance(bbox, list)
                and len(bbox) == 4
                and all(isinstance(value, (int, float)) for value in bbox)
            ):
                continue
            x, y, width, height = cast(list[float], bbox)
            if x + width > 100:
                issues.append(
                    ValidationIssue(
                        f"$.{collection_name}[{index}].bbox",
                        "x + width must not exceed 100",
                    )
                )
            if y + height > 100:
                issues.append(
                    ValidationIssue(
                        f"$.{collection_name}[{index}].bbox",
                        "y + height must not exceed 100",
                    )
                )
    return issues


def _reference_issues(specification: JsonObject) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    collection_names = (
        "regions",
        "palette",
        "text_styles",
        "elements",
        "connectors",
        "groups",
        "icon_candidates",
        "external_assets",
    )
    ids: dict[str, set[str]] = {}
    for collection_name in collection_names:
        ids[collection_name], duplicate_issues = _collection_ids(
            specification, collection_name
        )
        issues.extend(duplicate_issues)

    element_ids = ids["elements"]
    region_ids = ids["regions"]
    text_style_ids = ids["text_styles"]

    for index, element in enumerate(_mapping_items(specification.get("elements"))):
        region_id = element.get("region_id")
        if isinstance(region_id, str) and region_id not in region_ids:
            issues.append(
                ValidationIssue(
                    f"$.elements[{index}].region_id",
                    f"unknown region id {region_id!r}",
                )
            )
        text_style_id = element.get("text_style_id")
        if isinstance(text_style_id, str) and text_style_id not in text_style_ids:
            issues.append(
                ValidationIssue(
                    f"$.elements[{index}].text_style_id",
                    f"unknown text style id {text_style_id!r}",
                )
            )

    for index, connector in enumerate(_mapping_items(specification.get("connectors"))):
        for field in ("from_element", "to_element"):
            reference = connector.get(field)
            if isinstance(reference, str) and reference not in element_ids:
                issues.append(
                    ValidationIssue(
                        f"$.connectors[{index}].{field}",
                        f"unknown element id {reference!r}",
                    )
                )

    for index, group in enumerate(_mapping_items(specification.get("groups"))):
        member_ids = group.get("element_ids")
        if not isinstance(member_ids, list):
            continue
        for member_index, reference in enumerate(member_ids):
            if isinstance(reference, str) and reference not in element_ids:
                issues.append(
                    ValidationIssue(
                        f"$.groups[{index}].element_ids[{member_index}]",
                        f"unknown element id {reference!r}",
                    )
                )

    for index, icon in enumerate(
        _mapping_items(specification.get("icon_candidates"))
    ):
        reference = icon.get("element_id")
        if isinstance(reference, str) and reference not in element_ids:
            issues.append(
                ValidationIssue(
                    f"$.icon_candidates[{index}].element_id",
                    f"unknown element id {reference!r}",
                )
            )

    known_targets = {"canvas"}.union(*(ids[name] for name in collection_names))
    seen_orders: set[int] = set()
    for index, step in enumerate(
        _mapping_items(specification.get("drawing_sequence"))
    ):
        order = step.get("order")
        if isinstance(order, int):
            if order in seen_orders:
                issues.append(
                    ValidationIssue(
                        f"$.drawing_sequence[{index}].order",
                        f"duplicate drawing order {order}",
                    )
                )
            seen_orders.add(order)
        target_ids = step.get("target_ids")
        if not isinstance(target_ids, list):
            continue
        for target_index, reference in enumerate(target_ids):
            if isinstance(reference, str) and reference not in known_targets:
                issues.append(
                    ValidationIssue(
                        f"$.drawing_sequence[{index}].target_ids[{target_index}]",
                        f"unknown drawing target id {reference!r}",
                    )
                )
    return issues


def validate_specification(
    specification: JsonObject,
    schema: JsonObject,
) -> list[ValidationIssue]:
    """Return Schema and semantic validation issues for a specification."""
    issues = _schema_issues(specification, schema)
    issues.extend(_bbox_issues(specification))
    issues.extend(_reference_issues(specification))
    return issues


def validate_json_output(
    output: JsonObject,
    schema_path: Path,
) -> list[ValidationIssue]:
    """Validate a JSON output object against a Draft 2020-12 Schema file."""
    schema = load_json_object(schema_path)
    return _schema_issues(output, schema)


def resolve_artifact_output(
    output_path: Path,
    *,
    artifacts_root: Path = ARTIFACTS_ROOT,
    input_paths: Sequence[Path] = (),
) -> Path:
    """Resolve an output path and require it to remain beneath artifacts."""
    resolved_root = artifacts_root.expanduser().resolve()
    resolved_output = output_path.expanduser().resolve()
    try:
        resolved_output.relative_to(resolved_root)
    except ValueError as exc:
        raise SpecValidationError(
            f"output must be inside artifacts directory: {resolved_root}"
        ) from exc

    resolved_inputs = {path.expanduser().resolve() for path in input_paths}
    if resolved_output in resolved_inputs:
        raise SpecValidationError("output path must not overwrite an input file")
    return resolved_output


def write_validated_json(
    output: JsonObject,
    output_path: Path,
    schema_path: Path,
) -> None:
    """Schema-validate and atomically write a UTF-8 JSON object."""
    issues = validate_json_output(output, schema_path)
    if issues:
        details = "; ".join(str(issue) for issue in issues)
        raise SpecValidationError(f"generated JSON failed Schema validation: {details}")

    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = output_path.with_suffix(f"{output_path.suffix}.tmp")
        temporary_path.write_text(
            json.dumps(output, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        temporary_path.replace(output_path)
    except PermissionError as exc:
        raise SpecValidationError(f"permission denied writing: {output_path}") from exc
    except OSError as exc:
        raise SpecValidationError(f"cannot write {output_path}: {exc}") from exc


def validate_files(spec_path: Path, schema_path: Path) -> list[ValidationIssue]:
    """Load and validate a specification file against a Schema file."""
    specification = load_json_object(spec_path)
    schema = load_json_object(schema_path)
    return validate_specification(specification, schema)


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser."""
    parser = argparse.ArgumentParser(
        description=(
            "Validate an academic figure reconstruction JSON file against the "
            "bundled v0.3 Schema and semantic rules."
        )
    )
    parser.add_argument("spec", type=Path, help="Path to figure_reconstruction.json")
    parser.add_argument(
        "--schema",
        type=Path,
        default=DEFAULT_SCHEMA_PATH,
        help=f"Schema path (default: {DEFAULT_SCHEMA_PATH})",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the validation CLI and return its process exit code."""
    args = build_parser().parse_args(argv)
    spec_path = cast(Path, args.spec).expanduser()
    schema_path = cast(Path, args.schema).expanduser()
    try:
        issues = validate_files(spec_path, schema_path)
    except SpecValidationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if issues:
        print(f"INVALID: {spec_path}", file=sys.stderr)
        for issue in issues:
            print(f"- {issue}", file=sys.stderr)
        return 1

    print(f"VALID: {spec_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
