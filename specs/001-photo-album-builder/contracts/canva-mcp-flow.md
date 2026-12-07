# Contract: Canva Remote MCP Flow

Source of truth: the verified constraints supplied for this plan. Items marked **(to confirm)** are
not yet verified and must be checked in the first live smoke test.

Endpoint: `https://mcp.canva.com/mcp`. Every tool call includes a `user_intent` string.

## 0. Session

```text
httpx2.AsyncClient(auth=oauth_provider, timeout=60s)
  -> streamable_http_client(CANVA_MCP_URL, http_client=client)  # yields (read_stream, write_stream)
    -> ClientSession(read_stream, write_stream).initialize()
```

## 1. Upload (per approved photo)

1. `create-upload-url` -> JSON with camelCase `uploadUrl`.
2. `POST {uploadUrl}`, header `Content-Type: application/octet-stream`, body = raw image bytes.
3. Response JSON -> asset id from `asset_id`, else `id`, else `mediaId`.

Failure: any missing field or non-2xx status is a retryable `upload_photos` error for that photo.

## 2. Create base design

- `create-design` with `brief` (style, mood, font, and the requested size in words, for example
  "square 21 x 21 cm photo album") and NO `references`.
- Size fields: verified in `docs/canva_mcp_tools.json` (the file is in `docs/`, not `doc/`):
  `create-design` has NO width or height fields. It has an optional named `format`, and its
  description warns that a format name without orientation resolves to a square design. So:
  - Square 21x21 cm: omit `format`; the brief states the size. Square is the default shape.
  - Landscape A4 / Portrait A4: pass `format` as `"Flyer (Landscape A4)"` / `"Flyer (Portrait A4)"`
    (the landscape name is the schema's own example; the portrait name is **(to confirm)** live)
    and also state the size in the brief.
- The brief and `format` only request a size. The real size is whatever `read-design` returns
  (step 4), and `add_page` for extra pages passes that same `width` and `height` so every page
  matches. If the actual aspect ratio differs from the request by more than 2 percent, the client
  adds a warning to `GeneratedAlbum.warnings` and the layout follows the actual size.
- Response: `job_id`, `continuation_token`, `polling_policy.wait_seconds`.

## 3. Poll

Loop until `status == "completed"` or `"failed"`:

1. Sleep `polling_policy.wait_seconds` (latest value) before every poll.
2. `get-create-design-async-job` with BOTH `job_id` and `continuation_token`.
3. Replace the stored `continuation_token` and `wait_seconds` from the response.
4. On `completed`, read `design.id`. On `failed`, raise `GenerationError(step="create_design")`.
5. `polled_too_early` is treated as "wait again", not as failure. Cap on total polls and time.

## 4. Open transaction

`read-design(design_id, open_transaction=True)` ->

- `transaction.transaction_id`
- `design_metadata.urls.edit_url`
- `design_content.pages[]` each with `id` and `dimensions.width` / `dimensions.height` (pixels,
  for example 1056 x 816). The layout engine receives page size from here.

## 5. Edit (two-step commit)

`page_index` is **1-based** (>= 1).

**Step 1 (repeatable)**: `edit-design(transaction_id, page_index, operations=[...],
finalize="keep_open")`. Allowed operation types: `update_title`, `add_page`, `delete_element`,
`insert_fill`, `add_text`, `format_text`.

**Step 2 (once)**: `edit-design(transaction_id, operations=[], finalize="commit")`.

Operation order per run:

1. `update_title` (album name).
2. `add_page` for each page beyond those already present.
3. Per page: `delete_element` for pre-existing placeholders, then `insert_fill` for each photo
   (`asset_type="image"`, `asset_id`, `alt_text`, `top`, `left`, `width`, `height`), then
   `add_text` for each caption and the title, then `format_text` (font, size, `text_align`).
4. Commit.

Field names verified against `docs/canva_mcp_tools.json`:

- `add_page`: optional `title`, `width`, `height`, `background_color` (hex); no page id.
- `insert_fill` and `add_text`: take `page_id`.
- `delete_element` and `format_text`: take `locator_id`; `format_text` nests its options under
  `formatting` (`font_size`, `text_align`, `color`, `font_weight`, `line_height`, ...).
- `formatting` has no font-family field; the font can only go into the `create-design` brief
  or a brand kit, and Canva honoring it is unverified.
- `commit` and `cancel` cannot be sent with operations.

Still **(to confirm)** live: the response shape that returns locator ids and new page ids, which
decides how `format_text` and `delete_element` calls are built. Because formatting needs
locator ids, it runs in a later `keep_open` call than the `add_text` that created the element.

## 6. Hebrew / RTL text

- Hebrew or mixed strings: prepend `‏` before `add_text`.
- `format_text` with `text_align="end"` for RTL albums.
- English-only captions in LTR albums: no prefix, `text_align="start"`.

## 7. Result

Return `GeneratedAlbum(design_id, edit_url, uploaded_count, page_count)`. The UI shows
`edit_url` as a clickable link.

## Error and retry rules

| Step | Behavior |
|------|----------|
| Upload | Retry up to 3 times with backoff; then fail with the photo name |
| Create / poll | Fail on `failed` status or timeout; no partial design is edited |
| Edit (keep_open) | Fail the run; the uncommitted transaction is abandoned |
| Commit | Fail the run; the user can retry from step 2 using the uploaded asset ids |
| Auth expiry | Raise `ReconnectRequired`; the UI keeps curation state |

Logs MUST NOT contain tokens, authorization URL query strings, or upload URLs.

## Template designs (base design with existing photo frames)

When `read-design` shows image elements on the base design, they are filled instead of laying
pages out from scratch: slots are ordered per page top to bottom, then right to left (RTL) or
left to right (LTR); photos map to them in chronological order with `update_fill` (by
`locator_id`; `insert_fill` would add a new element). Unused frames are removed with
`delete_element`. The page 1 title is changed with `replace_text` (RLM prefix and
`text_align="end"` for Hebrew). Extra photos continue on pages added with `add_page`. There is
no operation to delete a page, so unused trailing photo pages are emptied and the user is told.
**(to confirm)** live: the exact element shape (`type` value for photo frames, position keys).
