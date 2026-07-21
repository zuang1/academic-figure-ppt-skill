"""Tests for deterministic icon crops and masks."""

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

from create_icon_masks import create_icon_mask, main as mask_main  # noqa: E402
from crop_icon_regions import (  # noqa: E402
    crop_icon_regions,
    main as crop_main,
    normalized_bbox_to_crop_bounds,
)
from validate_spec import JsonObject, load_json_object  # noqa: E402


def _write_source_image(path: Path) -> None:
    pixels = np.full((100, 200, 3), 245, dtype=np.uint8)
    pixels[20:60, 50:90] = (20, 80, 160)
    Image.fromarray(pixels, mode="RGB").save(path)


def _icon_specification() -> JsonObject:
    specification = copy.deepcopy(
        load_json_object(FIXTURES / "valid-minimal-spec.json")
    )
    elements = specification["elements"]
    assert isinstance(elements, list)
    icon = elements[0]
    assert isinstance(icon, dict)
    icon.update(
        {
            "id": "element-icon",
            "element_type": "icon",
            "bbox": [25, 20, 20, 40],
            "reconstruction_strategy": "GPT_IMAGE_VECTOR_PREP",
            "ppt_shape": None,
            "content": "Server stack",
            "confidence": 0.82,
        }
    )
    native = copy.deepcopy(icon)
    native.update(
        {
            "id": "element-native",
            "bbox": [70, 20, 10, 20],
            "reconstruction_strategy": "PPT_BASIC_SHAPE",
            "ppt_shape": "Rectangle",
        }
    )
    elements.append(native)
    specification["icon_candidates"] = [
        {
            "id": "candidate-icon",
            "element_id": "element-icon",
            "description": "stacked server icon",
            "reconstruction_strategy": "GPT_IMAGE_VECTOR_PREP",
            "status": "planned",
        }
    ]
    drawing_sequence = specification["drawing_sequence"]
    assert isinstance(drawing_sequence, list)
    step = drawing_sequence[0]
    assert isinstance(step, dict)
    step["target_ids"] = ["element-icon"]
    return specification


def _write_spec(path: Path) -> None:
    path.write_text(
        json.dumps(_icon_specification(), indent=2),
        encoding="utf-8",
    )


def test_normalized_bbox_to_crop_bounds_adds_padding() -> None:
    crop_bounds, element_bounds = normalized_bbox_to_crop_bounds(
        [25, 20, 20, 40],
        (200, 100),
        padding_ratio=0.1,
    )

    assert crop_bounds == (46, 16, 94, 64)
    assert element_bounds == (4, 4, 44, 44)


def test_crop_icon_regions_filters_strategy_and_preserves_input(tmp_path: Path) -> None:
    image_path = tmp_path / "source figure.png"
    _write_source_image(image_path)
    original_bytes = image_path.read_bytes()

    crops = crop_icon_regions(image_path, _icon_specification(), padding_ratio=0.1)

    assert len(crops) == 1
    assert crops[0].element_id == "element-icon"
    assert crops[0].semantic_description == "stacked server icon"
    assert crops[0].source_bbox == (25.0, 20.0, 20.0, 40.0)
    assert crops[0].crop.size == (48, 48)
    assert crops[0].annotated.size == crops[0].crop.size
    assert image_path.read_bytes() == original_bytes


def test_create_icon_mask_marks_only_element_bounds(tmp_path: Path) -> None:
    mask = create_icon_mask((20, 20), (5, 4, 15, 16))
    mask_path = tmp_path / "mask.png"
    mask.save(mask_path)

    with Image.open(mask_path) as saved:
        pixels = np.asarray(saved)
    assert pixels[0, 0] == 0
    assert pixels[4, 5] == 255
    assert pixels[15, 14] == 255
    assert pixels[16, 15] == 0


def test_crop_and_mask_clis_write_only_candidate_artifacts(tmp_path: Path) -> None:
    image_path = tmp_path / "source.png"
    spec_path = tmp_path / "figure reconstruction.json"
    _write_source_image(image_path)
    _write_spec(spec_path)
    artifacts_root = tmp_path / "artifacts"
    output_root = artifacts_root / "icon-jobs"

    crop_exit = crop_main(
        [str(image_path), str(spec_path), "--output-root", str(output_root)],
        artifacts_root=artifacts_root,
    )
    mask_exit = mask_main(
        [str(image_path), str(spec_path), "--output-root", str(output_root)],
        artifacts_root=artifacts_root,
    )

    assert crop_exit == 0
    assert mask_exit == 0
    icon_root = output_root / "element-icon"
    assert (icon_root / "source_crop.png").exists()
    assert (icon_root / "annotated_crop.png").exists()
    assert (icon_root / "source_mask.png").exists()
    assert not (output_root / "element-native").exists()


def test_icon_region_clis_expose_help(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as crop_exit:
        crop_main(["--help"])
    assert crop_exit.value.code == 0
    assert "--padding-ratio" in capsys.readouterr().out

    with pytest.raises(SystemExit) as mask_exit:
        mask_main(["--help"])
    assert mask_exit.value.code == 0
    assert "--output-root" in capsys.readouterr().out
