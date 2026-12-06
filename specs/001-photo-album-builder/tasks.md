---

description: "Task list for the SpeakCanvas Photo Album Builder MVP"
---

# Tasks: SpeakCanvas Photo Album Builder (MVP)

**Input**: Design documents from `/specs/001-photo-album-builder/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/ (`canva-mcp-flow.md`, `module-interfaces.md`, `ui-contract.md`), quickstart.md

**Tests**: Included. The constitution (Principle V) requires `pytest` unit tests, and the layout engine and analyzer must be provably deterministic.

**Organization**: Grouped by user story. Priorities in the spec are US1 (P1), US4 (P1), US2 (P2), US3 (P3). Phases below are ordered by dependency, not strictly by priority: US4 cannot run without the Canva connection (US3), so US3 comes before US4.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependency on unfinished tasks)
- **[Story]**: US1 (scan and filter), US2 (curate and configure), US3 (connect Canva), US4 (generate album)
- "data-model.md `Entity.field`" means the constraint is defined there and MUST NOT be restated or contradicted in code comments or tests.

## Path Conventions

Single project: `src/speak_canvas/`, `tests/` at the repository root (see plan.md Project Structure).

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Dependencies, tooling, and test scaffolding

- [X] T001 Add runtime dependencies with `uv add gradio pillow pillow-heif opencv-python-headless imagehash` and dev dependencies with `uv add --dev pytest pytest-asyncio mypy ruff` in pyproject.toml. Do NOT add `httpx2`; it is a transitive dependency of `mcp` and is imported directly.
- [X] T002 [P] Configure tooling in pyproject.toml: `[tool.mypy] strict = true`, `[tool.ruff]`, `[tool.pytest.ini_options]` with `asyncio_mode = "auto"` and a `live` marker excluded from default runs (`addopts = "-m 'not live'"`).
- [X] T003 [P] Create test scaffolding: `tests/unit/`, `tests/integration/`, `tests/live/` and `tests/conftest.py` with fixtures that generate images in a tmp folder (sharp noise image, Gaussian-blurred copy, near-duplicate copy with a small JPEG change, image with and without EXIF capture time, portrait/landscape/square sizes).
- [ ] T004 [P] (README done; LICENSE blocked: the repo already has an Apache-2.0 LICENSE, waiting for your decision) Add an MIT `LICENSE` file at the repository root and a short "Getting started" section in README.md using `uv run speak-canvas` (spec FR-034).
- [X] T005 [P] Verify `.gitignore` lists `.canva_mcp_tokens.json` and `.env` (already present) and add `.cache/` as a safety net, in case thumbnails or other local caches are ever redirected into the repository.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Shared models, RTL helper, logging, theme, and the UI shell that every story plugs into

**CRITICAL**: No user story work can begin until this phase is complete

- [X] T006 Create `src/speak_canvas/models.py` with the enums (`PhotoStatus`, `RejectReason`, `TimestampSource`, `FlowDirection`, `AlbumSize`, `StylePreset`, `FontChoice`; each `AlbumSize` carries its label, physical size, and `create-design` `format` value) and frozen dataclasses (`PhotoRecord`, `SkippedFile`, `DuplicateGroup`, `ScanRequest`, `ScanResult`, `AlbumSettings`, `ApprovedPhoto`, `Box`, `CaptionPlacement`, `PhotoPlacement`, `PageLayout`, `AlbumLayout`, `CanvaConnection`, `GeneratedAlbum`, `GenerationProgress`, `GenerationError`, `ReconnectRequired`) exactly as in data-model.md, including `GeneratedAlbum.warnings`. Enforce validation in `__post_init__` per data-model.md `PhotoRecord.width`, `PhotoRecord.height`, `PhotoRecord.caption`, `PhotoRecord.status`, `PhotoRecord.reason`, `ScanRequest.folder`, `ScanRequest.target_count`, `AlbumSettings.name`, `AlbumSettings.direction`, `AlbumSettings.style`, `AlbumSettings.font`, `AlbumSettings.base_font_size`, `AlbumSettings.photos_per_page`, and `AlbumSettings.album_size` (default `square_21`). Define the defaults for `AlbumSettings` and the blur threshold (100.0), hash distance (6), and upload size cap (25 MB) as named constants.
- [X] T007 [P] Create `src/speak_canvas/rtl_text.py` with `contains_hebrew`, `prepare_text` (prepend U+200F once when Hebrew is present, leave English untouched), and `align_for(direction, text)` returning `"start"` or `"end"`, per contracts/module-interfaces.md.
- [X] T008 [P] Create `tests/unit/test_rtl_text.py`: Hebrew-only, English-only, mixed Hebrew with digits and dates (for example `אוסטרליה 2026 - יום 3`), already-prefixed text, empty string, and alignment results for RTL and LTR albums.
- [X] T009 [P] Create `tests/unit/test_models.py`: validation failures and defaults for the fields cited in T006 (empty album name, `photos_per_page` outside the data-model.md range, `target_count` below the data-model.md minimum, `base_font_size` outside the range).
- [X] T010 [P] Create `src/speak_canvas/ui_theme.py`: custom Gradio theme (soft, light and dark aware, one warm accent, rounded corners, Heebo with system fallback), a small CSS string, a `render_step_bar(current, done)` HTML helper, and badge helpers (Keeper, Duplicate, Blurry, People) that carry text and not only color, per contracts/ui-contract.md "Visual design". No application logic.
- [X] T011 Add logging setup in `src/speak_canvas/__init__.py`: a `configure_logging()` using the standard `logging` module with English messages and a filter that redacts token-like values, authorization URLs, and upload URLs; `main()` calls `speak_canvas.app.main`. Keep the existing `speak-canvas` script entry in pyproject.toml working.
- [X] T012 Create the `src/speak_canvas/app.py` shell: `build_app() -> gr.Blocks` applying the theme from T010, header with a Canva status chip placeholder, five tabs (Connect, Scan, Curate, Style, Create) with the step bar, a `gr.State` for `ScanResult` and `AlbumSettings`, empty-state messages, and `main()` launching on `127.0.0.1` with `allowed_paths` for the thumbnail temp directory. Per contracts/ui-contract.md; no analysis, layout, or MCP logic in this file.

**Checkpoint**: `uv run pytest tests/unit` passes, `uv run speak-canvas` shows an empty themed shell.

---

## Phase 3: User Story 1 - Scan a Folder and Get Smart Photo Recommendations (Priority: P1) MVP

**Goal**: Scan a local folder, order photos chronologically, flag blurry and duplicate photos, detect faces, and recommend keepers, including the optional target count. Fully offline.

**Independent Test**: Run the scan on a fixture folder with sharp, blurry, burst, no-EXIF, and group-shot images, with and without a target count, and with no network. Check order, flags, exactly N keepers when enough exist, and identical results on a second run (spec scenarios 1 to 9, SC-005, SC-012).

### Tests for User Story 1

> Write these first and confirm they FAIL before implementation.

- [X] T013 [P] [US1] Create `tests/unit/test_photo_analyzer.py`: EXIF capture time and file-mtime fallback with `PhotoRecord`/`TimestampSource` per data-model.md; stable tie-break by file name; `blur_score` ranks a sharp image above a blurred copy and is resolution-normalized; `group_duplicates` groups the burst and picks the best by blur score, then face count, then earliest; `count_faces` with an injected detector; unreadable and unsupported files land in `skipped` without raising.
- [X] T014 [P] [US1] Add selection-rule tests to `tests/unit/test_photo_analyzer.py` for `recommend_keepers`: with N set and more good photos than N returns exactly N spread across the timeline slices (one per slice); with fewer good photos returns only those and never adds rejected photos; with `target_count=None` returns quality-only keepers; the result is identical across repeated calls (data-model.md `ScanRequest.target_count`, `ScanResult.requested_count`, `ScanResult.available_count`).
- [X] T015 [P] [US1] Create `tests/integration/test_scan_folder.py`: scan a generated fixture folder end to end with sockets blocked (monkeypatch `socket.socket`), assert order, statuses and reasons, shortfall counts, skipped reporting, and two identical scans compare equal.

### Implementation for User Story 1

- [X] T016 [US1] Implement `read_capture_time(path)` in `src/speak_canvas/photo_analyzer.py`: EXIF `DateTimeOriginal`, then `DateTimeDigitized`, then `DateTime`, else file mtime; HEIC through `pillow_heif.register_heif_opener()`; apply EXIF orientation when reading width and height.
- [X] T017 [US1] Implement `blur_score(image)` in `src/speak_canvas/photo_analyzer.py`: grayscale, downscale to a fixed 800 px long edge, variance of the OpenCV Laplacian; compare against the named threshold constant from T006.
- [X] T018 [US1] Implement `count_faces(image)` in `src/speak_canvas/photo_analyzer.py` using the Haar frontal-face cascade bundled with `opencv-python-headless`, fixed detection parameters, run on the downscaled grayscale image; allow an injected detector for tests.
- [X] T019 [US1] Implement `group_duplicates(photos, max_distance)` in `src/speak_canvas/photo_analyzer.py`: 64-bit `imagehash.phash`, union-find over the time-sorted list compared inside a sliding window, best-of-group by blur score, then face count, then earliest.
- [X] T020 [US1] Implement `recommend_keepers(photos, groups, target_count)` in `src/speak_canvas/photo_analyzer.py` following the selection rule in data-model.md (ScanRequest): split good photos into `target_count` equal chronological slices and take the best of each; never add rejected photos; set `PhotoRecord.status` and `PhotoRecord.reason` (blurry, duplicate).
- [X] T021 [US1] Implement `scan_folder(folder, *, target_count, blur_threshold, hash_distance, on_progress)` in `src/speak_canvas/photo_analyzer.py`: single-folder scan (no recursion), skip non-image, hidden, and corrupt files into `SkippedFile` entries with reasons, decode each image once and reuse it for blur, hash, and faces, write thumbnails to a per-run directory created with `tempfile.mkdtemp(prefix="speak_canvas_")` in the OS temp location (never inside the repository), removed on app exit, sort by `(captured_at, path.name)`, fill `ScanResult.requested_count` and `ScanResult.available_count`. Make sure nothing in the module imports a network library.
- [X] T022 [US1] Build the Scan tab in `src/speak_canvas/app.py`: folder path textbox validated against `ScanRequest.folder`, optional "How many photos do you want?" number field validated against `ScanRequest.target_count` with inline errors, Scan button with `gr.Progress`, summary cards (found, keepers, rejected, duplicates, skipped with reasons), and the shortfall notice "Only M of N photos were good enough". Offloads `scan_folder` to a worker thread so the UI stays responsive (FR-014).

**Checkpoint**: User Story 1 works on its own: `uv run speak-canvas`, scan the fixture folder offline, see correct results.

---

## Phase 4: User Story 3 - Connect a Canva Account (Priority: P3, built before US4)

**Goal**: One-click OAuth connection through Canva Remote MCP with a persistent local token cache.

**Independent Test**: Click Connect on a fresh install, approve in Canva, see Connected; restart and still see Connected; deny consent and see a clear retry message; simulate revoked access and see Reconnect (spec scenarios 1 to 4, SC-010).

### Tests for User Story 3

- [X] T023 [P] [US3] Create `tests/unit/test_canva_auth.py`: token storage round trip using a tmp path with file mode `0600`; corrupt token file is treated as not connected; `CanvaAuth.status()` returns `CanvaConnection` states without network access; callback handler returns an error on timeout, missing `code`, or mismatched `state`; log capture contains no token, no authorization-URL query string, and no upload URL.

### Implementation for User Story 3

- [X] T024 [US3] Refactor `FileTokenStorage` from `scripts/create_oauth_provider.py` into `src/speak_canvas/canva_client.py`: same JSON layout, `0600` file permissions, path `.canva_mcp_tokens.json`, never log its contents. Do not import from `scripts/`.
- [X] T025 [US3] Refactor `handle_redirect`, `handle_callback`, and `create_oauth_provider` into `src/speak_canvas/canva_client.py`: replace `print` with `logging` without the URL query, bind the loopback server to `127.0.0.1:8765`, add a wait timeout, validate `state`, serve a friendly "you can close this tab" page, and keep `OAuthClientMetadata` (`token_endpoint_auth_method="none"`) as in the PoC.
- [X] T026 [US3] Implement `CanvaAuth` in `src/speak_canvas/canva_client.py` with `status()`, `async connect()`, and `provider()` per contracts/module-interfaces.md, plus an async context manager `open_session(auth)` that opens `httpx2.AsyncClient(auth=provider, timeout=60)` and `streamable_http_client("https://mcp.canva.com/mcp", http_client=...)`, unpacks the 2-tuple `(read_stream, write_stream)`, and yields an initialized `ClientSession`. Import `httpx2` directly. Raise `ReconnectRequired` on authorization failure.
- [X] T027 [US3] Build the Connect tab and header status chip in `src/speak_canvas/app.py`: Connect button, Connected / Not connected / Expired states from `CanvaAuth.status()`, helper text that photos are not uploaded yet, friendly error on cancel or deny, retry allowed.

**Checkpoint**: Connect works and survives a restart; US1 still works.

---

## Phase 5: User Story 4 - Generate the Album in Canva (Priority: P1)

**Goal**: Turn approved photos and settings into a Canva album using the deterministic layout engine, the verified MCP flow, and the two-step commit, and return a clickable `edit_url`.

**Independent Test**: With a connected account and a few approved photos including a Hebrew caption, generate RTL and LTR albums, open the link, and check page count, photo order, captions, and direction; generate twice and confirm identical layouts (spec scenarios 1 to 8, SC-005 to SC-009).

### Tests for User Story 4

- [X] T028 [P] [US4] Create `tests/unit/test_layout_engine.py` with exact golden boxes for 1, 2, and 3 photos per page in LTR and RTL; properties on randomized fixed-seed inputs (no overlap, inside margins, aspect ratio preserved within 1 px, chronological order across pages, last page holds the remainder); a title page; captions with Hebrew text prepared through `rtl_text`; identical output on repeated calls. Uses `AlbumSettings.photos_per_page`, `AlbumSettings.direction`, and `AlbumSettings.base_font_size` per data-model.md. Also assert the layout depends only on the page pixel size passed in and never on `AlbumSettings.album_size`: the same photos on 794x794, 1123x794, and 794x1123 pages produce boxes that fit each page.
- [X] T029 [P] [US4] Create `tests/unit/test_canva_client_generate.py` with a fake `ClientSession` using the response shapes in contracts/canva-mcp-flow.md. Cover concurrency: the upload loop and `create-design` plus polling both start before either finishes (fake calls with controllable delays), and a failure in one cancels the other and raises `GenerationError` naming the failed step. Cover page ids: `add_page` batches are sent first, the new `page_id`s are read from the returned draft state, and every later `insert_fill`/`add_text` targets exactly those ids and never a guessed one; if the response carries no ids the client falls back to `read-design` with the open transaction. Cover resilience: if a `format_text` batch is rejected, the client retries with only the essential formatting (`font_size`, `text_align`), still commits, and adds a warning to `GeneratedAlbum.warnings`; the font family is never sent in `format_text`. Cover album size: the `create-design` brief contains the requested size in words for each `AlbumSettings.album_size`; `format` is omitted for `square_21` and set for the two A4 sizes; `add_page` passes the actual `width` and `height` read from `read-design`; an actual aspect ratio more than 2 percent away from the request adds a warning and the layout still uses the actual size. Also cover: upload sends only approved photos; `uploadUrl` and `asset_id`/`id`/`mediaId` extraction; `create-design` sent without `references`; polling passes both `job_id` and `continuation_token`, waits `polling_policy.wait_seconds`, and treats `polled_too_early` as wait; `page_index` is 1-based; all edits use `finalize="keep_open"` and exactly one final `edit-design` with `operations=[]` and `finalize="commit"`; Hebrew text gets `‏` and `text_align="end"` in RTL; failure at each step raises `GenerationError` naming the step.
- [X] T030 [P] [US4] Create `tests/integration/test_scan_to_layout.py`: fixture folder -> `scan_folder` -> approved list -> `build_layout` offline, asserting the layout invariants from data-model.md and that no rejected photo appears.

### Implementation for User Story 4

- [X] T031 [US4] Add the style preset table (Minimalist, Warm Travel, Classic Family, Vibrant: background color, text color, margin and gutter scale, brief phrase) and `build_layout(photos, settings, page_width, page_height)` core in `src/speak_canvas/layout_engine.py`: integer pixel math, contain-fit without cropping or stretching, 1, 2 (side by side on landscape, stacked on portrait or square), and 3 (one large plus two stacked) photos per page, remainder pixels assigned to the last cell. No I/O.
- [X] T032 [US4] Add RTL mirroring, caption bands, and the title page to `src/speak_canvas/layout_engine.py`: cells mirrored horizontally for RTL so the first photo is on the right, caption alignment from `rtl_text.align_for`, text prepared through `rtl_text.prepare_text`, title page carrying the album name, page numbers 1-based.
- [X] T033 [US4] Implement uploads in `src/speak_canvas/canva_client.py`: `create-upload-url`, read camelCase `uploadUrl`, POST raw bytes with `Content-Type: application/octet-stream` using `httpx`, read the asset id from `asset_id`, `id`, or `mediaId`; concurrency of 2, three retries with backoff, downscaled JPEG copy above the 25 MB constant, progress callbacks, never log the upload URL.
- [X] T034 [US4] Implement design creation in `src/speak_canvas/canva_client.py`: `create-design` with a `brief` built from the style preset, font name (as text only), and the requested album size in words, with no `references`, and the optional `format` field for the A4 sizes only (the tool has no width or height fields; see contracts/canva-mcp-flow.md); poll `get-create-design-async-job` with `job_id` and the latest `continuation_token`, honoring `polling_policy.wait_seconds`, with caps on polls and total time, stopping on `failed`, and reading `design.id`.
- [X] T035 [US4] Implement `read-design(open_transaction=True)` handling in `src/speak_canvas/canva_client.py`: read `transaction.transaction_id`, `design_metadata.urls.edit_url`, and `design_content.pages` (`id`, `dimensions.width`, `dimensions.height`), and return the real page size to feed `build_layout`; compare its aspect ratio with the requested `AlbumSize` and record a warning if it differs by more than 2 percent.
- [X] T036 [US4] Add pure builders in `src/speak_canvas/canva_client.py` that turn an `AlbumLayout` into three operation phases using the field names from contracts/canva-mcp-flow.md: `build_structure_ops(layout)` (`update_title`, `add_page` with `title`, the actual `width` and `height` from `read-design`, and `background_color`), `build_content_ops(layout, asset_ids, page_ids)` (`insert_fill` and `add_text` by `page_id`, with Hebrew text prefixed by U+200F), and `build_format_ops(layout, locator_ids)` (`format_text` by `locator_id` with `formatting.font_size`, `text_align`, `color`; `text_align="end"` for RTL). Also build `delete_element` ops by `locator_id` for placeholders. The builders take ids as arguments so they stay pure and testable. Never put a font family in `format_text`; the schema has no such field.
- [X] T037 [US4] Implement the edit run in `src/speak_canvas/canva_client.py` in three `keep_open` phases with a 1-based `page_index`: (1) send the structure ops and read the new `page_id`s from the returned draft state, falling back to `read-design` with the open transaction if the response lacks them; (2) send the content ops targeting exactly those ids; (3) read the locator ids of the new text elements from the response and send the `format_text` batches. If a `format_text` batch is rejected, retry once with only `font_size` and `text_align`, then continue and record a warning instead of failing. Finish with a single `edit-design(operations=[], finalize="commit")`. On any other error before commit, abandon the transaction and raise `GenerationError`.
- [X] T038 [US4] Implement `generate_album(auth, approved, settings, on_progress)` in `src/speak_canvas/canva_client.py`. Open one MCP session, then run the upload loop (T033) and the design creation plus polling (T034) concurrently with `asyncio.TaskGroup`, since `create-design` takes no `references`; if either fails, cancel the other and raise `GenerationError` for the failing step. When both finish, run T035, call `build_layout` with the real page size, run T037, and return `GeneratedAlbum` with `edit_url` from `read-design` and any warnings (for example the font note). Report `GenerationProgress` per step; the callback must be safe to call from concurrent tasks. Concurrent calls on one `ClientSession` are unverified and are checked in T045.
- [X] T039 [US4] Build the Create tab in `src/speak_canvas/app.py`: button disabled until connected, name set (`AlbumSettings.name`), and at least one keeper; checklist of what is missing; the "N photos will be uploaded" notice shown before the button; progress by step; large "Open your album in Canva" link from `edit_url`; failure view with step name, friendly message, and Retry that keeps curation and settings. For this phase, use the keepers recommended by the scan and default `AlbumSettings`, with a minimal album name field, until the Style tab arrives in US2.

**Checkpoint**: US1, US3, and US4 together form the end-to-end MVP: scan, connect, generate, open the link.

---

## Phase 6: User Story 2 - Curate Photos and Configure the Album (Priority: P2)

**Goal**: Let the user swap photos, add captions, and set every album option, with a live preview.

**Independent Test**: With scan results, include a rejected photo, exclude a keeper, enter a Hebrew caption and a Hebrew album name, change every setting, and confirm the selection and settings reflect each change and generation is blocked when the name or keepers are missing (spec scenarios 1 to 7, FR-015 to FR-023, FR-038 to FR-042).

### Tests for User Story 2

- [X] T040 [P] [US2] Create `tests/unit/test_curation.py`: include and exclude keep the keepers in chronological order and set `PhotoRecord.status`/`PhotoRecord.reason` (`user_excluded`), skipped photos cannot become keepers, captions are stored verbatim (`PhotoRecord.caption`), expected page count is `ceil(selected / AlbumSettings.photos_per_page)`, and `validate_for_generation` reports each missing requirement.

### Implementation for User Story 2

- [X] T041 [US2] Create `src/speak_canvas/curation.py` with pure functions `include_photo`, `exclude_photo`, `set_caption`, `expected_pages`, and `validate_for_generation(scan, settings, connection)` returning human-readable missing items (FR-015 to FR-018, FR-023, FR-038). No Gradio imports.
- [X] T042 [US2] Build the Curate tab in `src/speak_canvas/app.py`: keepers gallery (chronological, badges, date), candidates gallery with reason labels, Include and Exclude selected buttons, caption textbox for the selected photo with automatic right-to-left direction for Hebrew, and the live counter "N photos selected (about P pages)".
- [X] T043 [US2] Build the Style tab in `src/speak_canvas/app.py`: album name (required), RTL/LTR radio defaulting to RTL, style dropdown with color swatches, font dropdown, base font size slider photos-per-page radio, and album size radio (Square 21x21 cm default, Landscape A4, Portrait A4, with small shape icons) using the ranges and defaults from data-model.md `AlbumSettings.direction`, `AlbumSettings.style`, `AlbumSettings.font`, `AlbumSettings.base_font_size`, and `AlbumSettings.photos_per_page`; a live preview card showing the album name and a sample caption with the chosen direction, color, and size; the font note "Canva may not apply this font exactly; you can change it in Canva afterwards."
- [X] T044 [US2] Wire the Create tab in `src/speak_canvas/app.py` to the curated selection and `AlbumSettings` from the Style tab, and to `validate_for_generation` so the missing-requirements checklist and disabled button reflect real state (replacing the T039 stand-ins).

**Checkpoint**: All four stories work together through the UI.

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: Verification against the constitution and the spec's success criteria

- [ ] T045 [P] Create the opt-in `tests/live/test_canva_smoke.py` (`@pytest.mark.live`): run the real flow with two sample photos and record the unconfirmed items from contracts/canva-mcp-flow.md (the `edit-design` response shape carrying locator ids and new page ids, whether the requested font is honored, the exact `format` name for Portrait A4 and the real page pixel size for each of the three sizes, and whether concurrent calls on one `ClientSession` work, with the sequential fallback if they do not); write the findings back into contracts/canva-mcp-flow.md.
- [X] T046 [P] Add a privacy test in `tests/unit/test_privacy.py`: only photos in the approved list reach the upload function, no photo is read by `canva_client` before generation starts, and logs never contain secrets (Constitution Principle I, SC-006).
- [X] T047 [P] Add a guard test in `tests/unit/test_zero_token_core.py` asserting that `photo_analyzer`, `layout_engine`, and `rtl_text` import no network, HTTP, or LLM client modules (Constitution Principle II).
- [X] T048 [P] Add a performance check in `tests/integration/test_scan_performance.py` that scans 500 generated small images and asserts completion well under 3 minutes (SC-002); mark it `slow`.
- [X] T049 Run `uv run mypy --strict src`, `uv run ruff check .`, and `uv run pytest`; fix all findings.
- [X] T050 [P] Update `docs/architecture.md` if module names or flow changed (add `curation.py`) and finalize README.md usage notes.
- [ ] T051 Run the quickstart.md scenarios 1 to 5 manually and note any deviations in the quickstart.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: none; start immediately.
- **Foundational (Phase 2)**: depends on Setup; blocks all stories.
- **US1 (Phase 3)**: depends on Foundational.
- **US3 (Phase 4)**: depends on Foundational; independent of US1 (can run in parallel with it).
- **US4 (Phase 5)**: depends on Foundational and on US3 (connection); uses US1 output for approved photos.
- **US2 (Phase 6)**: depends on US1 (scan results) and replaces the temporary stand-ins from T039 in US4.
- **Polish (Phase 7)**: depends on the stories being complete (T045 needs US3 and US4).

### Within Each Story

- Tests are written first and must fail before implementation.
- Models (T006) before services; pure logic before UI; UI tasks in `app.py` run sequentially because they share a file.

### Parallel Opportunities

- Setup: T002 to T005.
- Foundational: T007 to T010 in parallel after T006; T011 and T012 after them.
- US1 tests T013 to T015 in parallel; implementation T016 to T021 is sequential (one file).
- US1 and US3 can be built by different people at the same time after Foundational.
- US4 tests T028 to T030 in parallel; layout work (T031, T032) and the client work (T033 to T038) can proceed in parallel because they touch different files.
- Polish: T045 to T048 and T050 in parallel.

## Parallel Example: User Story 4

```bash
# Tests first, together:
Task: "Layout engine golden and property tests in tests/unit/test_layout_engine.py"
Task: "Fake-session generate tests in tests/unit/test_canva_client_generate.py"
Task: "Scan-to-layout integration test in tests/integration/test_scan_to_layout.py"

