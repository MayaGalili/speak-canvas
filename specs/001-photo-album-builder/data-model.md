# Data Model: SpeakCanvas Photo Album Builder (MVP)

All models are immutable-style dataclasses (`@dataclass(frozen=True, slots=True)` where
practical) in `src/speak_canvas/models.py`, fully type-hinted. No persistence beyond the OAuth
token file; state lives in the Gradio session.

## Enumerations

- **PhotoStatus**: `keeper`, `rejected`, `duplicate`, `skipped`.
- **RejectReason**: `blurry`, `duplicate`, `unreadable`, `unsupported`, `user_excluded`, `not_selected` (good photo left out by the
  target count).
- **TimestampSource**: `exif`, `file_mtime`.
- **FlowDirection**: `rtl` (default), `ltr`.
- **AlbumSize**: `square_21` (Square 21x21 cm, default), `landscape_a4` (Landscape A4),
  `portrait_a4` (Portrait A4). Each maps to a label, physical size, and the `create-design`
  `format` value (see contracts/canva-mcp-flow.md). It never supplies layout pixel sizes.
- **StylePreset**: `minimalist`, `warm_travel`, `classic_family`, `vibrant`.
- **FontChoice**: `Assistant`, `Heebo`, `Rubik`, `Alef`.

## PhotoRecord

| Field | Type | Notes |
|-------|------|-------|
| `path` | `Path` | Absolute path to the original file |
| `captured_at` | `datetime` | EXIF time or file mtime (naive local time) |
| `timestamp_source` | `TimestampSource` | |
| `width`, `height` | `int` | After applying EXIF orientation |
| `blur_score` | `float` | Laplacian variance on normalized image |
| `is_blurry` | `bool` | `blur_score < threshold` |
| `phash` | `str` | 64-bit perceptual hash (hex) |
| `duplicate_group` | `int \| None` | Group id; `None` if unique |
| `face_count` | `int` | Haar detections |
| `status` | `PhotoStatus` | Current classification |
| `reason` | `RejectReason \| None` | Why not a keeper |
| `caption` | `str` | Empty by default; user text as entered |

**Validation**: `width, height > 0`; `caption` is stored exactly as entered; ordering key is
`(captured_at, path.name)`.

**State transitions**: A scan sets `keeper`, `rejected`, `duplicate`, or `skipped`. The user can
move a photo between `keeper` and `rejected`/`duplicate` at any time before generation
(`user_excluded` when a recommended keeper is removed). `skipped` photos cannot become keepers.

## DuplicateGroup

| Field | Type | Notes |
|-------|------|-------|
| `group_id` | `int` | |
| `members` | `tuple[Path, ...]` | In chronological order |
| `best` | `Path` | Highest blur score, then face count, then earliest |

## ScanResult

| Field | Type | Notes |
|-------|------|-------|
| `folder` | `Path` | |
| `photos` | `tuple[PhotoRecord, ...]` | Chronological, includes all statuses except skipped |
| `skipped` | `tuple[SkippedFile, ...]` | `SkippedFile(path, reason)` |
| `groups` | `tuple[DuplicateGroup, ...]` | |
| `requested_count` | `int \| None` | From the ScanRequest |
| `available_count` | `int` | Photos that passed the filters |

**Derived**: `keepers` (status `keeper`) and `candidates` (all others), both chronological.

## ScanRequest

| Field | Type | Default / Validation |
|-------|------|----------------------|
| `folder` | `Path` | Must exist and be a directory |
| `target_count` | `int \| None` | `None` means the app decides; otherwise a whole number >= 1 |

**Selection rule** (deterministic, zero LLM): after the blur and duplicate filters, if
`target_count` is set and there are more good photos than that, split the chronological list into
`target_count` equal slices and take the highest-scoring photo of each slice (score: blur score,
then face count, then earliest). If fewer good photos exist, return all of them; rejected photos
are never added automatically. `ScanResult` carries `available_count` and `requested_count` so
the UI can say "Only M of N photos were good enough".

## AlbumSettings

| Field | Type | Default / Validation |
|-------|------|----------------------|
| `name` | `str` | Required, non-empty after strip |
| `direction` | `FlowDirection` | `rtl` |
| `style` | `StylePreset` | `minimalist` |
| `font` | `FontChoice` | `Assistant` |
| `base_font_size` | `int` | Pixels, 10 to 72, default 18 |
| `photos_per_page` | `int` | 1 to 3, default 2 |
| `album_size` | `AlbumSize` | `square_21` |

## Layout types (output of the layout engine)

- **Box**: `x, y, width, height` as `int` pixels, origin at the page top-left.
- **PhotoPlacement**: `photo_path: Path`, `box: Box`, `caption: CaptionPlacement | None`.
- **CaptionPlacement**: `text: str` (already RTL-prepared), `box: Box`, `align: "start" | "end"`,
  `font_size: int`.
- **PageLayout**: `page_number: int` (1-based, matches Canva `page_index`),
  `placements: tuple[PhotoPlacement, ...]`, `title: TextPlacement | None` (title page only).
- **AlbumLayout**: `pages: tuple[PageLayout, ...]`, `page_width: int`, `page_height: int`.

**Invariants** (asserted in tests): boxes lie inside the page margins; no two boxes on a page
overlap; photo box aspect ratio matches the source within 1 pixel of rounding; photo order across
pages equals chronological order of the approved list.

## CanvaConnection (runtime only)

| Field | Type | Notes |
|-------|------|-------|
| `state` | `"connected" \| "not_connected" \| "expired"` | Derived from token cache and last call |
| `token_path` | `Path` | `.canva_mcp_tokens.json`; contents never logged |

## GeneratedAlbum

| Field | Type | Notes |
|-------|------|-------|
| `design_id` | `str` | From `design.id` |
| `edit_url` | `str` | From `design_metadata.urls.edit_url` |
| `uploaded_count` | `int` | Must equal the number of approved photos |
| `page_count` | `int` | |
| `warnings` | `tuple[str, ...]` | Non-fatal notes, for example "font not applied" or "formatting simplified" |

## GenerationProgress / GenerationError

- **GenerationProgress**: `step` (`create_design`, `upload_photos`, `layout_pages`, `commit`),
  `done`, `total`, `message`.
- **GenerationError**: `step`, `message`, `retryable: bool`. Carries no token or URL secrets.

## Relationships

`ScanResult` 1..* `PhotoRecord`; `DuplicateGroup` groups `PhotoRecord`s;
approved `PhotoRecord`s + `AlbumSettings` -> `AlbumLayout` -> operations sent for one
`GeneratedAlbum`.
