# Research: SpeakCanvas Photo Album Builder (MVP)

All technical context items were resolved from the user-supplied verified constraints and from
the existing PoC in `scripts/`. No `NEEDS CLARIFICATION` items remain. These are design decisions,
not live-verified facts, unless marked "verified (PoC)".

## 1. Canva transport and authentication

- **Decision**: `httpx2.AsyncClient(auth=OAuthClientProvider)` passed to
  `streamable_http_client("https://mcp.canva.com/mcp", http_client=...)`, then `ClientSession`.
  The context yields a 2-tuple `(read_stream, write_stream)`.
- **Rationale**: Required by the constitution (Principle III) and verified in the PoC. Dynamic
  client registration and PKCE through the MCP SDK mean users never create a Canva developer app.
- **Alternatives**: A Canva Connect REST client was rejected by the constitution.

## 2. OAuth callback and token cache

- **Decision**: Refactor `FileTokenStorage`, `handle_redirect`, and `handle_callback` from
  `scripts/create_oauth_provider.py` into `canva_client.py`. Keep the loopback callback on
  `127.0.0.1:8765` and the token cache `.canva_mcp_tokens.json`.
- **Rationale**: Working and verified (PoC). Persistent cache meets FR-002 and SC-010.
- **Changes needed**: replace `print` with `logging` (and never log the authorization URL's
  query or any token); add a timeout to the callback wait so a cancelled consent does not hang
  forever (FR spec edge case); set file mode `0600` on the token file; validate the `state`
  value; surface a `ConnectionStatus` for the UI.
- **Alternatives**: OS keyring storage; deferred, since the cache file is already git-ignored.

## 3. Upload flow

- **Decision**: `create-upload-url` -> read camelCase `uploadUrl` -> POST raw bytes with
  `Content-Type: application/octet-stream` -> read the asset id from `asset_id`, `id`, or
  `mediaId`.
- **Rationale**: Verified constraint. Uploads run sequentially with a small bounded concurrency
  (2) and per-photo retry; only approved photos are passed in.
- **Large images**: Photos are uploaded as originals unless larger than 25 MB, in which case a
  downscaled JPEG copy (long edge 4096 px) is uploaded. The threshold is a configurable
  constant, as the true Canva limit was not verified.

## 4. Design creation and polling

- **Decision**: `create-design` with `brief` only (no `references`), then poll
  `get-create-design-async-job` with `job_id` and `continuation_token` until
  `status == "completed"`, extracting `design.id`. Sleep `polling_policy.wait_seconds` before
  each poll to avoid `polled_too_early`; cap total polls and total time; stop on `failed`.
- **Rationale**: Verified constraint. The PoC's multi-location `design_id` probing is replaced
  by the single verified path `design.id`.

## 5. Page editing

- **Decision**: `read-design(design_id, open_transaction=True)` for `transaction.transaction_id`,
  `design_metadata.urls.edit_url`, and `design_content.pages[*].id/dimensions`. Then
  `edit-design(..., finalize="keep_open")` batches with 1-based `page_index`, and a final
  `edit-design(operations=[], finalize="commit")`.
- **Rationale**: Verified constraint; the explicit commit ensures all pages land atomically.
- **Operation set**: `update_title`, `add_page`, `delete_element`, `insert_fill`, `add_text`,
  `format_text`. `delete_element` removes any placeholder elements the generated base design
  contains so that the layout engine fully controls page content.
- **Returned link**: `edit_url` from `read-design` (not a hand-built URL; the PoC built one from
  the design id).

## 6. Hebrew RTL text

- **Decision**: Pure helper `prepare_text(text)` prepends U+200F when the string contains any
  Hebrew character (U+0590 to U+05FF), unless already present; `format_text` with
  `text_align="end"` for RTL albums and `"start"` for LTR albums with pure-English captions.
- **Rationale**: Verified constraint. Applying the mark only to Hebrew or mixed strings keeps
  English captions untouched.
- **Alternatives**: Wrapping with RLE/PDF embedding characters; rejected as less compatible with
  Canva's text renderer and not verified.

## 7. Photo analysis

- **Capture time**: Pillow EXIF `DateTimeOriginal` (then `DateTimeDigitized`, `DateTime`), else
  file mtime. HEIC via `pillow-heif`. Sort key `(timestamp, file_name)`.
- **Blur**: variance of the Laplacian on a grayscale image downscaled to a fixed long edge
  (800 px) so the score is comparable across resolutions. Threshold constant, default 100.0,
  user-tunable later. Deterministic.
