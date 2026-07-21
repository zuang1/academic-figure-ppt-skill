"""Deterministically estimate background and foreground colors."""

from __future__ import annotations

import argparse
import math
import sys
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import numpy.typing as npt
from PIL import Image, UnidentifiedImageError

from validate_spec import (
    ARTIFACTS_ROOT,
    JsonObject,
    SpecValidationError,
    resolve_artifact_output,
    write_validated_json,
)

PALETTE_SCHEMA_PATH = (
    Path(__file__).resolve().parents[1] / "assets" / "palette-extraction.schema.json"
)
DEFAULT_OUTPUT_PATH = ARTIFACTS_ROOT / "palette_extraction.json"
MAX_SAMPLED_PIXELS = 1_000_000
QUANTIZATION_STEP = 16


def _positive_integer(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("value must be at least 1")
    return parsed


def _load_sampled_rgba(image_path: Path) -> npt.NDArray[np.uint8]:
    try:
        with Image.open(image_path) as image:
            image.seek(0)
            rgba = np.asarray(image.convert("RGBA"), dtype=np.uint8)
    except FileNotFoundError as exc:
        raise SpecValidationError(f"image file not found: {image_path}") from exc
    except PermissionError as exc:
        raise SpecValidationError(f"permission denied: {image_path}") from exc
    except (UnidentifiedImageError, OSError) as exc:
        raise SpecValidationError(f"cannot read image {image_path}: {exc}") from exc

    height, width = rgba.shape[:2]
    stride = max(1, math.ceil(math.sqrt((height * width) / MAX_SAMPLED_PIXELS)))
    return rgba[::stride, ::stride]


def _opaque_rgb(rgba: npt.NDArray[np.uint8]) -> npt.NDArray[np.uint8]:
    flattened = rgba.reshape(-1, 4)
    return flattened[flattened[:, 3] > 0, :3]


def _quantize(rgb: npt.NDArray[np.uint8]) -> npt.NDArray[np.uint8]:
    return ((rgb.astype(np.uint16) // QUANTIZATION_STEP) * QUANTIZATION_STEP).astype(
        np.uint8
    )


def _color_entries(
    pixels: npt.NDArray[np.uint8],
    *,
    denominator: int,
    limit: int,
    confidence_scale: float,
) -> tuple[list[JsonObject], set[tuple[int, int, int]]]:
    if pixels.size == 0 or denominator == 0:
        return [], set()

    quantized = _quantize(pixels)
    bins, inverse, counts = np.unique(
        quantized,
        axis=0,
        return_inverse=True,
        return_counts=True,
    )
    order = sorted(
        range(len(counts)),
        key=lambda index: (-int(counts[index]), tuple(int(v) for v in bins[index])),
    )[:limit]

    entries: list[JsonObject] = []
    selected_bins: set[tuple[int, int, int]] = set()
    for index in order:
        count = int(counts[index])
        mask = inverse == index
        mean_rgb = np.rint(pixels[mask].mean(axis=0)).astype(np.uint8)
        rgb = [int(channel) for channel in mean_rgb]
        ratio = count / denominator
        entries.append(
            {
                "hex": "#{:02X}{:02X}{:02X}".format(*rgb),
                "rgb": rgb,
                "pixel_ratio": round(ratio, 6),
                "confidence": round(min(1.0, ratio * confidence_scale), 6),
            }
        )
        selected_bins.add(tuple(int(value) for value in bins[index]))
    return entries, selected_bins


def extract_palette(
    image_path: Path,
    *,
    background_count: int = 3,
    foreground_count: int = 8,
) -> JsonObject:
    """Return deterministic background candidates and a foreground palette."""
    if background_count < 1 or foreground_count < 1:
        raise SpecValidationError("palette counts must be at least 1")

    rgba = _load_sampled_rgba(image_path)
    opaque = _opaque_rgb(rgba)
    if opaque.size == 0:
        raise SpecValidationError("image contains no visible pixels")

    border = np.concatenate(
        (rgba[0, :, :], rgba[-1, :, :], rgba[:, 0, :], rgba[:, -1, :]),
        axis=0,
    )
    border_opaque = border[border[:, 3] > 0, :3]
    if border_opaque.size == 0:
        border_opaque = opaque

    backgrounds, background_bins = _color_entries(
        border_opaque,
        denominator=len(border_opaque),
        limit=background_count,
        confidence_scale=1.25,
    )

    quantized_opaque = _quantize(opaque)
    background_array = np.asarray(sorted(background_bins), dtype=np.uint8)
    if background_array.size:
        is_background = np.any(
            np.all(
                quantized_opaque[:, np.newaxis, :] == background_array[np.newaxis, :, :],
                axis=2,
            ),
            axis=1,
        )
        foreground_pixels = opaque[~is_background]
    else:
        foreground_pixels = opaque

    foreground, _ = _color_entries(
        foreground_pixels,
        denominator=len(opaque),
        limit=foreground_count,
        confidence_scale=4.0,
    )
    return {
        "background_candidates": backgrounds,
        "foreground_palette": foreground,
    }


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser."""
    parser = argparse.ArgumentParser(
        description="Estimate an image palette deterministically and write validated JSON."
    )
    parser.add_argument("image", type=Path, help="Input image path")
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help=f"Output JSON path beneath artifacts (default: {DEFAULT_OUTPUT_PATH})",
    )
    parser.add_argument(
        "--background-count",
        type=_positive_integer,
        default=3,
        help="Maximum background candidates (default: 3)",
    )
    parser.add_argument(
        "--foreground-count",
        type=_positive_integer,
        default=8,
        help="Maximum foreground colors (default: 8)",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    artifacts_root: Path = ARTIFACTS_ROOT,
) -> int:
    """Run the palette CLI and return its process exit code."""
    args = build_parser().parse_args(argv)
    image_path: Path = args.image.expanduser()
    try:
        output_path = resolve_artifact_output(
            args.output,
            artifacts_root=artifacts_root,
            input_paths=(image_path,),
        )
        result = extract_palette(
            image_path,
            background_count=args.background_count,
            foreground_count=args.foreground_count,
        )
        write_validated_json(result, output_path, PALETTE_SCHEMA_PATH)
    except SpecValidationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(f"WROTE: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

