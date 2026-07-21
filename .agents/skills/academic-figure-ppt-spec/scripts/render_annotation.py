"""Render deterministic region, element, and connector annotations."""

from __future__ import annotations

import argparse
import math
import sys
from collections.abc import Mapping, Sequence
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

DEFAULT_OUTPUT_PATH = ARTIFACTS_ROOT / "annotated_reference.png"
REGION_COLOR = (37, 99, 235, 255)
ELEMENT_COLOR = (5, 150, 105, 255)
CONNECTOR_COLOR = (220, 38, 38, 255)
LABEL_STROKE = (255, 255, 255, 230)


def normalized_bbox_to_pixels(
    bbox: Sequence[float],
    image_size: tuple[int, int],
) -> tuple[int, int, int, int]:
    """Convert normalized [x, y, width, height] to clamped pixel bounds."""
    if len(bbox) != 4:
        raise SpecValidationError("bbox must contain [x, y, width, height]")
    x, y, width, height = bbox
    image_width, image_height = image_size
    left = round((x / 100) * image_width)
    top = round((y / 100) * image_height)
    right = round(((x + width) / 100) * image_width) - 1
    bottom = round(((y + height) / 100) * image_height) - 1
    return (
        max(0, min(image_width - 1, left)),
        max(0, min(image_height - 1, top)),
        max(0, min(image_width - 1, right)),
        max(0, min(image_height - 1, bottom)),
    )


def _draw_dashed_line(
    draw: ImageDraw.ImageDraw,
    start: tuple[int, int],
    end: tuple[int, int],
    *,
    fill: tuple[int, int, int, int],
    width: int,
    dash_length: int = 8,
    gap_length: int = 5,
) -> None:
    delta_x = end[0] - start[0]
    delta_y = end[1] - start[1]
    distance = math.hypot(delta_x, delta_y)
    if distance == 0:
        return
    position = 0.0
    while position < distance:
        segment_end = min(position + dash_length, distance)
        start_ratio = position / distance
        end_ratio = segment_end / distance
        draw.line(
            (
                round(start[0] + delta_x * start_ratio),
                round(start[1] + delta_y * start_ratio),
                round(start[0] + delta_x * end_ratio),
                round(start[1] + delta_y * end_ratio),
            ),
            fill=fill,
            width=width,
        )
        position += dash_length + gap_length


def _draw_box(
    draw: ImageDraw.ImageDraw,
    bounds: tuple[int, int, int, int],
    *,
    fill: tuple[int, int, int, int],
    dashed: bool,
    width: int = 3,
) -> None:
    if not dashed:
        draw.rectangle(bounds, outline=fill, width=width)
        return
    left, top, right, bottom = bounds
    for start, end in (
        ((left, top), (right, top)),
        ((right, top), (right, bottom)),
        ((right, bottom), (left, bottom)),
        ((left, bottom), (left, top)),
    ):
        _draw_dashed_line(draw, start, end, fill=fill, width=width)


