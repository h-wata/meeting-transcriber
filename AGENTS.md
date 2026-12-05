# meeting-transcriber

- Setup: `uv sync`. Tests never touch audio devices; only live mic mode needs the system lib `libportaudio2`.
- Done means: `uv run pytest && uv run ruff check src tests && uv run ruff format --check src tests` (CI runs exactly this).
- Invariants live in `tests/`; each test docstring says which decision it guards. If one blocks you, read the docstring before changing it.
- User-facing strings, logs and comments are Japanese; keep new ones Japanese.