# Then two tracks in parallel:
Track A (layout_engine.py): T031 -> T032
Track B (canva_client.py):  T033 -> T034 -> T035 -> T036 -> T037 -> T038
```

## Implementation Strategy

### MVP First (US1 + US3 + US4)

1. Phase 1 Setup, Phase 2 Foundational.
2. US1: scan and recommend. Validate offline.
3. US3: connect. Validate the persistent login.
4. US4: generate with the scan's keepers and default settings. Validate the opened album.
5. Stop and demo: the full pipeline works without the curation and style screens.

### Incremental Delivery

1. Add US2 (curation and settings) to complete the full experience.
2. Polish phase: live smoke test, privacy and zero-token guard tests, performance check, strict typing.

## Notes

- `curation.py` and the `ui_theme.py` helper are additions to the plan's module list; the plan's source tree should be updated to include `curation.py`.
- The first live run (T045) may force small changes to the builders (T036), the edit run (T037), and the concurrency in T038, because the response shape that carries page and locator ids, and concurrent calls on one session, are not verified yet.
- The font family cannot be set per element (no field in `format_text`); the font choice is only sent in the `create-design` brief, as noted in plan.md. "Resilient font handling" therefore means: never send a font in `format_text`, never fail the run over formatting, and surface a warning.
- Commit after each task or logical group.
