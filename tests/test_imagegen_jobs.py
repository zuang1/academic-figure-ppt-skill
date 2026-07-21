"""Tests for prepared icon image-generation job packages."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = ROOT / ".agents" / "skills" / "academic-figure-ppt-spec"
SCRIPT_DIR = SKILL_ROOT / "scripts"
FIXTURES = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(SCRIPT_DIR))

from build_imagegen_jobs import ICON_JOB_SCHEMA_PATH, main  # noqa: E402
from validate_spec import JsonObject, load_json_object, validate_json_output  # noqa: E402


def _write_source_image(path: Path) -> None:
    pixels = np.full((80, 120, 3), 255, dtype=np.uint8)
    pixels[20:60, 30:70] = (25, 90, 170)
    Image.fromarray(pixels, mode="RGB").save(path)


def _job_specification() -> JsonObject:
    specification = copy.deepcopy(
        load_json_object(FIXTURES / "valid-minimal-spec.json")
    )
    elements = specification["elements"]
    assert isinstance(elements, list)
    element = elements[0]
    assert isinstance(element, dict)
    element.update(
        {
            "id": "element-server",
            "element_type": "icon",
            "bbox": [25, 25, 34, 50],
            "reconstruction_strategy": "GPT_IMAGE_VECTOR_PREP",
            "ppt_shape": None,
            "content": "Server",
            "confidence": 0.88,
        }
    )
    specification["icon_candidates"] = [
        {
            "id": "candidate-server",
            "element_id": "element-server",
            "description": "three-tier server appliance icon",
            "reconstruction_strategy": "GPT_IMAGE_VECTOR_PREP",
            "status": "planned",
        }
    ]
    drawing_sequence = specification["drawing_sequence"]
    assert isinstance(drawing_sequence, list)
    step = drawing_sequence[0]
    assert isinstance(step, dict)
    step["target_ids"] = ["element-server"]
    return specification


def _write_spec(path: Path) -> None:
    path.write_text(
        json.dumps(_job_specification(), indent=2),
        encoding="utf-8",
    )


def test_build_jobs_creates_complete_prepared_package(tmp_path: Path) -> None:
    image_path = tmp_path / "source figure.png"
    spec_path = tmp_path / "figure reconstruction.json"
    _write_source_image(image_path)
    _write_spec(spec_path)
    original_bytes = image_path.read_bytes()
    artifacts_root = tmp_path / "artifacts"
    output_root = artifacts_root / "icon-jobs"

    exit_code = main(
        [str(image_path), str(spec_path), "--output-root", str(output_root)],
        artifacts_root=artifacts_root,
    )

    assert exit_code == 0
    job_root = output_root / "element-server"
    assert {path.name for path in job_root.iterdir()} == {
        "source_crop.png",
        "source_mask.png",
        "annotated_crop.png",
        "prompt.md",
        "job.json",
    }
    assert image_path.read_bytes() == original_bytes
    assert not (job_root / "generated_icon.png").exists()

    job = load_json_object(job_root / "job.json")
    assert validate_json_output(job, ICON_JOB_SCHEMA_PATH) == []
    assert set(job) == {
        "element_id",
        "semantic_description",
        "source_image",
        "source_bbox",
        "crop_path",
        "mask_path",
        "prompt_path",
        "expected_output_path",
        "preserve",
        "remove",
        "prohibited_changes",
        "background",
        "target_style",
        "target_palette",
        "status",
        "confidence",
    }
    assert job["element_id"] == "element-server"
    assert job["semantic_description"] == "three-tier server appliance icon"
    assert job["status"] == "prepared"
    assert job["background"] == "transparent"
    assert job["confidence"] == 0.88
    assert job["crop_path"] == "artifacts/icon-jobs/element-server/source_crop.png"
    assert job["expected_output_path"].endswith("generated_icon.png")

    generated_job = copy.deepcopy(job)
    generated_job["status"] = "generated"
    generated_job["generated_file"] = generated_job["expected_output_path"]
    generated_job["generation_method"] = "CODEX_BUILTIN_IMAGEGEN"
    assert validate_json_output(generated_job, ICON_JOB_SCHEMA_PATH) == []

    skipped_job = copy.deepcopy(job)
    skipped_job["status"] = "skipped"
    assert validate_json_output(skipped_job, ICON_JOB_SCHEMA_PATH) == []

    incomplete_generated_job = copy.deepcopy(job)
    incomplete_generated_job["status"] = "generated"
    assert validate_json_output(incomplete_generated_job, ICON_JOB_SCHEMA_PATH)


def test_prompt_contains_all_preservation_and_prohibition_rules(tmp_path: Path) -> None:
    image_path = tmp_path / "source.png"
    spec_path = tmp_path / "spec.json"
    _write_source_image(image_path)
    _write_spec(spec_path)
    artifacts_root = tmp_path / "artifacts"
    output_root = artifacts_root / "icon-jobs"

    assert (
        main(
            [str(image_path), str(spec_path), "--output-root", str(output_root)],
            artifacts_root=artifacts_root,
        )
        == 0
    )
    prompt = (output_root / "element-server" / "prompt.md").read_text(
        encoding="utf-8"
    )
    required_phrases = (
        "Preserve the original outer silhouette",
        "Preserve the observed viewing angle",
        "Preserve the number of visible components",
        "Preserve the relative proportions",
        "Remove the background",
        "Remove all text",
        "Remove all arrows",
        "Remove compression noise",
        "Do not add any new graphic",
        "Do not add text",
        "Do not add shadows",
        "transparent background",
        "Generate only the current icon, not the full paper figure",
    )
    for phrase in required_phrases:
        assert phrase in prompt


def test_job_cli_rejects_output_outside_artifacts(tmp_path: Path) -> None:
    image_path = tmp_path / "source.png"
    spec_path = tmp_path / "spec.json"
    _write_source_image(image_path)
    _write_spec(spec_path)
    artifacts_root = tmp_path / "artifacts"
    outside_root = tmp_path / "outside-jobs"

    exit_code = main(
        [str(image_path), str(spec_path), "--output-root", str(outside_root)],
        artifacts_root=artifacts_root,
    )

    assert exit_code == 2
    assert not outside_root.exists()


def test_job_cli_exposes_help(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--help"])

    assert exc_info.value.code == 0
    help_text = capsys.readouterr().out
    assert "without" in help_text
    assert "invoking image generation" in help_text
