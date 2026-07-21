"""Deterministically inspect image metadata without modifying pixels."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from validate_spec import (
    ARTIFACTS_ROOT,
    JsonObject,
    SpecValidationError,
    resolve_artifact_output,
    write_validated_json,
)

INSPECTION_SCHEMA_PATH = (
    Path(__file__).resolve().parents[1] / "assets" / "image-inspection.schema.json"
)
DEFAULT_OUTPUT_PATH = ARTIFACTS_ROOT / "image_inspection.json"


def inspect_image(image_path: Path) -> JsonObject:
    """Return deterministic metadata for an image file."""
    try:
        file_size = image_path.stat().st_size
        with Image.open(image_path) as image:
            width, height = image.size
            color_mode = image.mode
            has_alpha = color_mode in {"LA", "PA", "RGBA"} or (
                "transparency" in image.info
            )
            frame_count = int(getattr(image, "n_frames", 1))
            image.verify()
    except FileNotFoundError as exc:
        raise SpecValidationError(f"image file not found: {image_path}") from exc
    except PermissionError as exc:
        raise SpecValidationError(f"permission denied: {image_path}") from exc
    except (UnidentifiedImageError, OSError) as exc:
        raise SpecValidationError(f"cannot read image {image_path}: {exc}") from exc

    warnings: list[str] = []
    if frame_count > 1:
        warnings.append(
            f"Animated or multi-frame image detected; only frame 1 is inspected "
            f"({frame_count} frames total)."
        )
    if width < 64 or height < 64:
        warnings.append("Image is smaller than 64 px on at least one axis.")
    aspect_ratio = width / height
    if aspect_ratio > 4 or aspect_ratio < 0.25:
        warnings.append("Extreme aspect ratio may reduce PowerPoint readability.")
    if color_mode not in {"L", "LA", "P", "RGB", "RGBA"}:
        warnings.append(f"Uncommon color mode {color_mode!r} may require conversion.")

    return {
        "width_px": width,
        "height_px": height,
        "aspect_ratio": round(aspect_ratio, 6),
        "color_mode": color_mode,
        "has_alpha": has_alpha,
        "file_size_bytes": file_size,
        "warnings": warnings,
    }


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser."""
    parser = argparse.ArgumentParser(
        description="Inspect deterministic image metadata and write validated JSON."
    )
    parser.add_argument("image", type=Path, help="Input image path")
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help=f"Output JSON path beneath artifacts (default: {DEFAULT_OUTPUT_PATH})",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    artifacts_root: Path = ARTIFACTS_ROOT,
) -> int:
    """Run the inspection CLI and return its process exit code."""
    args = build_parser().parse_args(argv)
    image_path: Path = args.image.expanduser()
    try:
        output_path = resolve_artifact_output(
            args.output,
            artifacts_root=artifacts_root,
            input_paths=(image_path,),
        )
        result = inspect_image(image_path)
        write_validated_json(result, output_path, INSPECTION_SCHEMA_PATH)
    except SpecValidationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(f"WROTE: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

