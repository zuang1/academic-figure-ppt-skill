# Figure reconstruction specification v0.3

## Contents

- [Purpose and boundary](#purpose-and-boundary)
- [Output package](#output-package)
- [Deterministic preprocessing](#deterministic-preprocessing)
- [Icon preparation jobs](#icon-preparation-jobs)
- [Coordinate system](#coordinate-system)
- [Top-level JSON fields](#top-level-json-fields)
- [Element strategy](#element-strategy)
- [Relationships and drawing order](#relationships-and-drawing-order)
- [Uncertainty and validation](#uncertainty-and-validation)
- [Markdown report](#markdown-report)
- [Phase-one limits](#phase-one-limits)

## Purpose and boundary

Use this format to describe how to redraw the visible design of an academic figure in PowerPoint. Record geometry, visual styling, labels, connectors, grouping, z-order, icon treatment, and construction order. Do not explain scientific contributions, judge method correctness, or analyze results.

The machine-readable source of truth is `assets/figure-reconstruction.schema.json`, which uses JSON Schema Draft 2020-12. Validate every JSON result with `scripts/validate_spec.py`.

## Output package

Write the package under `artifacts/`:

```text
artifacts/
├── figure_reconstruction.md
├── figure_reconstruction.json
├── annotated_reference.png
└── assets/
```

Do not overwrite the input image. In v0.3, use only the bundled deterministic Pillow/NumPy scripts for metadata inspection, palette estimation, annotation rendering, and icon-job preparation. Render `annotated_reference.png` from the source plus the validated reconstruction specification.

Use `assets/` only for reconstruction assets actually needed by the specification. Do not download external assets during phase one.

## Deterministic preprocessing

Use `scripts/inspect_image.py` to write image dimensions, aspect ratio, color mode, alpha presence, file size, and warnings. Validate its JSON with `assets/image-inspection.schema.json`.

Use `scripts/extract_palette.py` to estimate border-based background candidates and quantized foreground colors. Every color entry contains `hex`, `rgb`, `pixel_ratio`, and `confidence`. Validate its JSON with `assets/palette-extraction.schema.json`. Treat these colors as deterministic estimates, not semantic interpretation.

Use `scripts/render_annotation.py` to draw region IDs, element IDs, and connector IDs on a copy of the source. Convert normalized coordinates to pixels, and draw uncertain regions or objects with dashed outlines. Validate the reconstruction JSON before rendering.

All formal CLI outputs must resolve beneath the repository `artifacts/` directory. Never use an input path as an output path.

## Icon preparation jobs

For each element whose `reconstruction_strategy` is `GPT_IMAGE_VECTOR_PREP`, run `scripts/build_imagegen_jobs.py` to create `artifacts/icon-jobs/<element-id>/`. The task folder contains `source_crop.png`, `source_mask.png`, `annotated_crop.png`, `prompt.md`, and a Schema-validated `job.json`.

Use `references/imagegen-icon-prompt-template.md` as the deterministic prompt source. Preserve the observed silhouette, viewing angle, component count, and proportions. Request removal of the background, text, arrows, and compression noise. Prohibit new graphics, new text, shadows, three-dimensional effects, and full-figure generation.

Keep every initial job at `status: prepared`. Run Codex's built-in `$imagegen` only for validated `GPT_IMAGE_VECTOR_PREP` jobs with all four prerequisite files present, and process at most three per request. On success, write the accepted raster to `expected_output_path`, set `status` to `generated`, and record `generated_file` plus `generation_method: CODEX_BUILTIN_IMAGEGEN`. If built-in image generation is unavailable or unsuccessful, set `status` to `skipped`, preserve the package, and use `EXTERNAL_SVG_SEARCH` or `RASTER_PRESERVATION` as the reconstruction fallback. Never use the OpenAI Python SDK or require an API key.

## Coordinate system

Set `canvas.coordinate_system` to `normalized_0_100`. Express every `bbox` as:

```json
[x, y, width, height]
```

Measure `x` from the left and `y` from the top. Keep each component between 0 and 100 and also satisfy `x + width <= 100` and `y + height <= 100`. Prefer one decimal place when visual estimation does not justify more precision.

## Top-level JSON fields

Include every field below:

| Field | Purpose |
| --- | --- |
| `schema_version` | Use `0.3.0`. |
| `source` | Identify the source file, figure class, and visual-only scope without machine-specific absolute paths. |
| `canvas` | Record aspect ratio, normalized coordinate system, background, and reading order. |
| `regions` | Describe major spatial divisions with bounding boxes and order. |
| `palette` | Assign reusable IDs to visible colors and their roles. |
| `text_styles` | Define font hierarchy, size, weight, color, and alignment. |
| `elements` | Describe each visible module, label, icon, equation, container, or decoration. |
| `connectors` | Record endpoints, routing, line appearance, and arrowheads. |
| `groups` | Record logical drawing groups and their member elements. |
| `icon_candidates` | Record icon appearance and the preferred reconstruction treatment. |
| `external_assets` | Record required non-native assets; keep empty when none are allowed or needed. |
| `drawing_sequence` | Give ordered PowerPoint construction steps. |
| `validation` | Confirm Schema validation and disclose warnings and uncertainties. |

Use stable IDs such as `region-main`, `element-encoder`, `connector-01`, and `style-label`. IDs must be unique within their collection. References in connectors, groups, icon candidates, and drawing steps must point to existing IDs.

## Element strategy

Set each element's `reconstruction_strategy` to exactly one of:

1. `PPT_BASIC_SHAPE` — one native PowerPoint shape.
2. `PPT_COMPOSITE_SHAPE` — a group or merge of native shapes.
3. `PPT_FREEFORM` — a manually drawn PowerPoint freeform path.
4. `SVG_CODE_GENERATION` — directly write clean geometric SVG code.
5. `GPT_IMAGE_VECTOR_PREP` — isolate or clean an icon with GPT Image 2, then vectorize separately.
6. `EXTERNAL_SVG_SEARCH` — retrieve a suitable external SVG with provenance and license review.
7. `RASTER_PRESERVATION` — retain a transparent PNG as the fallback.
8. `EQUATION` — recreate mathematical notation with PowerPoint's equation tooling.

Choose the earliest viable strategy. Do not treat GPT Image 2 as an SVG generator. During phase one, strategies 5 and 6 may be documented only as deferred recommendations and must not be executed.

For each element, provide a PowerPoint shape name in `ppt_shape` when applicable. Use `null` when no native mapping is honest. Store fill, stroke, stroke width, and text color in `style`. Associate visible text with a declared `text_style_id`.

## Relationships and drawing order

Use `connectors` for visible lines or arrows. Name both endpoint elements, describe straight/orthogonal/curved routing, and record start and end arrowheads. Do not infer a semantic relationship beyond the visible direction and label.

Use `groups` for components that should move or resize together. Use `z_index` on regions, elements, connectors, and groups; lower values are drawn earlier and sit behind higher values.

Make `drawing_sequence` executable by a PowerPoint author. Start with the canvas and large regions, then containers, repeated modules, connectors, labels, icons, and final alignment checks. Each step names target IDs and a concise operation.

## Uncertainty and validation

Never silently guess. Put element-specific ambiguity in `elements[].uncertainty` and package-level ambiguity in `validation.uncertainties`. Examples include illegible supplied text, ambiguous arrow direction, approximate color, unclear overlap, or a partially occluded icon.

Set `validation.schema_validated` to `true` only after the JSON passes the bundled Schema. Keep `validation.schema_errors` empty in a deliverable. Use `complete_with_warnings` when a non-fatal issue remains.

The validator also checks that bounding boxes remain inside the canvas, collection IDs are unique, and element references resolve. Schema-valid JSON can still be visually inaccurate; use warnings and uncertainties to disclose that risk.

## Markdown report

Make `figure_reconstruction.md` readable without opening the JSON. Include:

1. scope and source;
2. canvas and region overview;
3. palette and typography;
4. element inventory with bounding boxes and strategies;
5. connector, grouping, and layer summary;
6. icon and external-asset plan;
7. numbered drawing sequence;
8. uncertainties, validation status, and output-file status.

Keep scientific interpretation out of the report.

## Phase-one limits

Do not call `$imagegen`, GPT Image 2, or any external API. Do not use OCR, SVG tracing, Iconfont download, system-software installation, or PPTX generation. Permit only deterministic local color estimation through `extract_palette.py`. Do not access the network in validation or tests.
