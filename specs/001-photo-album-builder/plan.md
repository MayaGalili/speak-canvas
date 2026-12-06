# Implementation Plan: SpeakCanvas Photo Album Builder (MVP)

**Branch**: `001-photo-album-builder` | **Date**: 2026-12-06 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/001-photo-album-builder/spec.md`

## Summary

A local Gradio web app that scans a photo folder, runs a deterministic zero-LLM quality pipeline
(EXIF/mtime ordering, Laplacian blur, perceptual-hash duplicates, Haar face detection), lets the
user curate and configure an album, and then builds the album in Canva through the Canva Remote
MCP server only. A pure-math layout engine produces exact pixel boxes per page; `canva_client.py`
replays them as `edit-design` operations using the verified two-step commit flow (`keep_open`,
then `commit`). Hebrew text is prefixed with U+200F and aligned with `text_align="end"`.

The work is split into four modules under `src/speak_canvas/`: `photo_analyzer.py`,
`layout_engine.py`, `canva_client.py` (refactored from the PoC in `scripts/`), and `app.py`.

## Technical Context

**Language/Version**: Python 3.12 (`requires-python >=3.12` already set)

**Primary Dependencies**: `gradio`, `Pillow`, `pillow-heif` (HEIC), `opencv-python-headless`
(Laplacian, Haar cascades), `imagehash`, `mcp` (>=2.3.0, already present), `httpx2` (Canva MCP
transport; bundled as a transitive dependency of `mcp`, imported directly and never added with
`uv add`), `httpx` (raw upload POST). Dev: `pytest`, `pytest-asyncio`, `mypy` (strict), `ruff`.

**Storage**: Local files only. OAuth tokens and client registration in `.canva_mcp_tokens.json`
(git-ignored, never read or logged by tooling). Thumbnails in an OS temp directory. No database;
scan and curation state is held in Gradio session state.

**Testing**: `pytest` unit tests for analyzer (generated fixture images), layout engine (pure
functions, golden outputs), and RTL text helpers; `canva_client` tested against a fake MCP
session; one opt-in live smoke test (`-m live`) excluded from default runs.

**Target Platform**: Desktop (macOS, Linux, Windows) running a local Gradio server bound to
`127.0.0.1`, used in a browser.

**Project Type**: Desktop-style local web app (single Python project).

**Performance Goals**: Scan and recommend 500 photos in under 3 minutes on a typical laptop
(SC-002); UI stays responsive during scan and generation with visible progress.

**Constraints**: Core analysis offline and deterministic with zero LLM calls; the only network
destination is Canva (MCP endpoint plus the pre-signed upload URL it returns); only approved
photos uploaded; tokens never committed or logged.

**Scale/Scope**: One user, one folder (no recursion), up to a few thousand photos, albums of tens
to low hundreds of pages, 1 to 3 photos per page.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Gate | Status |
|-----------|------|--------|
| I. Local-First & Privacy-First | Analysis stays local; only approved photos upload; tokens git-ignored and never logged | PASS: upload happens only in the generation step from the approved list; `.canva_mcp_tokens.json` is already in `.gitignore` |
| II. Zero-Token Deterministic Core | No LLM calls in analysis or layout; identical input gives identical output | PASS: OpenCV, imagehash, and integer pixel math; stable sorting and tie-breaks; no randomness |
| III. Unified Canva MCP | Only Canva Remote MCP via `OAuthClientProvider` + `httpx2.AsyncClient` + `streamable_http_client(http_client=...)`; no REST client | PASS, with one note: the binary upload is a plain POST to the pre-signed `uploadUrl` that the MCP tool `create-upload-url` returns. It is part of the MCP flow, not a Canva Connect REST client |
| IV. Hebrew RTL & Bilingual | RTL default, U+200F prefix, `text_align="end"`, Hebrew fonts, mixed Hebrew/number captions | PASS: handled in layout engine and a pure `rtl_text` helper with Hebrew test cases |
| V. Codebase Standards | Python 3.12+, `uv`, `src/speak_canvas/`, strict typing, `pytest`, English only | PASS: `mypy --strict`, `uv run pytest` are merge gates |

**Post-design re-check**: PASS. No violations; Complexity Tracking is empty.

## Project Structure

### Documentation (this feature)

```text
specs/001-photo-album-builder/
├── plan.md              # This file
├── research.md          # Phase 0 output
├── data-model.md        # Phase 1 output
├── quickstart.md        # Phase 1 output
├── contracts/
│   ├── canva-mcp-flow.md      # Verified MCP call sequence and payload shapes
│   ├── module-interfaces.md   # Public Python interfaces between modules
│   └── ui-contract.md         # Gradio screens, inputs, outputs, states
└── tasks.md             # Phase 2 output (/speckit-tasks, not created here)
```

### Source Code (repository root)

```text
src/speak_canvas/
├── __init__.py          # CLI entry point `main()` launching the Gradio app
├── models.py            # Dataclasses: PhotoRecord, AlbumSettings, PageLayout, ...
├── photo_analyzer.py    # EXIF/mtime, blur, perceptual-hash groups, faces, recommendation
├── layout_engine.py     # Pure math: pages, pixel boxes, margins, RTL/LTR ordering
├── rtl_text.py          # U+200F prefixing and Hebrew detection (pure functions)
├── canva_client.py      # OAuth provider, token storage, MCP session, album builder
├── curation.py          # Pure include/exclude/caption/page-count/validation functions
├── ui_theme.py          # Gradio theme, step bar, badges, small CSS (no logic)
└── app.py               # Gradio UI and orchestration

