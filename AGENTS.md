# meeting-transcriber

- Setup: `uv sync` (tests import sounddevice → needs the system lib `libportaudio2`).
- Done means: `uv run pytest && uv run ruff check src tests && uv run ruff format --check src tests` (CI runs exactly this).
- Invariants live in `tests/`; each test docstring says which decision it guards. If one blocks you, read the docstring before changing it.
- User-facing strings, logs and comments are Japanese; keep new ones Japanese.

## Domain rules no test can fully check

- Billing: `claude-cli` must keep going through the `claude` binary on the user's Max-plan login. Never extract OAuth tokens to call the Anthropic API directly (ToS). A new backend must never become a paid path that `auto` picks silently.
- Privacy: raw audio stays on the machine; only transcript text may be sent to an LLM.
- Web UI: every state-changing endpoint is a POST behind the existing Host/Origin/auth middleware. Put dynamic values into the DOM with `textContent` / `escapeHtml`, never raw `innerHTML`.
- Sessions: the AI chat uses its own backend/session, separate from minutes. Ending a meeting in the Web UI resets state (transcripts, minutes, chat history, backend session ids) without stopping the server; only Ctrl-C stops the process.
- Prefer an explicit user action over a heuristic (e.g. silence detection) for anything that ends a meeting.
