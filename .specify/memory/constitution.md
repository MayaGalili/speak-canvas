<!--
Sync Impact Report
- Version change: (unversioned template) → 1.0.0
- Modified principles: none renamed (initial adoption; all five template slots filled)
- Added sections: Core Principles I–V, Technical Constraints, Development Workflow & Quality Gates,
  Governance
- Removed sections: none
- Deferred TODOs: none
-->

# SpeakCanvas Constitution

## Core Principles

### I. Local-First & Privacy-First
Photos MUST remain on the user's machine during scanning, quality filtering, deduplication, and
face detection. Only photos the user has explicitly approved MAY be uploaded to Canva. Secrets and
tokens (including `.env` and `.canva_mcp_tokens.json`) MUST NEVER be committed, logged, read by
tooling, or indexed.

Rationale: Personal photo libraries are sensitive; users must stay in control of what leaves
their device.

### II. Zero-Token Deterministic Core
Image analysis (EXIF timestamps, Laplacian blur detection, perceptual hashing for duplicates, face
detection) and page layout calculations MUST be 100% deterministic Python code and MUST NOT call
any LLM API or consume LLM tokens. Given identical inputs and configuration, the core MUST produce
identical outputs.

Rationale: Determinism makes results testable and reproducible, and keeps the core free to run
and private.

### III. Unified Canva MCP Architecture
All Canva interactions MUST go through the official Canva Remote MCP server
(`https://mcp.canva.com/mcp`) using the `mcp` SDK, authenticated via OAuth2 with
`OAuthClientProvider` and `httpx2.AsyncClient` (passed to `streamable_http_client(http_client=...)`).
A separate Canva Connect REST client MUST NOT be created, and users MUST NOT be required to register
their own Canva REST developer app.

Rationale: A single integration path keeps setup simple for users and the code easy to maintain.

### IV. Hebrew RTL & Bilingual Excellence
The system MUST fully support Hebrew album names, RTL and LTR page flow direction, and Hebrew
fonts. Mixed Hebrew/numeric captions MUST use Unicode directional markers where needed so that
dates and numbers render correctly. Features that produce text or page flow MUST be verified with
both Hebrew and English input.

Rationale: Hebrew is a first-class language of the product, not an afterthought.

### V. Codebase Standards
The project MUST use Python 3.12+, managed exclusively with `uv` (`uv add`, `uv run`; never raw
`pip`). Code MUST live in a modular layout under `src/speak_canvas/` and carry strict type hints.
Behavior MUST be covered by `pytest` unit tests. All code, docstrings, comments, identifiers, and
console/log messages MUST be written strictly in English.

Rationale: Consistent tooling and language keep the codebase maintainable and contributor-friendly.

## Technical Constraints

- Face detection, blur scoring, hashing, and layout code MUST run offline with no network access.
- The only permitted outbound network destination for application features is the Canva Remote MCP
  server, and only for user-approved photos and design operations.
- Token storage MUST use a local, git-ignored file; secret files MUST be listed in `.gitignore`.
- Hebrew/RTL handling MUST be implemented in testable, pure functions where feasible.

## Development Workflow & Quality Gates

- Every change MUST pass `uv run pytest` before merge.
- Type checking MUST pass with strict settings before merge.
- Reviews MUST verify compliance with Principles I–V; any LLM call in the core, any non-MCP Canva
  client, or any secret exposure is a blocking defect.
- New image-analysis or layout logic MUST include deterministic unit tests; text-producing features
  MUST include Hebrew test cases.

## Governance

This constitution supersedes other practices. Amendments MUST be documented in a pull request that
updates this file, states the rationale, and includes a migration plan for affected code. Versioning
follows semantic versioning: MAJOR for backward-incompatible principle removals or redefinitions,
MINOR for added principles or materially expanded guidance, PATCH for clarifications and wording.
All pull requests and reviews MUST verify compliance, and any deviation MUST be justified in writing.
Runtime development guidance lives in `CLAUDE.md`.

**Version**: 1.0.0 | **Ratified**: 2026-12-06 | **Last Amended**: 2026-12-06
