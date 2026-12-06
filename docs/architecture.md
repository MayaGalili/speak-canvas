# SpeakCanvas Architecture

Derived from `specs/001-photo-album-builder/plan.md` and its `contracts/`. Tool field names come
from the exported schemas in `docs/canva_mcp_tools.json`.

## 1. Modules and trust boundaries

Everything inside the green box runs on the user's machine with zero LLM tokens. Only
`canva_client.py` talks to the network, and only to Canva.

```mermaid
flowchart TD
    subgraph LOCAL["100% local, deterministic, zero LLM tokens"]
        direction TB
        APP["app.py<br/>Gradio UI and orchestration"]
        THEME["ui_theme.py<br/>Gradio theme and styling"]
        CURATION["curation.py<br/>include, exclude, captions, readiness"]
        MODELS["models.py<br/>dataclasses and enums"]
        ANALYZER["photo_analyzer.py<br/>EXIF or mtime, blur, phash duplicates, faces"]
        LAYOUT["layout_engine.py<br/>pure integer pixel math"]
        RTL["rtl_text.py<br/>U+200F prefix, text alignment"]
        FOLDER[("Local photo folder<br/>originals never leave until approved")]
        THUMBS[("Temp thumbnails")]
    end

    subgraph NET["Network: Canva only"]
        CLIENT["canva_client.py<br/>OAuth, MCP session, album builder"]
        TOKENS[("Local token cache<br/>.canva_mcp_tokens.json, git-ignored")]
    end

    MCP{{"Canva Remote MCP<br/>https://mcp.canva.com/mcp"}}
    UPLOAD{{"Canva pre-signed uploadUrl<br/>returned by create-upload-url"}}

    APP --> THEME
    APP --> CURATION
    CURATION --> MODELS
    APP --> ANALYZER
    APP --> LAYOUT
    APP --> CLIENT
    ANALYZER --> MODELS
    LAYOUT --> MODELS
    LAYOUT --> RTL
    CLIENT --> MODELS
    CLIENT --> LAYOUT
    CLIENT --> RTL
    ANALYZER -- reads --> FOLDER
    APP -- writes --> THUMBS
    CLIENT -- reads approved photos only --> FOLDER
    CLIENT <--> TOKENS
    CLIENT -- "httpx2.AsyncClient + OAuth, streamable HTTP" --> MCP
    CLIENT -- "raw bytes POST, octet-stream" --> UPLOAD
```

Dependency rules:

- `app.py` is the only module that depends on Gradio, and it contains no analysis, layout, or MCP
  logic.
- `photo_analyzer.py`, `layout_engine.py`, and `rtl_text.py` import no network libraries.
- `canva_client.py` calls `build_layout` itself, after `read-design` supplies the real page size.

## 2. End-to-end data flow

Order of events from folder to finished album. Nothing is uploaded before the user presses
"Create album in Canva".

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant UI as app.py (Gradio)
    participant AN as photo_analyzer.py
    participant LY as layout_engine.py
    participant CC as canva_client.py
    participant MCP as Canva Remote MCP
    participant UP as Canva uploadUrl

    rect rgb(225, 245, 225)
    Note over U,AN: Local only, zero LLM tokens, offline
    U->>UI: Enter folder path, press Scan
    UI->>AN: scan_folder(folder)
    AN-->>UI: ScanResult (chronological, flags, recommended keepers)
    U->>UI: Include or exclude photos, add captions, set album options
    end

    rect rgb(255, 243, 214)
    Note over U,CC: Connection, first run only
    U->>UI: Connect to Canva
    UI->>CC: connect()
    CC->>MCP: OAuth via loopback callback, token cached locally
    end

    U->>UI: Create album in Canva (approved photos only)
    UI->>CC: generate_album(approved, settings)

    rect rgb(225, 235, 250)
    Note over CC,UP: Two tasks run concurrently (asyncio TaskGroup)
    par Upload photos
        loop each approved photo
            CC->>MCP: create-upload-url
            MCP-->>CC: uploadUrl
            CC->>UP: POST raw bytes (application/octet-stream)
            UP-->>CC: asset id (asset_id, id, or mediaId)
        end
    and Create base design, no references
        CC->>MCP: create-design (brief with style, mood, dimensions, font)
        MCP-->>CC: job_id, continuation_token, polling_policy
        loop until status is completed
            CC->>CC: wait polling_policy.wait_seconds
            CC->>MCP: get-create-design-async-job (job_id and continuation_token)
            MCP-->>CC: status, new continuation_token, design.id when done
        end
    end
    CC->>MCP: read-design (open_transaction true)
    MCP-->>CC: transaction_id, edit_url, pages (id, width, height)
    end

    rect rgb(225, 245, 225)
    Note over CC,LY: Deterministic layout, pure math
    CC->>LY: build_layout(approved, settings, page width, page height)
    LY-->>CC: AlbumLayout (integer pixel boxes, captions, RTL or LTR order)
    end

    rect rgb(225, 235, 250)
    Note over CC,MCP: Two-step commit, page_index is 1-based
    CC->>MCP: edit-design keep_open: update_title, add_page, delete_element
    CC->>MCP: edit-design keep_open per page: insert_fill, add_text (U+200F prefix for Hebrew)
    MCP-->>CC: draft page state with locator ids
    CC->>MCP: edit-design keep_open per page: format_text (text_align end for RTL)
    CC->>MCP: edit-design commit, operations empty
    end

    CC-->>UI: GeneratedAlbum (design_id, edit_url)
    UI-->>U: Clickable edit_url
```

## 3. Operation order inside the commit

Based on the exported tool schemas:

- `add_text` and `insert_fill` take a `page_id`; `format_text` and `delete_element` take a
  `locator_id`. Formatting therefore runs in a later `keep_open` call, after the locator ids are
  read from the `edit-design` response (response shape to confirm in the live smoke test).
- `add_page` accepts `title`, `width`, `height`, and `background_color`, and returns no id in its
  request; new page ids come from the response or a `read-design` with the open transaction.
- `format_text.formatting` has no font-family field. The chosen font (Assistant, Heebo, Rubik,
  Alef) can only be passed as text in the `create-design` brief or through a brand kit, and
  whether Canva honors it is unverified.
- `commit` and `cancel` cannot be sent together with operations, so the commit is its own call.

## 4. Local versus Canva summary

| Step | Runs where | LLM tokens | Network |
|------|-----------|-----------|---------|
| Scan, EXIF or mtime, sort | Local | 0 | None |
| Blur, duplicates, faces, recommendation | Local | 0 | None |
| Curation, captions, settings | Local (Gradio on 127.0.0.1) | 0 | None |
| Pixel layout | Local, pure functions | 0 | None |
| OAuth connect | Local callback plus Canva consent | 0 | Canva |
| Upload, create design, edit, commit | `canva_client.py` | 0 | Canva MCP and pre-signed upload URL |
