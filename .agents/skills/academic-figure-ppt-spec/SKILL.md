---
name: academic-figure-ppt-spec
description: Analyze only the visual structure of computer-science paper method diagrams, framework diagrams, flowcharts, network architecture diagrams, and conceptual figures, then produce a structured, schema-validated reconstruction specification for redrawing them in PowerPoint. Use when a user wants an academic figure's canvas, layout, shapes, colors, text, connectors, layers, icons, uncertainties, or drawing order documented, or wants prepared GPT_IMAGE_VECTOR_PREP icon jobs executed through Codex's built-in $imagegen without interpreting research contributions, method correctness, or experimental results.
---

# Academic Figure PowerPoint Specification

## Workflow

1. Inspect the supplied figure visually. Use the deterministic scripts for image metadata, palette estimation, annotation rendering, and icon-job preparation. Do not use OCR, external APIs, downloads, or paper-content analysis.
2. Read [references/reconstruction-schema.md](references/reconstruction-schema.md) before creating the specification.
3. Describe only observable visual structure. Preserve uncertain text or geometry as uncertainty instead of guessing.
4. Map every drawable element to the highest viable reconstruction strategy in this order:
   `PPT_BASIC_SHAPE`, `PPT_COMPOSITE_SHAPE`, `PPT_FREEFORM`, `SVG_CODE_GENERATION`, `GPT_IMAGE_VECTOR_PREP`, `EXTERNAL_SVG_SEARCH`, `RASTER_PRESERVATION`, `EQUATION`.
5. Keep OCR, external APIs, Python image SDKs, external SVG retrieval, SVG tracing, Iconfont downloads, and PPTX generation disabled. Use Codex's built-in `$imagegen` only through the eligibility and task-package workflow below.
6. Write results beneath `artifacts/` without changing the source image:
   - `figure_reconstruction.md`
   - `figure_reconstruction.json`
   - `annotated_reference.png`
   - `assets/`
7. Run deterministic preprocessing as needed:

   ```powershell
   uv run python .agents/skills/academic-figure-ppt-spec/scripts/inspect_image.py input.png --output artifacts/image_inspection.json
   uv run python .agents/skills/academic-figure-ppt-spec/scripts/extract_palette.py input.png --output artifacts/palette_extraction.json
   uv run python .agents/skills/academic-figure-ppt-spec/scripts/render_annotation.py input.png artifacts/figure_reconstruction.json --output artifacts/annotated_reference.png
   ```

   Treat extracted colors as estimates and disclose uncertainty. These commands never modify the input image and reject output paths outside `artifacts/`.
8. Validate `figure_reconstruction.json` before presenting it as complete:

   ```powershell
   uv run python .agents/skills/academic-figure-ppt-spec/scripts/validate_spec.py artifacts/figure_reconstruction.json
   ```

9. Fix every Schema or semantic validation error. Do not publish invalid JSON as a successful artifact.
10. Prepare icon-isolation tasks for `GPT_IMAGE_VECTOR_PREP` elements:

   ```powershell
   uv run python .agents/skills/academic-figure-ppt-spec/scripts/build_imagegen_jobs.py input.png artifacts/figure_reconstruction.json --output-root artifacts/icon-jobs
   ```

   Validate every `job.json`, keep all task files under `artifacts/icon-jobs/<element-id>/`, and leave `status` as `prepared` until execution.

## Codex built-in imagegen workflow

Process no more than three icons per request. Leave additional jobs at `status: prepared` for a later batch.

### Eligibility and preflight

1. Read the validated `figure_reconstruction.json` and select only elements whose `reconstruction_strategy` is exactly `GPT_IMAGE_VECTOR_PREP`. Never use `$imagegen` for any other strategy.
2. Require the corresponding task directory to contain all four inputs before calling `$imagegen`:
   - `source_crop.png`
   - `source_mask.png`
   - `prompt.md`
   - `job.json`
3. Validate `job.json` and confirm that its `element_id`, paths, `status: prepared`, and `expected_output_path` match the selected element and task directory. If any prerequisite is missing or invalid, do not call `$imagegen`; preserve the incomplete package and report the problem.

### Generate

1. Load `source_crop.png` and `source_mask.png` so both are visible to the built-in image workflow. Treat `source_crop.png` as the edit/reference target and `source_mask.png` as the supporting region reference.
2. Read `prompt.md` verbatim and use it as the generation constraints. Do not loosen its preservation, removal, transparency, or single-icon requirements.
3. Invoke Codex's built-in `$imagegen`; do not invoke an Image API, the OpenAI Python SDK, or any one-off API script. Do not request or require `OPENAI_API_KEY`.
4. After the built-in tool returns an accepted result, move or copy that result from its generated-images location to the path in `job.json.expected_output_path`. Do not assume the built-in tool accepts a destination-path argument.

### Record and verify

1. Preserve `source_crop.png`, `source_mask.png`, `annotated_crop.png`, and `prompt.md` unchanged.
2. Open the generated file at its original resolution, inspect an actual-size preview, and record its pixel dimensions in the handoff. Do not resize the saved asset merely to create the preview.
3. Update `job.json` only after the generated file exists:
   - set `status` to `generated`;
   - set `generated_file` to the artifact-relative generated path;
   - set `generation_method` to `CODEX_BUILTIN_IMAGEGEN`.
4. Revalidate the updated `job.json`. Keep the generated asset identified as PNG or raster; never label or describe it as SVG. Any later vectorization is a separate stage.

### Unavailable or unsuccessful generation

If `$imagegen` is unavailable or cannot produce an acceptable result, do not use an API or SDK fallback. Set the job `status` to `skipped`, preserve the entire task package, and revalidate `job.json`. Change the element's reconstruction fallback to `EXTERNAL_SVG_SEARCH` when a licensed external vector is appropriate; otherwise use `RASTER_PRESERVATION`. Revalidate `figure_reconstruction.json` after changing the strategy.

## Required analysis

Capture the canvas aspect ratio, major regions, reading order, module positions and sizes, PowerPoint shape mappings, fill/stroke/text colors, font hierarchy and alignment, arrows and connections, groups and layers, icon strategies, PowerPoint drawing sequence, and all uncertain observations.

Use `[x, y, width, height]` bounding boxes in the normalized `0`–`100` canvas coordinate system. Keep each box inside the canvas.

## Boundaries

Do not explain the paper's contribution, assess correctness, infer experimental findings, or turn visual labels into a scientific interpretation. Do not overwrite, rename, move, or delete the input figure. Keep all generated content under `artifacts/`.

Use `$imagegen` only for validated `GPT_IMAGE_VECTOR_PREP` task packages and only in batches of at most three. Do not use the OpenAI API, the OpenAI Python SDK, API keys, OCR, SVG auto-tracing, Iconfont downloads, or PPTX generation.
