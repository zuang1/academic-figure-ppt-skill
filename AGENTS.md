# AGENTS.md

## Scope and goal

These instructions apply to the entire repository.

Develop the Codex Skill `academic-figure-ppt-spec`. The Skill accepts method diagrams, framework diagrams, flowcharts, network architecture diagrams, and conceptual diagrams from computer-science papers. It analyzes only their visual structure and emits a structured specification suitable for redrawing in PowerPoint.

Keep the Skill itself under `.agents/skills/academic-figure-ppt-spec/`. Keep `SKILL.md` concise and place reusable implementation in `scripts/`, detailed guidance or schemas in `references/`, and reusable non-output resources in `assets/`.

## Analysis boundary

Analyze only:

- layout and spatial regions;
- shapes and composite shapes;
- colors and visual styling;
- visible text as supplied by the user or an allowed upstream source;
- connectors, arrows, and line routing;
- layers, z-order, and overlap;
- groups and repeated components;
- icons and their visual treatment;
- recommended drawing order.

Do not explain the paper's contribution, judge whether the method is correct, infer scientific meaning beyond what is needed to label visual elements, or analyze experimental results.

## Drawing implementation priority

When specifying how an element should be recreated, use this order and move to a lower option only when the higher option cannot reproduce the visual faithfully:

1. PowerPoint native shapes.
2. Groups or combinations of PowerPoint native shapes.
3. Directly generated geometric SVG.
4. GPT Image 2 for icon isolation or background cleanup, followed by vectorization.
5. Retrieved external SVG.
6. Transparent PNG retained as a raster fallback.

Never describe GPT Image 2 as a direct SVG generator. Use it only to isolate icons, clean backgrounds, or produce a clean reference image before a separate vectorization step.

The phase restrictions below override this priority list. Options that require a prohibited capability must remain disabled during phase one.

## Outputs and input safety

- Write every generated file beneath the repository-level `artifacts/` directory.
- Never modify, replace, rename, move, or delete a user-provided input image.
- Resolve paths before writing and reject any destination outside `artifacts/`.
- Reject an output path that resolves to the same file as an input path.
- Treat generated JSON as valid output only after it passes the repository's JSON Schema validation. On validation failure, return a clear error and do not publish the invalid file as a successful artifact.
- Prefer deterministic filenames and record enough source-relative metadata to trace an artifact without embedding secrets or machine-specific absolute paths.

## Python requirements

Every Python script added to the project must:

- expose a useful `--help` command, normally through `argparse`;
- use type annotations for public functions and non-obvious data structures;
- handle expected filesystem, parsing, validation, and user-input errors with actionable messages and a nonzero exit code;
- use `pathlib.Path` instead of manual path concatenation;
- accept and correctly handle Windows paths, including spaces, drive letters, and backslashes;
- have corresponding pytest coverage for success, failure, and Windows-style path cases where relevant.

Keep command-line entry points thin and test core behavior through importable functions. Do not catch `BaseException`; catch the narrowest practical exception and preserve useful context.

## Secrets

- Read API keys only from environment variables at runtime.
- Never place keys or example key values in source code, tests, logs, `README` files, fixtures, generated artifacts, or configuration files.
- Never print a key or include it in exception text. Tests must use obviously fake, process-local environment values.

## Phase-one restrictions

During phase one, do not:

- call external APIs directly from repository code;
- use the OpenAI Python SDK or Image API;
- invoke the built-in `$imagegen` skill;
- automatically install or download system software;
- automatically download Iconfont icons;
- generate PPTX files;
- use OCR.

Phase-one restrictions remain active until the user explicitly requests
the image-generation integration phase.

## Codex built-in image generation

When the user explicitly enables the image-generation phase, use Codex's
built-in `$imagegen` skill as the primary image-generation mechanism.

- Do not require `OPENAI_API_KEY` for the built-in `$imagegen` workflow.
- Do not add the OpenAI Python SDK solely for image generation.
- Use `$imagegen` only after deterministic scripts have created a crop,
  mask, prompt, and reconstruction job manifest.
- Treat image generation as nondeterministic and do not include it in
  offline pytest tests.
- Save generated image assets beneath `artifacts/`.
- Record the source crop, prompt, generated file, and related element ID.
- Never describe the generated PNG as an SVG.
- Pass generated raster images through a separate SVG-generation or
  vectorization stage.
- Preserve the original crop if image generation fails.

## Validation and tests

- Define schemas with an explicit JSON Schema draft and keep representative valid and invalid fixtures under `tests/` as the implementation grows.
- Validate every JSON-producing code path, not only fixtures or examples.
- Add or update pytest tests with every Python behavior change.
- Before finishing a change, run the complete available test suite from the repository root, preferably with `uv run pytest` or `.venv\Scripts\python.exe -m pytest` on Windows.
- Run `uv run ruff check .` when Python files are present.
- If a required check cannot run, report the exact command, failure, and remaining risk; do not claim that validation passed.

## Change discipline

- Preserve user changes and keep edits scoped to the requested work.
- Do not commit generated artifacts, caches, virtual environments, secrets, or user input images.
- Do not add a `README.md` or other auxiliary documentation unless the user explicitly requests it; put operational guidance in `SKILL.md` or a directly referenced file under `references/`.
- At handoff, report all modified files and the exact validation or test commands run, including pass, failure, or no-tests-collected status.