scripts/                 # Existing PoC scripts, kept as reference, not imported by src/

tests/
├── unit/
│   ├── test_photo_analyzer.py
│   ├── test_layout_engine.py
│   ├── test_rtl_text.py
│   └── test_canva_client.py     # fake MCP session
├── integration/
│   └── test_scan_to_layout.py   # folder fixture -> scan -> layout, fully offline
└── live/
    └── test_canva_smoke.py      # opt-in, requires real OAuth
```

**Structure Decision**: Single project with the four modules requested, plus three small support
modules (`models.py`, `rtl_text.py`, `ui_theme.py`): the first two share pure logic without
circular imports, and `ui_theme.py` keeps all styling out of `app.py`.
`scripts/` is not imported by the package; its logic is refactored into `canva_client.py`.

## Key Design Decisions

1. **Canva session lifetime**: `canva_client.py` exposes an async context manager that opens
   `httpx2.AsyncClient(auth=provider)` and `streamable_http_client(...)`, which yields a 2-tuple
   `(read_stream, write_stream)`, then `ClientSession`. One session per generation run.
2. **Layout before network**: the layout engine runs first and is fully testable; `canva_client`
   only translates `PageLayout` into MCP operations. Layout never reads Canva state except page
   pixel dimensions from `read-design`.
3. **Overlap upload and design creation**: `create-design` takes no `references`, so
   `generate_album` runs the photo uploads and `create-design` plus polling concurrently with
   `asyncio.TaskGroup`, hiding the roughly 20 s generation wait behind the uploads. A failure in
   either cancels the other. Concurrent calls on one `ClientSession` are unverified (live test).
   Thumbnails live in a per-run OS temp directory, never in the repository; `.cache/` is also
   git-ignored as a safety net.
3b. **Page ids from the draft state**: `add_page` batches run first in `keep_open` mode; the new
   `page_id`s are read from the returned draft state (fallback: `read-design` with the open
   transaction) and are the only ids used by later `insert_fill` and `add_text` operations.
3c. **Resilient formatting**: `format_text` has no font-family field, so the font is requested only
   in the `create-design` brief. A rejected `format_text` batch is retried with only `font_size`
   and `text_align`; the run still commits and records a warning.
3e. **Album size**: `AlbumSettings.album_size` (Square 21x21 cm default, Landscape A4, Portrait A4)
   is requested through the `create-design` brief and the optional `format` field; there are no
   width/height fields. `layout_engine` always uses the real pixel size from `read-design`, and
   `add_page` reuses it.
3d. **Two-step commit**: all operations go in `edit-design(finalize="keep_open")` calls, batched
   per page with 1-based `page_index`, followed by exactly one
   `edit-design(operations=[], finalize="commit")`. On any failure before the commit, the
   transaction is abandoned and the failed step is reported.
4. **Polling**: honor `polling_policy.wait_seconds` and pass both `job_id` and
   `continuation_token` each poll, replacing the token with the newest one returned.
5. **Determinism**: stable sort key `(capture_time, file_name)`; duplicate groups ordered by that
   key; layout uses integer pixel rounding with a documented remainder rule.
6. **Face detection**: OpenCV Haar cascade shipped with `opencv-python-headless`; no model
   download, fully offline.

## Known Risks and Open Items

- The PoC `scripts/test_end2end_poc.py` differs from the verified constraints in this plan: it
  uses `page_index: 0`, flat `transaction_id`/`pages` keys, and commits in one step. The plan
  follows the verified constraints; the implementation must not copy the PoC edit logic.
- `httpx2` is a transitive dependency of `mcp`; import it directly and do not `uv add` it.
- Schemas in `docs/canva_mcp_tools.json` (the file is in `docs/`, not `doc/`) resolved the
  "(to confirm)" fields. `add_page` takes optional `title`, `width`, `height`, `background_color`
  and no page id. `delete_element` and `format_text` take a `locator_id`, not a page id, and
  `add_text` and `insert_fill` take a `page_id`. `format_text.formatting` accepts `font_size`,
  `text_align`, `color`, `font_weight`, and others, but has NO font-family field.
- Consequences: (a) formatting must run in a later `keep_open` call, after the locator ids of new
  text elements are read from the `edit-design` response (response shape still to confirm live);
  (b) the Assistant/Heebo/Rubik/Alef choice cannot be applied per element, so it can only be
  passed as text in the `create-design` brief or via a brand kit. Whether Canva honors it is
  unverified, and the UI must say so. This partly affects spec FR-021.
- Haar cascades are weaker on small or profile faces; accepted for the MVP as a recommendation
  signal only, since users can override every decision.

## Complexity Tracking

No constitution violations; nothing to justify.
