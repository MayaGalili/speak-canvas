# Quickstart: Validating the Photo Album Builder

A run-and-verify guide. Contracts: [canva-mcp-flow](contracts/canva-mcp-flow.md),
[module-interfaces](contracts/module-interfaces.md), [ui-contract](contracts/ui-contract.md).
Entities: [data-model](data-model.md).

## Prerequisites

- Python 3.12+ and `uv` installed.
- A Canva account (for scenarios 4 and 5 only).
- A test folder of 20 to 50 photos: a few blurry, one burst of near-duplicates, some with
  people, at least one with no EXIF data.

## Setup

```bash
uv sync
uv add gradio pillow pillow-heif opencv-python-headless imagehash
uv add --dev pytest pytest-asyncio mypy ruff
```

## Scenario 1: Offline checks (no Canva needed)

```bash
uv run pytest tests/unit tests/integration
uv run mypy --strict src
```

Expected: all pass; layout invariants hold; the same input yields identical results on repeat
runs (SC-005, SC-009).

## Scenario 2: Scan and recommend (User Story 1)

```bash
uv run speak-canvas
```

Open the printed local address, go to **Scan**, enter the test folder path, enter a target such
as 15 photos, and press **Scan** with networking disabled. Expected:

- Exactly 15 keepers, spread across the whole timeline; entering a number larger than the good
  photos available returns only those and shows "Only M of N photos were good enough".
- The step bar, badges, and preview look polished, and Hebrew text is right-to-left.

- Photos listed in chronological order, no-EXIF photo placed by file time.
- Blurry photos rejected with reason "blurry".
- The burst reduced to one keeper, the rest marked duplicate.
- Photos with faces badged.

## Scenario 3: Curate and configure (User Story 2)

In **Curate**: move a rejected photo to keepers, exclude a keeper, add a Hebrew caption mixing
digits (for example `אוסטרליה 2026 - יום 3`). In **Album settings**: set name `אוסטרליה 2026`,
keep RTL, choose a style, font, size, 2 photos per page, and an album size (try each of Square 21x21 cm, Landscape A4, Portrait A4). Expected: selection stays
chronological; **Create album** stays disabled until the name and at least one keeper exist.

## Scenario 4: Connect to Canva (User Story 3)

Press **Connect to Canva**, approve in the browser. Expected: badge shows Connected. Restart the app:
the badge still shows Connected. The token file `.canva_mcp_tokens.json` is created locally and
stays untracked by git.

## Scenario 5: Generate (User Story 4)

Press **Create album in Canva** for both RTL and LTR runs. Expected:

- Progress through create design, upload n of N, lay out pages, commit.
- Only approved photos uploaded (the pre-upload notice count matches).
- The returned `edit_url` opens the album in Canva; the title, photo order, captions, and flow
  direction match the settings (RTL starts on the right); Hebrew captions read correctly.
- Running again with identical input produces an identical layout.

## Live smoke test (opt-in)

```bash
uv run pytest -m live tests/live
```

Confirms the items marked "(to confirm)" in the Canva MCP contract: `add_page`, `delete_element`,
and `format_text` payload fields, and font name acceptance. Excluded from default runs.

## Failure checks

- Cancel consent: UI shows not connected and allows retry.
- Disconnect the network mid-upload: UI names the failed step, keeps selection, offers Retry.
