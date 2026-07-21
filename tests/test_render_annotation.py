"""Tests for deterministic annotation rendering."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = ROOT / ".agents" / "skills" / "academic-figure-ppt-spec" / "scripts"
FIXTURES = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(SCRIPT_DIR))

from render_annotation import (  # noqa: E402
    normalized_bbox_to_pixels,
    render_annotation,
    main,
)
from validate_spec import load_json_object  # noqa: E402


def _write_white_image(path: Path, size: tuple[int, int] = (100, 100)) -> None:
    pixels = np.full((size[1], size[0], 3), 255, dtype=np.uint8)
    Image.fromarray(pixels, mode="RGB").save(path)


def test_normalized_bbox_to_pixels() -> None:
    assert normalized_bbox_to_pixels([10, 20, 30, 40], (200, 100)) == (
        20,
        20,
        79,
        59,
    )


def test_render_draws_ids_connector_and_dashed_uncertainty(tmp_path: Path) -> None:
    image_path = tmp_path / "source.png"
    _write_white_image(image_path)
    specification = {
        "regions": [
            {
                "id": "region-uncertain",
                "bbox": [10, 10, 80, 80],
                "uncertainty": "Approximate boundary",
            }
        ],
        "elements": [
            {"id": "element-left", "bbox": [20, 30, 20, 20], "uncertainty": None},
            {"id": "element-right", "bbox": [60, 30, 20, 20], "uncertainty": None},
        ],
        "connectors": [
            {
                "id": "connector-main",
                "from_element": "element-left",
                "to_element": "element-right",
                "uncertainty": None,
            }
        ],
    }

    annotated = render_annotation(image_path, specification)

    assert annotated.size == (100, 100)
    assert annotated.getpixel((10, 10)) != (255, 255, 255, 255)
    assert annotated.getpixel((20, 10)) == (255, 255, 255, 255)
    assert annotated.getpixel((49, 39))[0] > 150
    assert annotated.getpixel((49, 39))[1] < 100


def test_annotation_cli_writes_png_and_preserves_input(tmp_path: Path) -> None:
    image_path = tmp_path / "input image.png"
    _write_white_image(image_path, (160, 90))
    original_bytes = image_path.read_bytes()
    spec_path = tmp_path / "figure reconstruction.json"
    specification = copy.deepcopy(
        load_json_object(FIXTURES / "valid-minimal-spec.json")
    )
    spec_path.write_text(
        json.dumps(specification, indent=2),
        encoding="utf-8",
    )
    artifacts_root = tmp_path / "artifacts"
    output_path = artifacts_root / "annotated reference.png"

    exit_code = main(
        [str(image_path), str(spec_path), "--output", str(output_path)],
        artifacts_root=artifacts_root,
    )

    assert exit_code == 0
    assert output_path.exists()
    with Image.open(output_path) as output:
        assert output.size == (160, 90)
        assert output.mode == "RGBA"
    assert image_path.read_bytes() == original_bytes


def test_annotation_cli_rejects_invalid_spec(tmp_path: Path) -> None:
    image_path = tmp_path / "input.png"
    _write_white_image(image_path)
    spec_path = FIXTURES / "invalid-missing-elements.json"
    artifacts_root = tmp_path / "artifacts"
    output_path = artifacts_root / "invalid.png"

    exit_code = main(
        [str(image_path), str(spec_path), "--output", str(output_path)],
        artifacts_root=artifacts_root,
    )

    assert exit_code == 2
    assert not output_path.exists()


def test_annotation_help_is_available(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])

    assert exc_info.value.code == 0
    assert "annotated_reference.png" in capsys.readouterr().out
