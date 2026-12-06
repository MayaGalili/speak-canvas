# SpeakCanvas Project Rules

- **Language Policy:** All Python code, docstrings, comments, variable names, and console/log messages MUST be written strictly in English.
- **Package Manager:** Always use `uv` (`uv add`, `uv run`) for dependency management and execution. Never use raw `pip`.
- **Architecture:** Zero-LLM-token core. Local photo filtering, sorting, and layout calculation must run deterministically in Python without LLM API calls.
- **Canva Integration:** Use ONLY Canva Remote MCP (`https://mcp.canva.com/mcp`) via `mcp` SDK (`httpx2.AsyncClient` + `streamable_http_client(http_client=...)`). Do NOT create a separate Canva Connect REST API client.
- **Security & Privacy:** Never read, log, or commit `.env` or `.canva_mcp_tokens.json`.