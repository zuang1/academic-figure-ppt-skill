"""Build deferred icon image-generation job packages without executing them."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from crop_icon_regions import (
    DEFAULT_OUTPUT_ROOT,
    IconCrop,
    _padding_ratio,
    crop_icon_regions,
    save_png,
)
from create_icon_masks import create_icon_mask
from validate_spec import (
    ARTIFACTS_ROOT,
    DEFAULT_SCHEMA_PATH,
    PROJECT_ROOT,
    JsonObject,
    SpecValidationError,
    load_json_object,
    resolve_artifact_output,
    validate_files,
    validate_json_output,
    write_validated_json,
)

SKILL_ROOT = Path(__file__).resolve().parents[1]
PROMPT_TEMPLATE_PATH = SKILL_ROOT / "references" / "imagegen-icon-prompt-template.md"
ICON_JOB_SCHEMA_PATH = SKILL_ROOT / "assets" / "icon-job.schema.json"
TARGET_STYLE = "clean flat vector-ready icon faithful to the source"
PRESERVE = [
    "original outer silhouette",
    "observed viewing angle",
    "visible component count",
    "relative component proportions",
]
REMOVE = [
    "background",
    "text",
    "arrows and connector fragments",
    "compression noise and edge artifacts",
]
PROHIBITED_CHANGES = [
    "adding new graphics or components",
    "adding text or labels",
    "adding shadows or three-dimensional effects",
    "generating the full paper figure instead of the current icon",
]


def _read_prompt_template(template_path: Path) -> str:
    try:
        return template_path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise SpecValidationError(f"prompt template not found: {template_path}") from exc
    except PermissionError as exc:
        raise SpecValidationError(f"permission denied: {template_path}") from exc
    except OSError as exc:
        raise SpecValidationError(f"cannot read {template_path}: {exc}") from exc


def _target_palette(specification: JsonObject) -> list[str]:
    palette = specification.get("palette")
    if not isinstance(palette, list):
        return ["#000000"]
    colors: list[str] = []
    for entry in palette:
        if not isinstance(entry, dict):
            continue
        color = entry.get("color")
        if isinstance(color, str):
            normalized = color[:7].upper()
            if normalized not in colors:
                colors.append(normalized)
    return colors or ["#000000"]


def build_prompt(
    crop: IconCrop,
    target_palette: Sequence[str],
    template: str,
) -> str:
    """Fill the deterministic icon prompt template."""
    replacements = {
        "{{ELEMENT_ID}}": crop.element_id,
        "{{SEMANTIC_DESCRIPTION}}": crop.semantic_description,
        "{{TARGET_STYLE}}": TARGET_STYLE,
        "{{TARGET_PALETTE}}": ", ".join(target_palette),
    }
    prompt = template
    for marker, value in replacements.items():
        prompt = prompt.replace(marker, value)
    return prompt


def _portable_source_path(image_path: Path) -> str:
    resolved = image_path.expanduser().resolve()
    try:
        return resolved.relative_to(PROJECT_ROOT.resolve()).as_posix()
    except ValueError:
        return resolved.name


def _artifact_display_path(path: Path, artifacts_root: Path) -> str:
    relative = path.resolve().relative_to(artifacts_root.resolve())
    return (Path("artifacts") / relative).as_posix()


def build_job(
    crop: IconCrop,
    *,
    image_path: Path,
    element_root: Path,
    artifacts_root: Path,
    target_palette: Sequence[str],
) -> JsonObject:
    """Build one Schema-ready prepared job object."""
    return {
        "element_id": crop.element_id,
        "semantic_description": crop.semantic_description,
        "source_image": _portable_source_path(image_path),
        "source_bbox": list(crop.source_bbox),
        "crop_path": _artifact_display_path(
            element_root / "source_crop.png", artifacts_root
        ),
        "mask_path": _artifact_display_path(
            element_root / "source_mask.png", artifacts_root
        ),
        "prompt_path": _artifact_display_path(element_root / "prompt.md", artifacts_root),
        "expected_output_path": _artifact_display_path(
            element_root / "generated_icon.png", artifacts_root
        ),
        "preserve": list(PRESERVE),
        "remove": list(REMOVE),
        "prohibited_changes": list(PROHIBITED_CHANGES),
        "background": "transparent",
        "target_style": TARGET_STYLE,
        "target_palette": list(target_palette),
        "status": "prepared",
        "confidence": crop.confidence,
    }


def _write_prompt(prompt: str, prompt_path: Path) -> None:
    try:
        prompt_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = prompt_path.with_suffix(".md.tmp")
        temporary_path.write_text(prompt, encoding="utf-8")
        temporary_path.replace(prompt_path)
    except PermissionError as exc:
        raise SpecValidationError(f"permission denied writing: {prompt_path}") from exc
    except OSError as exc:
        raise SpecValidationError(f"cannot write {prompt_path}: {exc}") from exc


def prepare_icon_jobs(
    image_path: Path,
    specification: JsonObject,
    output_root: Path,
    *,
    artifacts_root: Path,
    padding_ratio: float = 0.1,
    template_path: Path = PROMPT_TEMPLATE_PATH,
) -> list[Path]:
    """Create complete prepared task folders for all eligible elements."""
    crops = crop_icon_regions(
        image_path,
        specification,
        padding_ratio=padding_ratio,
    )
    palette = _target_palette(specification)
    template = _read_prompt_template(template_path)
    job_paths: list[Path] = []

    for crop in crops:
        element_root = output_root / crop.element_id
        job = build_job(
            crop,
            image_path=image_path,
            element_root=element_root,
            artifacts_root=artifacts_root,
            target_palette=palette,
        )
        issues = validate_json_output(job, ICON_JOB_SCHEMA_PATH)
        if issues:
            details = "; ".join(str(issue) for issue in issues)
            raise SpecValidationError(f"generated icon job is invalid: {details}")

        prompt = build_prompt(crop, palette, template)
        save_png(crop.crop, element_root / "source_crop.png")
        save_png(
            create_icon_mask(crop.crop.size, crop.element_bounds),
            element_root / "source_mask.png",
        )
        save_png(crop.annotated, element_root / "annotated_crop.png")
        _write_prompt(prompt, element_root / "prompt.md")
        job_path = element_root / "job.json"
        write_validated_json(job, job_path, ICON_JOB_SCHEMA_PATH)
        job_paths.append(job_path)
    return job_paths


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser."""
    parser = argparse.ArgumentParser(
        description=(
            "Prepare local icon task packages for GPT_IMAGE_VECTOR_PREP elements "
            "without invoking image generation."
        )
    )
    parser.add_argument("image", type=Path, help="Input figure image")
    parser.add_argument("spec", type=Path, help="figure_reconstruction.json")
    parser.add_argument(
        "--output-root",
        type=Path,
        default=DEFAULT_OUTPUT_ROOT,
        help=f"Job root beneath artifacts (default: {DEFAULT_OUTPUT_ROOT})",
    )
    parser.add_argument(
        "--padding-ratio",
        type=_padding_ratio,
        default=0.1,
        help="Padding relative to the longer icon edge (default: 0.1)",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    artifacts_root: Path = ARTIFACTS_ROOT,
) -> int:
    """Run the job builder CLI and return its process exit code."""
    args = build_parser().parse_args(argv)
    image_path: Path = args.image.expanduser()
    spec_path: Path = args.spec.expanduser()
    try:
        output_root = resolve_artifact_output(
            args.output_root,
            artifacts_root=artifacts_root,
            input_paths=(image_path, spec_path),
        )
        issues = validate_files(spec_path, DEFAULT_SCHEMA_PATH)
        if issues:
            details = "; ".join(str(issue) for issue in issues)
            raise SpecValidationError(f"invalid reconstruction specification: {details}")
        specification = load_json_object(spec_path)
        job_paths = prepare_icon_jobs(
            image_path,
            specification,
            output_root,
            artifacts_root=artifacts_root,
            padding_ratio=args.padding_ratio,
        )
    except SpecValidationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(f"PREPARED JOBS: {len(job_paths)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
