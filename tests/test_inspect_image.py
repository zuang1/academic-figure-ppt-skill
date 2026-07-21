"""Tests for deterministic image inspection."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = ROOT / ".agents" / "skills" / "academic-figure-ppt-spec" / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))

from inspect_image import inspect_image, main  # noqa: E402


def _write_rgba_image(path: Path, size: tuple[int, int] = (80, 40)) -> None:
    pixels = np.zeros((size[1], size[0], 4), dtype=np.uint8)
    pixels[:, :, :3] = (12, 34, 56)
    pixels[:, :, 3] = 128
    Image.fromarray(pixels, mode="RGBA").save(path)


def test_inspect_image_reports_required_metadata(tmp_path: Path) -> None:
    image_path = tmp_path / "source image.png"
    _write_rgba_image(image_path)

    result = inspect_image(image_path)

    assert result["width_px"] == 80
    assert result["height_px"] == 40
    assert result["aspect_ratio"] == 2.0
    assert result["color_mode"] == "RGBA"
    assert result["has_alpha"] is True
    assert isinstance(result["file_size_bytes"], int)
    assert result["warnings"] == ["Image is smaller than 64 px on at least one axis."]


def test_inspect_cli_writes_schema_valid_json_under_artifacts(tmp_path: Path) -> None:
    image_path = tmp_path / "input.png"
    _write_rgba_image(image_path, (100, 100))
    artifacts_root = tmp_path / "artifacts"
    output_path = artifacts_root / "inspection result.json"

    exit_code = main(
        [str(image_path), "--output", str(output_path)],
        artifacts_root=artifacts_root,
    )

    assert exit_code == 0
    result = json.loads(output_path.read_text(encoding="utf-8"))
    assert result["width_px"] == 100
    assert set(result) == {
        "width_px",
        "height_px",
        "aspect_ratio",
        "color_mode",
        "has_alpha",
        "file_size_bytes",
        "warnings",
    }


def test_inspect_cli_rejects_output_outside_artifacts(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    image_path = tmp_path / "input.png"
    _write_rgba_image(image_path)
    artifacts_root = tmp_path / "artifacts"
    outside_path = tmp_path / "outside.json"

    exit_code = main(
        [str(image_path), "--output", str(outside_path)],
        artifacts_root=artifacts_root,
    )

    assert exit_code == 2
    assert not outside_path.exists()
    assert "inside artifacts" in capsys.readouterr().err


def test_inspect_help_is_available(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])

    assert exc_info.value.code == 0
    assert "--output" in capsys.readouterr().out
