"""Tests for deterministic palette extraction."""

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

from extract_palette import extract_palette, main  # noqa: E402


def _write_two_color_image(path: Path) -> None:
    pixels = np.full((40, 60, 3), 255, dtype=np.uint8)
    pixels[10:30, 15:45] = (10, 20, 30)
    Image.fromarray(pixels, mode="RGB").save(path)


def test_extract_palette_separates_border_background(tmp_path: Path) -> None:
    image_path = tmp_path / "two colors.png"
    _write_two_color_image(image_path)

    result = extract_palette(image_path, background_count=1, foreground_count=2)

    background = result["background_candidates"]
    foreground = result["foreground_palette"]
    assert isinstance(background, list)
    assert isinstance(foreground, list)
    assert background[0]["hex"] == "#FFFFFF"
    assert background[0]["rgb"] == [255, 255, 255]
    assert foreground[0]["hex"] == "#0A141E"
    assert foreground[0]["rgb"] == [10, 20, 30]
    assert 0 < foreground[0]["pixel_ratio"] < 1
    assert 0 <= foreground[0]["confidence"] <= 1


def test_extract_palette_is_deterministic(tmp_path: Path) -> None:
    image_path = tmp_path / "deterministic.png"
    _write_two_color_image(image_path)

    first = extract_palette(image_path)
    second = extract_palette(image_path)

    assert first == second


def test_palette_cli_writes_schema_valid_json(tmp_path: Path) -> None:
    image_path = tmp_path / "input image.png"
    _write_two_color_image(image_path)
    artifacts_root = tmp_path / "artifacts"
    output_path = artifacts_root / "palette.json"

    exit_code = main(
        [
            str(image_path),
            "--output",
            str(output_path),
            "--background-count",
            "1",
            "--foreground-count",
            "2",
        ],
        artifacts_root=artifacts_root,
    )

    assert exit_code == 0
    result = json.loads(output_path.read_text(encoding="utf-8"))
    assert set(result) == {"background_candidates", "foreground_palette"}
    for entry in result["background_candidates"] + result["foreground_palette"]:
        assert set(entry) == {"hex", "rgb", "pixel_ratio", "confidence"}


def test_palette_cli_does_not_modify_input(tmp_path: Path) -> None:
    image_path = tmp_path / "input.png"
    _write_two_color_image(image_path)
    original_bytes = image_path.read_bytes()
    artifacts_root = tmp_path / "artifacts"

    exit_code = main(
        [str(image_path), "--output", str(artifacts_root / "palette.json")],
        artifacts_root=artifacts_root,
    )

    assert exit_code == 0
    assert image_path.read_bytes() == original_bytes


def test_palette_cli_rejects_fully_transparent_image(tmp_path: Path) -> None:
    image_path = tmp_path / "transparent.png"
    pixels = np.zeros((20, 20, 4), dtype=np.uint8)
    Image.fromarray(pixels, mode="RGBA").save(image_path)
    artifacts_root = tmp_path / "artifacts"
    output_path = artifacts_root / "palette.json"

    exit_code = main(
        [str(image_path), "--output", str(output_path)],
        artifacts_root=artifacts_root,
    )

    assert exit_code == 2
    assert not output_path.exists()


def test_palette_help_is_available(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])

    assert exc_info.value.code == 0
    assert "--background-count" in capsys.readouterr().out
