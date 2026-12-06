# Contract: Gradio UI

Local app on `127.0.0.1`, used in a browser. UI text is English in the MVP; album names and
captions are fully Hebrew-capable and render right-to-left when they contain Hebrew.

## Visual design

Goal: calm, photo-first, friendly. Implemented in `src/speak_canvas/ui_theme.py` (a Gradio theme
object plus one small CSS string), so `app.py` stays free of styling details.

- **Theme**: a custom `gr.themes.Soft`-based theme, light and dark aware. One warm accent color
  (soft coral or amber) for primary buttons, active step, and keeper badges; neutral backgrounds
  so photos are the most colorful thing on screen. Rounded corners, generous spacing.
- **Typography**: Heebo for the interface (supports Hebrew and Latin, loaded as a web font with a
  system fallback); larger headings, readable body size.
- **Header**: app name, one-line tagline, and a small Canva connection chip (green dot or gray dot).
- **Step bar**: five numbered steps at the top (Connect, Scan, Curate, Style, Create) with the
  current step highlighted and finished steps ticked. Each step is a tab; the next step's button
  stays disabled until its requirements are met, with a short hint saying what is missing.
- **Cards**: each step is a card with a title, a short helper line, and one clear primary
  action. Secondary actions are visually quieter.
- **Photos**: large thumbnails in a responsive grid. Small badges on each thumbnail: green
  "Keeper", gray "Duplicate", amber "Blurry", and a small people icon for faces; date shown under
  the thumbnail. Selected photo gets an accent outline.
- **Empty states**: friendly text and a hint instead of blank areas (for example "Choose a folder
  to begin").
- **Messages**: success, warning, and error banners in plain language; no stack traces shown.
- **RTL**: text inputs for album name and caption use right-to-left direction and alignment
  automatically when Hebrew is typed; a live preview card renders the album name and a sample
  caption in the chosen direction, style color, and font size.
- **Responsive**: usable from about 1024 px width; galleries reflow columns.
- **Accessibility**: sufficient color contrast, labels on every control, badges also carry text
  (not color alone), keyboard-reachable buttons.

## Screens (tabs in one Blocks app)

### 1. Connect

| Element | Behavior |
|---------|----------|
| Status chip | Connected / Not connected / Expired (spec FR-002); also shown in the header |
| "Connect to Canva" button | Starts the loopback OAuth flow, updates the chip |
| Helper text | One sentence on why this is needed and that photos are not uploaded yet |
| Error text | Clear message for cancel or deny; retry allowed |

### 2. Scan

| Element | Behavior |
|---------|----------|
| Folder path textbox | Required; validated as an existing folder |
| "How many photos do you want?" number field | Optional whole number >= 1; empty means "let the app decide"; inline error for invalid values |
| "Scan" button | Runs `scan_folder(folder, target_count=...)`; progress bar; no network |
| Summary cards | Found, keepers, rejected, duplicates, skipped (with reasons) |
| Shortfall notice | If fewer than the requested photos were good enough: "Only M of N photos were good enough" |

### 3. Curate

| Element | Behavior |
|---------|----------|
| Keepers gallery | Chronological, badges and date per thumbnail |
| Candidates gallery | Rejected and duplicate photos with reason label |
| "Exclude selected" / "Include selected" | Moves the selected photo; order re-sorted chronologically |
| Caption textbox | For the selected photo; Hebrew, English, or mixed; stored verbatim |
| Counter | "42 photos selected (about 21 pages)" updates live (FR-038) |

### 4. Style

| Field | Control | Default |
|-------|---------|---------|
| Album name | Textbox (required) | empty |
| Page flow | Radio: RTL / LTR | RTL |
| Style and mood | Dropdown of 4 presets with a small color swatch each | Minimalist |
| Font | Dropdown: Assistant, Heebo, Rubik, Alef | Assistant |
| Base font size | Slider 10 to 72 | 18 |
| Photos per page | Radio 1 / 2 / 3 | 2 |
| Album size | Radio with small shape icons: Square 21x21 cm, Landscape A4, Portrait A4 | Square 21x21 cm |
| Live preview card | Shows album name and a sample caption with the chosen direction, color, and size |
| Font note | "Canva may not apply this font exactly; you can change it in Canva afterwards." |

### 5. Create

| Element | Behavior |
|---------|----------|
| "Create album in Canva" | Disabled until connected, name set, and at least one keeper |
| Checklist | Shows which of the three requirements is still missing (FR-023) |
| Upload notice | "N photos will be uploaded to your Canva account" shown before the button |
| Progress | Steps: create design, upload photos (n of N), lay out pages, commit |
| Result | Large clickable "Open your album in Canva" link (`edit_url`), page and photo count |
| Failure | Failed step name, friendly message, "Retry" button; curation and settings preserved |

## Privacy rules visible in the UI

- No photo is uploaded before the user presses "Create album in Canva".
- The upload count is stated before upload starts.

## State

`gr.State` holds `ScanResult`, current photo statuses and captions, and `AlbumSettings`. State is
per browser session and not written to disk.