- **Duplicates**: `imagehash.phash` (64-bit). Photos are grouped when Hamming distance is at
  most 6, using union-find over a time-sorted list and comparing within a sliding window to keep
  large folders fast. Best of group: highest blur score, then face count, then earliest.
- **Faces**: OpenCV Haar frontal-face cascade bundled with the package, run on the downscaled
  grayscale image with fixed parameters. Face count of 2 or more flags a group shot.
- **Rationale**: All CPU-only, offline, deterministic, matches Principle II. A per-run cache of
  decoded thumbnails avoids decoding each image three times.
- **Alternatives**: DNN face detectors (need model download, larger), `dhash`/`ahash`
  (less robust for burst shots), CLIP-style quality scoring (violates zero-token/offline spirit).

## 7b. Target photo count

- **Decision**: Optional `target_count` N. After filtering, divide the chronological good photos
  into N equal slices and keep the best of each (blur score, then face count, then earliest). If
  fewer than N good photos exist, return them all and report the shortfall.
- **Rationale**: Covers the whole timeline (a trip is not just its best day), stays deterministic,
  and never silently adds a poor photo.
- **Alternatives**: Pure top-N by score (can cluster on one day); filling the shortfall from
  rejected photos (adds blurry photos without the user's say).

## 7c. Album size

- **Decision**: `AlbumSize` enum (Square 21x21 cm default, Landscape A4, Portrait A4). The size is
  requested in the `create-design` brief and, for the A4 sizes, via the optional `format` field.
  The tool has no width or height fields (checked in `docs/canva_mcp_tools.json`).
- **Layout stays driven by reality**: `layout_engine` receives the page pixel size from
  `read-design`, never from the enum. `add_page` reuses that real width and height for new pages.
- **Rationale**: Canva decides the final pixel size; reading it back keeps every box exact.
- **Open point**: The exact `format` name for Portrait A4 is to confirm in the live smoke test.

## 8. Layout engine

- **Decision**: Pure functions over `AlbumSettings`, page pixel size, and a list of photo
  dimensions. Per page: outer margin, gutter, optional caption band beneath each photo, photos
  scaled to fit their cell preserving aspect ratio (contain, never crop or stretch), centered in
  the cell. 1 photo: one cell; 2 photos: side by side on landscape pages, stacked on portrait or
  square pages; 3 photos: one large plus two stacked (large on the reading-start side).
- **RTL/LTR**: Cells are generated left to right, then mirrored horizontally for RTL so the first
  photo sits on the right and caption alignment flips. Pixel values are integers with remainders
  assigned to the last cell, so results are exact and repeatable.
- **Title page**: Page 1 carries the album name; photo pages follow. The base design's first
  page is reused as the title page and `add_page` supplies the rest.
- **Rationale**: Pure and testable with golden values (SC-005, SC-009).

## 9. Style and mood presets

- **Decision**: Static preset table (Minimalist, Warm Travel, Classic Family, Vibrant) mapping to
  background color, text color, margin and gutter scale, and a text phrase appended to the
  `create-design` brief. Fonts: Assistant, Heebo, Rubik, Alef.
- **Open point**: Whether `format_text` accepts these font names in Canva's catalog is to be
  confirmed in the first live smoke test; unsupported fonts fall back to the default with a
  visible warning in the result.

## 10. Gradio UI

- **Decision**: One Gradio Blocks app with `gr.State` for the scan result and settings. Local
  images are shown from generated thumbnails in a temp directory registered via
  `allowed_paths`; the server binds to `127.0.0.1`. Long tasks use generators and `gr.Progress`.
  Canva calls run in the app's event loop through async handlers.
- **Folder selection**: A text path input with a validate button (the browser cannot expose a
  real folder path). A native folder dialog is out of scope.
- **Curation**: Two `gr.Gallery` components (keepers, rejected) plus move buttons operating on the
  selected thumbnail, and a caption textbox bound to the selected photo. RTL is applied to
  Hebrew inputs with `rtl` text direction.

## 11. Testing strategy

- Analyzer tests use images generated in memory/tmp (sharp noise vs Gaussian-blurred, copies with
  small JPEG changes, solid faces are not synthesized; face detection is tested with a bundled
  tiny fixture or the detector function is injected).
- Layout tests assert exact boxes for 1, 2, and 3 photos, RTL and LTR, odd remainders, and mixed
  aspect ratios; plus property checks (no overlap, inside margins, aspect ratio preserved).
- `canva_client` tests drive a fake session returning recorded response shapes, covering
  `polled_too_early`, failure mid-upload, and the keep_open then commit sequence.
