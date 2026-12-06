# Contract: Module Interfaces

Public interfaces between modules in `src/speak_canvas/`. Signatures are contracts, not
implementation. All functions are fully type-hinted.

## `photo_analyzer.py` (sync, offline, deterministic)

```python
def scan_folder(
    folder: Path,
    *,
    target_count: int | None = None,
    blur_threshold: float = 100.0,
    hash_distance: int = 6,
    on_progress: Callable[[int, int], None] | None = None,
) -> ScanResult: ...

def read_capture_time(path: Path) -> tuple[datetime, TimestampSource]: ...
def blur_score(image: Image.Image) -> float: ...
def count_faces(image: Image.Image) -> int: ...
def group_duplicates(photos: Sequence[PhotoRecord], max_distance: int) -> tuple[DuplicateGroup, ...]: ...
def recommend_keepers(
    photos: Sequence[PhotoRecord],
    groups: Sequence[DuplicateGroup],
    target_count: int | None = None,   # N slices of the timeline, best photo per slice
) -> tuple[PhotoRecord, ...]: ...      # fewer than N if fewer pass the filters
```

Guarantees: no network access; no randomness; same folder content gives the same `ScanResult`;
unreadable files are returned in `skipped`, never raised.

## `layout_engine.py` (pure)

```python
def build_layout(
    photos: Sequence[ApprovedPhoto],   # path, width, height, caption
    settings: AlbumSettings,
    page_width: int,
    page_height: int,
) -> AlbumLayout: ...
```

Guarantees: no I/O; integer pixels; invariants listed in `data-model.md`; RTL mirrors LTR exactly.

## `rtl_text.py` (pure)

```python
def contains_hebrew(text: str) -> bool: ...
def prepare_text(text: str) -> str: ...      # prepends U+200F once when Hebrew is present
def align_for(direction: FlowDirection, text: str) -> Literal["start", "end"]: ...
```

## `canva_client.py` (async, network)

```python
class CanvaAuth:
    def status(self) -> CanvaConnection: ...           # reads token cache, no network
    async def connect(self) -> CanvaConnection: ...    # runs loopback OAuth flow
    def provider(self) -> OAuthClientProvider: ...

async def generate_album(
    auth: CanvaAuth,
    approved: Sequence[ApprovedPhoto],
    settings: AlbumSettings,
    on_progress: Callable[[GenerationProgress], None] | None = None,
) -> GeneratedAlbum: ...
```

Raises: `ReconnectRequired`, `GenerationError(step, message, retryable)`.
`generate_album` calls `build_layout` after `read-design` supplies the page size, and uploads only
the photos in `approved`.

## `app.py` (UI wiring)

```python
def build_app() -> gr.Blocks: ...
def main() -> None: ...    # launches on 127.0.0.1; exposed as the `speak-canvas` script
```

`app.py` contains no analysis, layout, or MCP logic; it only calls the functions above.
