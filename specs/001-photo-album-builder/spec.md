# Feature Specification: SpeakCanvas Photo Album Builder (MVP)

**Feature Branch**: `001-photo-album-builder`

**Created**: 2026-12-06

**Status**: Draft

**Input**: User description: "Build the MVP specification for SpeakCanvas, an open-source (Apache-2.0) desktop web application that turns a local folder of photos into a chronologically ordered, styled Canva photo album. Users connect Canva with a one-click sign-in, scan a local folder, get automatic quality filtering and keeper recommendations, curate photos and configure the album (name, Hebrew/English captions, RTL/LTR flow, style, fonts, photos per page), and generate the album in Canva with a direct link to open it."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Scan a Folder and Get Smart Photo Recommendations (Priority: P1)

A user points the app at a local folder of photos. The app reads each photo's capture time (falling back to the file's last-modified time when none is embedded), sorts everything chronologically, and automatically flags blurry photos and near-duplicates and identifies photos with faces or groups. It then recommends a set of "keepers". All of this happens on the user's computer, and no photo leaves the machine.

**Why this priority**: This is the core value of the product. Without it, users must hand-pick hundreds of photos. It is also fully usable on its own as a local photo triage tool.

**Independent Test**: Point the app at a folder containing a mix of sharp photos, blurry photos, near-duplicate bursts, photos with and without EXIF data, and group shots. Confirm the chronological order is correct, blurry and duplicate photos are flagged, and keepers are recommended, all without a Canva connection and without network access.

**Acceptance Scenarios**:

1. **Given** a folder of photos with embedded capture times, **When** the user scans it, **Then** all photos appear ordered from earliest to latest capture time.
2. **Given** a photo with no embedded capture time, **When** the folder is scanned, **Then** the photo's file modification time is used for ordering.
3. **Given** a set of near-identical photos taken in a burst, **When** the folder is scanned, **Then** only the best one of the set is recommended as a keeper and the others are marked as duplicate candidates with a reason.
4. **Given** a visibly blurry photo, **When** the folder is scanned, **Then** it is marked as rejected with the reason "blurry".
5. **Given** photos containing faces or groups of people, **When** the folder is scanned, **Then** they are identified as people photos and are favored when choosing between otherwise similar candidates.
6. **Given** the same folder and settings scanned twice, **When** results are compared, **Then** the ordering, flags, and recommendations are identical.
7. **Given** the user asks for a target of N photos and more than N good photos exist, **When** the folder is scanned, **Then** exactly N keepers are recommended, chosen as the best photo from each slice of the timeline so the whole story is covered.
8. **Given** the user asks for N photos but only M < N photos pass the filters, **When** the folder is scanned, **Then** exactly M keepers are recommended, no rejected photo is added automatically, and the user is told that only M were available.
9. **Given** the user leaves the target empty, **When** the folder is scanned, **Then** the app decides the number of keepers by quality alone.

---

### User Story 2 - Curate Photos and Configure the Album (Priority: P2)

After scanning, the user sees a gallery of the recommended keepers in chronological order next to the rejected and duplicate candidates. They can move any photo between kept and rejected, add an optional caption (Hebrew or English) to any photo, and fill in album settings: album name, page flow direction (right-to-left by default, or left-to-right), visual style and mood, typography (Hebrew-compatible font choice and base font size), and the preferred number of photos per page (1 to 3).

**Why this priority**: Automatic recommendations will never be perfect, and the user must remain in control of which photos go into their album and how it looks. This builds on Story 1.

**Independent Test**: With scan results available, swap a rejected photo into the keepers, exclude a recommended one, enter a Hebrew caption and a Hebrew album name, change every setting, and confirm the final selection and settings reflect each change.

**Acceptance Scenarios**:

1. **Given** scan results, **When** the user views the gallery, **Then** keepers appear in chronological order and rejected/duplicate candidates appear separately with the reason for each.
2. **Given** a rejected photo, **When** the user includes it, **Then** it joins the keepers in its correct chronological position.
3. **Given** a recommended keeper, **When** the user excludes it, **Then** it moves to the rejected group and is not part of the album.
4. **Given** a photo, **When** the user enters a caption in Hebrew, English, or a mix with numbers, **Then** the caption is kept exactly as entered and displayed correctly in the interface.
5. **Given** the album settings form, **When** the user opens it for the first time, **Then** page flow direction defaults to right-to-left.
6. **Given** the album settings form, **When** the user chooses a style, font, base font size, and photos per page, **Then** the choices are retained until album generation.
7. **Given** an empty album name or zero selected photos, **When** the user tries to continue, **Then** they are told what is missing and cannot start generation.