def _mapping_items(value: JsonValue | None) -> list[Mapping[str, JsonValue]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _bbox_from_item(item: Mapping[str, JsonValue]) -> list[float] | None:
    bbox = item.get("bbox")
    if not (
        isinstance(bbox, list)
        and len(bbox) == 4
        and all(isinstance(value, (int, float)) for value in bbox)
    ):
        return None
    return cast(list[float], bbox)


def _draw_label(
    draw: ImageDraw.ImageDraw,
    position: tuple[int, int],
    label: str,
    color: tuple[int, int, int, int],
) -> None:
    draw.text(
        position,
        label,
        fill=color,
        stroke_width=2,
        stroke_fill=LABEL_STROKE,
    )


def render_annotation(
    image_path: Path,
    specification: JsonObject,
) -> Image.Image:
    """Return an annotated copy while leaving the input image unchanged."""
    try:
        with Image.open(image_path) as source:
            source.seek(0)
            annotated = source.convert("RGBA")
    except FileNotFoundError as exc:
        raise SpecValidationError(f"image file not found: {image_path}") from exc
    except PermissionError as exc:
        raise SpecValidationError(f"permission denied: {image_path}") from exc
    except (UnidentifiedImageError, OSError) as exc:
        raise SpecValidationError(f"cannot read image {image_path}: {exc}") from exc

    draw = ImageDraw.Draw(annotated, "RGBA")
    element_centers: dict[str, tuple[int, int]] = {}

    for region in _mapping_items(specification.get("regions")):
        bbox = _bbox_from_item(region)
        identifier = region.get("id")
        if bbox is None or not isinstance(identifier, str):
            continue
        bounds = normalized_bbox_to_pixels(bbox, annotated.size)
        _draw_box(
            draw,
            bounds,
            fill=REGION_COLOR,
            dashed=bool(region.get("uncertainty")),
        )
        _draw_label(draw, (bounds[0] + 3, bounds[1] + 3), identifier, REGION_COLOR)

    for element in _mapping_items(specification.get("elements")):
        bbox = _bbox_from_item(element)
        identifier = element.get("id")
        if bbox is None or not isinstance(identifier, str):
            continue
        bounds = normalized_bbox_to_pixels(bbox, annotated.size)
        _draw_box(
            draw,
            bounds,
            fill=ELEMENT_COLOR,
            dashed=bool(element.get("uncertainty")),
        )
        _draw_label(draw, (bounds[0] + 3, bounds[1] + 3), identifier, ELEMENT_COLOR)
        element_centers[identifier] = (
            (bounds[0] + bounds[2]) // 2,
            (bounds[1] + bounds[3]) // 2,
        )

    for connector in _mapping_items(specification.get("connectors")):
        identifier = connector.get("id")
        source_id = connector.get("from_element")
        target_id = connector.get("to_element")
        if not all(isinstance(value, str) for value in (identifier, source_id, target_id)):
            continue
        start = element_centers.get(cast(str, source_id))
        end = element_centers.get(cast(str, target_id))
        if start is None or end is None:
            continue
        if connector.get("uncertainty"):
            _draw_dashed_line(
                draw,
                start,
                end,
                fill=CONNECTOR_COLOR,
                width=3,
            )
        else:
            draw.line((*start, *end), fill=CONNECTOR_COLOR, width=3)
        midpoint = ((start[0] + end[0]) // 2, (start[1] + end[1]) // 2)
        _draw_label(draw, midpoint, cast(str, identifier), CONNECTOR_COLOR)

    return annotated


def _save_png(image: Image.Image, output_path: Path) -> None:
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = output_path.with_suffix(".tmp.png")
        image.save(temporary_path, format="PNG")
        temporary_path.replace(output_path)
    except PermissionError as exc:
        raise SpecValidationError(f"permission denied writing: {output_path}") from exc
    except OSError as exc:
        raise SpecValidationError(f"cannot write {output_path}: {exc}") from exc


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser."""
    parser = argparse.ArgumentParser(
        description="Render IDs and uncertain geometry on a copy of the source image."
    )
    parser.add_argument("image", type=Path, help="Input image path")
    parser.add_argument("spec", type=Path, help="Validated reconstruction JSON path")
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help=f"Output PNG path beneath artifacts (default: {DEFAULT_OUTPUT_PATH})",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    artifacts_root: Path = ARTIFACTS_ROOT,
) -> int:
    """Run the annotation CLI and return its process exit code."""
    args = build_parser().parse_args(argv)
    image_path: Path = args.image.expanduser()
    spec_path: Path = args.spec.expanduser()
    try:
        output_path = resolve_artifact_output(
            args.output,
            artifacts_root=artifacts_root,
            input_paths=(image_path, spec_path),
        )
        issues = validate_files(spec_path, DEFAULT_SCHEMA_PATH)
        if issues:
            details = "; ".join(str(issue) for issue in issues)
            raise SpecValidationError(f"invalid reconstruction specification: {details}")
        specification = load_json_object(spec_path)
        annotated = render_annotation(image_path, specification)
        _save_png(annotated, output_path)
    except SpecValidationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(f"WROTE: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

