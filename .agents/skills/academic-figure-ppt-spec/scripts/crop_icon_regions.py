"""Crop deterministic source regions for deferred icon preparation jobs."""

from __future__ import annotations

import argparse
import math
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from PIL import Image, ImageDraw, UnidentifiedImageError

from validate_spec import (
    ARTIFACTS_ROOT,
    DEFAULT_SCHEMA_PATH,
    JsonObject,
    JsonValue,
    SpecValidationError,
    load_json_object,
    resolve_artifact_output,
    validate_files,
)

DEFAULT_OUTPUT_ROOT = ARTIFACTS_ROOT / "icon-jobs"
ANNOTATION_COLOR = (220, 38, 38, 255)
LABEL_STROKE = (255, 255, 255, 230)


@dataclass(frozen=True, slots=True)
class IconCrop:
    """Hold one icon crop and its deterministic geometry."""

    element_id: str
    semantic_description: str
    source_bbox: tuple[float, float, float, float]
    confidence: float
    crop: Image.Image
    annotated: Image.Image
    element_bounds: tuple[int, int, int, int]


def _mapping_items(value: JsonValue | None) -> list[Mapping[str, JsonValue]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _bbox_from_element(
    element: Mapping[str, JsonValue],
) -> tuple[float, float, float, float]:
    bbox = element.get("bbox")
    if not (
        isinstance(bbox, list)
        and len(bbox) == 4
        and all(isinstance(value, (int, float)) for value in bbox)
    ):
        raise SpecValidationError("icon element has an invalid bbox")
    values = tuple(float(value) for value in bbox)
    return cast(tuple[float, float, float, float], values)


def normalized_bbox_to_crop_bounds(
    bbox: Sequence[float],
    image_size: tuple[int, int],
    *,
    padding_ratio: float = 0.1,
) -> tuple[tuple[int, int, int, int], tuple[int, int, int, int]]:
    """Return padded crop bounds and element bounds within that crop."""
    if len(bbox) != 4:
        raise SpecValidationError("bbox must contain [x, y, width, height]")
    if not 0 <= padding_ratio <= 0.5:
        raise SpecValidationError("padding ratio must be between 0 and 0.5")

    x, y, width, height = bbox
    image_width, image_height = image_size
    left = math.floor((x / 100) * image_width)
    top = math.floor((y / 100) * image_height)
    right = math.ceil(((x + width) / 100) * image_width)
    bottom = math.ceil(((y + height) / 100) * image_height)
    left = max(0, min(image_width - 1, left))
    top = max(0, min(image_height - 1, top))
    right = max(left + 1, min(image_width, right))
    bottom = max(top + 1, min(image_height, bottom))

    padding = round(max(right - left, bottom - top) * padding_ratio)
    crop_left = max(0, left - padding)
    crop_top = max(0, top - padding)
    crop_right = min(image_width, right + padding)
    crop_bottom = min(image_height, bottom + padding)
    crop_bounds = (crop_left, crop_top, crop_right, crop_bottom)
    element_bounds = (
        left - crop_left,
        top - crop_top,
        right - crop_left,
        bottom - crop_top,
    )
    return crop_bounds, element_bounds


def _semantic_descriptions(specification: JsonObject) -> dict[str, str]:
    descriptions: dict[str, str] = {}
    for candidate in _mapping_items(specification.get("icon_candidates")):
        element_id = candidate.get("element_id")
        description = candidate.get("description")
        if isinstance(element_id, str) and isinstance(description, str):
            descriptions[element_id] = description
    return descriptions


def crop_icon_regions(
    image_path: Path,
    specification: JsonObject,
    *,
    padding_ratio: float = 0.1,
) -> list[IconCrop]:
    """Crop only elements using GPT_IMAGE_VECTOR_PREP, without altering input."""
    try:
        with Image.open(image_path) as source:
            source.seek(0)
            image = source.convert("RGBA")
    except FileNotFoundError as exc:
        raise SpecValidationError(f"image file not found: {image_path}") from exc
    except PermissionError as exc:
        raise SpecValidationError(f"permission denied: {image_path}") from exc
    except (UnidentifiedImageError, OSError) as exc:
        raise SpecValidationError(f"cannot read image {image_path}: {exc}") from exc

    descriptions = _semantic_descriptions(specification)
    results: list[IconCrop] = []
    for element in _mapping_items(specification.get("elements")):
        if element.get("reconstruction_strategy") != "GPT_IMAGE_VECTOR_PREP":
            continue
        element_id = element.get("id")
        if not isinstance(element_id, str):
            raise SpecValidationError("icon element is missing a valid id")
        bbox = _bbox_from_element(element)
        crop_bounds, element_bounds = normalized_bbox_to_crop_bounds(
            bbox,
            image.size,
            padding_ratio=padding_ratio,
        )
        crop = image.crop(crop_bounds)
        annotated = crop.copy()
        draw = ImageDraw.Draw(annotated, "RGBA")
        left, top, right, bottom = element_bounds
        draw.rectangle(
            (left, top, right - 1, bottom - 1),
            outline=ANNOTATION_COLOR,
            width=3,
        )
        draw.text(
            (left + 3, top + 3),
            element_id,
            fill=ANNOTATION_COLOR,
            stroke_width=2,
            stroke_fill=LABEL_STROKE,
        )
        content = element.get("content")
        semantic_description = descriptions.get(element_id)
        if semantic_description is None and isinstance(content, str) and content.strip():
            semantic_description = content.strip()
        if semantic_description is None:
            semantic_description = f"Visual icon candidate {element_id}"
        confidence_value = element.get("confidence")
        confidence = (
            float(confidence_value)
            if isinstance(confidence_value, (int, float))
            else 0.0
        )
        results.append(
            IconCrop(
                element_id=element_id,
                semantic_description=semantic_description,
                source_bbox=bbox,
                confidence=confidence,
                crop=crop,
                annotated=annotated,
                element_bounds=element_bounds,
            )
        )
    return results


def save_png(image: Image.Image, output_path: Path) -> None:
    """Atomically save a PNG image."""
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = output_path.with_suffix(".tmp.png")
        image.save(temporary_path, format="PNG")
        temporary_path.replace(output_path)
    except PermissionError as exc:
        raise SpecValidationError(f"permission denied writing: {output_path}") from exc
    except OSError as exc:
        raise SpecValidationError(f"cannot write {output_path}: {exc}") from exc


def save_icon_crops(crops: Sequence[IconCrop], output_root: Path) -> None:
    """Save source and annotated crop files for each candidate."""
    for crop in crops:
        element_root = output_root / crop.element_id
        save_png(crop.crop, element_root / "source_crop.png")
        save_png(crop.annotated, element_root / "annotated_crop.png")


def _padding_ratio(value: str) -> float:
    parsed = float(value)
    if not 0 <= parsed <= 0.5:
        raise argparse.ArgumentTypeError("padding ratio must be between 0 and 0.5")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser."""
    parser = argparse.ArgumentParser(
        description="Crop GPT_IMAGE_VECTOR_PREP elements into artifact job folders."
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
    """Run the icon crop CLI and return its process exit code."""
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
        crops = crop_icon_regions(
            image_path,
            specification,
            padding_ratio=args.padding_ratio,
        )
        save_icon_crops(crops, output_root)
    except SpecValidationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(f"PREPARED CROPS: {len(crops)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