---

### User Story 3 - Connect a Canva Account (Priority: P3)

A user connects their Canva account with a single click. The app opens Canva's sign-in and consent page in the browser, and on approval returns to the app showing a connected state. The connection is remembered locally, so the user does not need to sign in again on later visits until access expires or is revoked.

**Why this priority**: It is required before anything can be created in Canva, but it is a one-time step and can be developed in parallel with the local stories.

**Independent Test**: Click Connect on a fresh install, approve in Canva, and see "Connected". Restart the app and confirm it still shows connected without prompting again. Revoke access and confirm the app asks the user to reconnect.

**Acceptance Scenarios**:

1. **Given** no saved connection, **When** the user clicks Connect, **Then** they are taken through Canva's sign-in and consent and the app shows a connected state afterward.
2. **Given** a saved connection, **When** the user restarts the app, **Then** it shows connected without requiring sign-in.
3. **Given** the user cancels or denies consent, **When** they return to the app, **Then** it shows a clear not-connected message and allows retrying.
4. **Given** expired or revoked access, **When** the user tries to generate an album, **Then** they are prompted to reconnect and their curation work is not lost.

---

### User Story 4 - Generate the Album in Canva (Priority: P1)

With a Canva connection, a curated selection, and settings in place, the user starts generation. The app creates a new album design in Canva, uploads only the approved photos, arranges them page by page in chronological order using the chosen photos per page, respecting margins, each photo's proportions, the page flow direction, and captions, and applies the chosen style and typography. When finished, it shows a clickable link that opens the finished album for editing in Canva.

**Why this priority**: This is the end result users came for. Together with Story 1 it forms the minimum end-to-end product.

**Independent Test**: With a connected account and a small set of approved photos (including at least one with a Hebrew caption), generate an album in both RTL and LTR modes and open the returned link. Confirm the pages, photo order, captions, and direction are correct.

**Acceptance Scenarios**:

1. **Given** approved photos and valid settings, **When** the user starts generation, **Then** a new album design is created in their Canva account and a link to edit it is shown.
2. **Given** photos excluded by the user, **When** generation runs, **Then** none of those photos are uploaded to Canva.
3. **Given** a photos-per-page setting of N, **When** the album is generated, **Then** pages contain at most N photos each, in chronological order, with no overlap and with consistent margins.
4. **Given** photos with different proportions (portrait, landscape, square), **When** they are placed, **Then** none are stretched or distorted.
5. **Given** RTL flow, **When** the album is generated, **Then** the earliest photo starts on the right and reading order proceeds right to left, with captions aligned accordingly; LTR mirrors this.
6. **Given** a caption mixing Hebrew text and numbers or dates, **When** it is placed on a page, **Then** it reads correctly in order.
7. **Given** identical photos and settings, **When** the album is generated twice, **Then** both albums have identical layouts.
8. **Given** an upload or creation failure part-way through, **When** the process stops, **Then** the user sees which step failed, keeps their curation, and can retry without re-selecting photos.

---

### Edge Cases

- A folder contains no supported images or does not exist: the user sees a clear message and no scan results.
- A folder contains non-image files, hidden files, or corrupt/unreadable images: they are skipped and listed as skipped with a reason, without stopping the scan.
- A folder contains subfolders: only the selected folder's photos are scanned in the MVP.
- Several photos share the same capture time: ties are resolved in a stable, repeatable order (for example by file name).
- Very large folders (thousands of photos): progress is visible and the interface remains responsive.
- Photos with embedded rotation information: they are displayed and placed upright.
- All photos are flagged as blurry or duplicates: the user is informed and can still include any of them manually.
- The requested photo count is zero, negative, or not a whole number: the user is asked to enter a valid number.
- The requested photo count is larger than the number of photos in the folder: treated like "fewer good photos than requested".
- The number of selected photos does not divide evenly by photos per page: the final page holds the remainder.
- An album name or caption contains Hebrew, English, numbers, punctuation, or emoji: it is preserved and displays correctly.
- The Canva connection drops during generation: the user is told clearly and can reconnect and retry.
- The user changes selection or settings after a previous album was generated: a new generation creates a new album and does not alter the earlier one.

## Requirements *(mandatory)*

### Functional Requirements

**Canva Connection**

