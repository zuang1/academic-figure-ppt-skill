"""Create deterministic rectangular masks for prepared icon crops."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

import numpy as np
from PIL import Image

from crop_icon_regions import (
    DEFAULT_OUTPUT_ROOT,
    IconCrop,
    _padding_ratio,
    crop_icon_regions,
    save_png,
)
from validate_spec import (
    ARTIFACTS_ROOT,
    DEFAULT_SCHEMA_PATH,
    SpecValidationError,
    load_json_object,
    resolve_artifact_output,
    validate_files,
)


def create_icon_mask(
    size: tuple[int, int],
    element_bounds: tuple[int, int, int, int],
) -> Image.Image:
    """Create an L-mode mask: white candidate box on a black background."""
    width, height = size
    left, top, right, bottom = element_bounds
    pixels = np.zeros((height, width), dtype=np.uint8)
    pixels[max(0, top) : min(height, bottom), max(0, left) : min(width, right)] = 255
    return Image.fromarray(pixels, mode="L")


def save_icon_masks(crops: Sequence[IconCrop], output_root: Path) -> None:
    """Save one source_mask.png for each icon crop."""
    for crop in crops:
        mask = create_icon_mask(crop.crop.size, crop.element_bounds)
        save_png(mask, output_root / crop.element_id / "source_mask.png")


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser."""
    parser = argparse.ArgumentParser(
        description="Create deterministic masks for GPT_IMAGE_VECTOR_PREP elements."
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
    """Run the icon mask CLI and return its process exit code."""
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
        save_icon_masks(crops, output_root)
    except SpecValidationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(f"PREPARED MASKS: {len(crops)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

