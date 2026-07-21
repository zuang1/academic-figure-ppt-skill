"""Tests for the v0.3 reconstruction specification validator."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = ROOT / ".agents" / "skills" / "academic-figure-ppt-spec"
SCRIPT_DIR = SKILL_ROOT / "scripts"
FIXTURES = ROOT / "tests" / "fixtures"

sys.path.insert(0, str(SCRIPT_DIR))

from validate_spec import (  # noqa: E402
    DEFAULT_SCHEMA_PATH,
    SpecValidationError,
    load_json_object,
    main,
    validate_files,
    validate_specification,
)


def test_valid_minimal_spec_passes() -> None:
    issues = validate_files(FIXTURES / "valid-minimal-spec.json", DEFAULT_SCHEMA_PATH)

    assert issues == []


def test_missing_elements_is_rejected() -> None:
    issues = validate_files(
        FIXTURES / "invalid-missing-elements.json",
        DEFAULT_SCHEMA_PATH,
    )

    assert any(
        issue.path == "$" and "'elements' is a required property" in issue.message
        for issue in issues
    )


def test_bbox_must_remain_inside_canvas() -> None:
    specification = copy.deepcopy(
        load_json_object(FIXTURES / "valid-minimal-spec.json")
    )
    elements = specification["elements"]
    assert isinstance(elements, list)
    element = elements[0]
    assert isinstance(element, dict)
    element["bbox"] = [90, 20, 20, 10]

    schema = load_json_object(DEFAULT_SCHEMA_PATH)
    issues = validate_specification(specification, schema)

    assert any(issue.message == "x + width must not exceed 100" for issue in issues)


def test_cli_reports_valid_spec(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = main([str(FIXTURES / "valid-minimal-spec.json")])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "VALID:" in captured.out
    assert captured.err == ""


def test_cli_reports_invalid_spec(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = main([str(FIXTURES / "invalid-missing-elements.json")])

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "INVALID:" in captured.err
    assert "elements" in captured.err


def test_cli_handles_windows_path_with_spaces(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    spaced_directory = tmp_path / "Windows Path With Spaces"
    spaced_directory.mkdir()
    spec_path = spaced_directory / "figure reconstruction.json"
    spec_path.write_text(
        (FIXTURES / "valid-minimal-spec.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    exit_code = main([str(spec_path), "--schema", str(DEFAULT_SCHEMA_PATH)])

    assert exit_code == 0
    assert "VALID:" in capsys.readouterr().out


def test_malformed_json_returns_file_error(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    invalid_json = tmp_path / "invalid.json"
    invalid_json.write_text("{not-json", encoding="utf-8")

    exit_code = main([str(invalid_json)])

    captured = capsys.readouterr()
    assert exit_code == 2
    assert "invalid JSON" in captured.err


def test_load_json_object_rejects_array(tmp_path: Path) -> None:
    array_path = tmp_path / "array.json"
    array_path.write_text(json.dumps([]), encoding="utf-8")

    with pytest.raises(SpecValidationError, match="top-level JSON value"):
        load_json_object(array_path)


def test_help_is_available(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])

    assert exc_info.value.code == 0
    assert "figure_reconstruction.json" in capsys.readouterr().out