- **FR-001**: Users MUST be able to connect their Canva account through a single action that completes Canva's sign-in and consent in the browser.
- **FR-002**: The system MUST remember the connection locally between sessions and MUST show the current connection status.
- **FR-003**: The system MUST NOT require users to register their own Canva developer application.
- **FR-004**: The system MUST NOT store, log, or display connection credentials anywhere other than the user's local protected storage.

**Scanning and Filtering**

- **FR-005**: Users MUST be able to choose a local folder of photos to scan.
- **FR-006**: The system MUST read each photo's capture time and fall back to the file's last-modified time when no capture time exists.
- **FR-007**: The system MUST order all scanned photos chronologically with a stable tie-break rule.
- **FR-008**: The system MUST flag blurry photos with a reason.
- **FR-009**: The system MUST group near-duplicate photos and recommend one best photo per group, marking the rest as duplicate candidates with a reason.
- **FR-010**: The system MUST detect photos that contain faces or groups of people and use this when choosing recommended keepers.
- **FR-011**: The system MUST skip unreadable or unsupported files without halting the scan and MUST report what was skipped.
- **FR-012**: All scanning, filtering, duplicate detection, face detection, and ordering MUST happen on the user's computer with no photo data sent elsewhere and without using any AI language-model service.
- **FR-013**: Given identical input, scanning and recommendations MUST produce identical results.
- **FR-014**: The system MUST show scan progress for large folders.
- **FR-035**: Users MUST be able to optionally enter a target number of photos before scanning. When a target N is given and more than N good photos exist, the system MUST recommend exactly N keepers.
- **FR-036**: When choosing N keepers, the system MUST spread the choice across the timeline (the best photo from each slice of time) instead of taking only the highest scores overall, and MUST remain deterministic.
- **FR-037**: When fewer than N photos pass the filters, the system MUST recommend only those photos, MUST NOT automatically add rejected photos, and MUST tell the user how many were available.
- **FR-038**: The system MUST show the expected page count (target or selected photos divided by photos per page) before generation.

**Curation and Configuration**

- **FR-015**: The system MUST present keepers in chronological order alongside rejected and duplicate candidates, each with its reason.
- **FR-016**: Users MUST be able to include, exclude, or swap any photo, with the resulting selection kept in chronological order.
- **FR-017**: Users MUST be able to add an optional caption to any photo in Hebrew, English, or a mix.
- **FR-018**: Users MUST be able to set an album name in Hebrew, English, or a mix, and the album name MUST be required before generation.
- **FR-019**: Users MUST be able to choose page flow direction, RTL or LTR, with RTL as the default.
- **FR-020**: Users MUST be able to choose a visual style and mood from a predefined list (at least Minimalist, Warm Travel, Classic Family, and Vibrant).
- **FR-021**: Users MUST be able to choose a Hebrew-compatible font from a predefined list (at least Assistant, Heebo, Rubik, and Alef) and set a base font size.
- **FR-022**: Users MUST be able to choose photos per page from 1 to 3.
- **FR-043**: Users MUST be able to choose a standard album size from Square 21x21 cm, Landscape A4, and Portrait A4, with Square 21x21 cm as the default, and the generated album pages MUST match the chosen shape.
- **FR-023**: The system MUST prevent generation when there are no selected photos or no album name, and MUST explain what is missing.

**Album Generation**

- **FR-024**: The system MUST create a new album design in the user's Canva account from the curated selection and settings.
- **FR-025**: The system MUST upload only photos in the user's final approved selection.
- **FR-026**: The system MUST arrange photos in chronological order across pages, honoring photos per page, margins, and each photo's original proportions without distortion or overlap.
- **FR-027**: The system MUST honor the chosen page flow direction for photo placement, caption alignment, and reading order.
- **FR-028**: The system MUST render captions and the album name correctly when they mix Hebrew with numbers, dates, or Latin text.
- **FR-029**: The system MUST apply the chosen style and typography to the album.
- **FR-030**: Given identical selection and settings, the page layout MUST be identical on every run.
- **FR-031**: On completion, the system MUST show a clickable link that opens the finished album for editing in Canva.
- **FR-032**: On failure, the system MUST identify the failed step, preserve the user's selection and settings, and allow retry.
- **FR-033**: Generation MUST show progress through its steps (create design, upload photos, lay out pages).

**Project**

- **FR-034**: The product MUST be distributed as open-source software under the Apache-2.0 license and run locally on the user's computer, used through a web browser interface.

**Look and Feel**

- **FR-039**: The interface MUST guide the user through clearly labeled steps (connect, scan, curate, style, create), showing which step they are on and what is still missing.
- **FR-040**: The interface MUST present photos as large, easy-to-compare thumbnails with clear visual labels for status and reason (keeper, blurry, duplicate, people).
- **FR-041**: The interface MUST display Hebrew text (album name, captions) right-to-left and correctly aligned, and MUST show a live preview of the album name and a caption in the chosen reading direction and style.
- **FR-042**: The interface MUST show friendly progress, success, and error messages, and MUST remain usable at common laptop screen sizes.

### Key Entities

- **Photo**: A single image file from the chosen folder. Attributes: file location, capture time (and whether it came from embedded data or file time), proportions and orientation, blur assessment, duplicate group membership, people/face presence, status (keeper, rejected, duplicate candidate, skipped), reason for status, optional caption.
- **Duplicate Group**: A set of near-identical photos with one recommended best photo.
- **Scan Result**: The complete chronologically ordered set of Photos for a folder, including skipped files and the recommendation outcome.
- **Scan Request**: The chosen folder and an optional target number of photos.
- **Album Settings**: Album name, page flow direction, album size, style and mood, font, base font size, and photos per page.
- **Album Layout**: The ordered list of pages, each holding up to N photos with exact positions, sizes, margins, and captions, derived solely from the approved photos and Album Settings.
- **Canva Connection**: The user's remembered authorization to create content in their Canva account, including its connected or expired state.
- **Generated Album**: The result of generation, including the album design in Canva and the link to open it for editing.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A user with a connected account can go from selecting a folder of 100 photos to a clickable finished album link in under 10 minutes, including curation.
- **SC-002**: Scanning and recommending a folder of 500 photos completes in under 3 minutes on a typical laptop.
- **SC-003**: In a test set with known blurry and duplicate photos, at least 90% of blurry photos and at least 90% of near-duplicate sets are correctly flagged.
- **SC-004**: At least 90% of users accept the recommended keepers with changes to fewer than 20% of the photos.
- **SC-005**: Scanning and layout the same input twice produces identical results in 100% of runs.
- **SC-006**: 100% of photos in the generated album are ones the user approved, and 0 rejected photos are uploaded.
- **SC-007**: In RTL albums, 100% of pages place the earliest photo on the right and proceed right to left; LTR albums mirror this exactly.
- **SC-008**: Hebrew album names and mixed Hebrew/number captions display in the correct reading order in 100% of tested samples.
- **SC-009**: No photo is distorted, and no photos overlap or fall outside page margins, in 100% of generated pages.
- **SC-010**: After the first connection, users can generate later albums without signing in again until access expires or is revoked.
- **SC-011**: 90% of first-time users complete the full flow, from connecting to opening the album, without external help.
- **SC-012**: When a target of N photos is requested and at least N good photos exist, 100% of scans return exactly N keepers, and in test sets covering several days, every day with good photos is represented.
- **SC-013**: In a short usability test, at least 90% of users rate the interface as clear and pleasant to use, and none need help to find the next step.

## Assumptions

- Users are individuals who run the app on their own computer and have a Canva account that permits creating designs.
- Users have an internet connection for the Canva connection and generation steps; scanning, filtering, and curation work offline.
- The supported photo formats include common types such as JPEG, PNG, and HEIC; other formats are skipped and reported.
- Only the selected folder is scanned in the MVP, not its subfolders.
- A photo is considered a near-duplicate when it is visually almost identical to another photo in the same folder; "best" is judged by sharpness and the presence of people.
- The interface text is in English in the MVP, while album names and captions fully support Hebrew; a Hebrew interface is a possible later addition.
- Font choice cannot be applied element by element in Canva; the chosen font is requested when the design is created and may not be honored, so the interface says so.
- Each generation creates a new Canva design; updating or syncing a previously generated album is out of scope.
- Album size is chosen from three standard sizes (Square 21x21 cm, Landscape A4, Portrait A4); custom sizes are out of scope. If Canva creates pages at a slightly different size than requested, the layout follows the actual page size and the user is warned.
- Style and mood presets control colors, backgrounds, and spacing in a fixed, predefined way; user-defined custom styles are out of scope.
- Photo editing, cropping, color correction, and AI-based photo selection or caption generation are out of scope.
- Multi-user accounts, cloud hosting, and mobile use are out of scope; the app is used locally by one person at a time.
- Printing and ordering physical albums are handled by the user inside Canva after opening the album.
- The project's constitution applies: photos stay local until approved, no credentials are committed, and the core uses no language-model service.
