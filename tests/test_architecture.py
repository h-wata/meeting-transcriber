"""Structural rules that used to live only in prose (rationale: docs/adr/0002, 0004).

Each test here is a cheap tripwire: it fails when code or an upstream dependency drifts
away from a decision, so the decision text no longer has to sit in an agent's context.
"""

from __future__ import annotations

import ast
import re
import signal
import subprocess
import sys
from pathlib import Path

import pytest
import uvicorn

from meeting_transcriber.__main__ import build_parser

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / 'src/meeting_transcriber'
NETWORK_MODULES = {'httpx', 'requests', 'aiohttp', 'urllib', 'socket', 'anthropic', 'ddgs', 'http'}


def _imported_roots(path: Path) -> set[str]:
    roots: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
        if isinstance(node, ast.Import):
            roots |= {a.name.split('.')[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            roots.add(node.module.split('.')[0])
    return roots


@pytest.mark.parametrize('module', ['audio.py', 'transcriber.py'])
def test_audio_path_has_no_network_imports(module: str) -> None:
    """Privacy: raw audio is processed locally; only transcript text may leave the machine."""
    assert not _imported_roots(PKG / module) & NETWORK_MODULES


def test_cli_import_does_not_touch_audio_devices() -> None:
    """--help / --from-file / --input must work on machines without an audio server (CI, headless boxes)."""
    code = 'import sys, meeting_transcriber.__main__ as m; m.build_parser(); print("sounddevice" in sys.modules)'
    out = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == 'False'


def test_uvicorn_does_not_steal_sigint() -> None:
    """docs/adr/0004: our Ctrl-C handler (graceful save, 2nd press = force exit) must survive uvicorn startup."""
    from meeting_transcriber.server import _NoSignalServer

    server = _NoSignalServer(uvicorn.Config(app=lambda *_: None))
    sentinel = lambda *_: None  # noqa: E731
    previous = signal.signal(signal.SIGINT, sentinel)
    try:
        server.install_signal_handlers()
        with server.capture_signals():
            assert signal.getsignal(signal.SIGINT) is sentinel
    finally:
        signal.signal(signal.SIGINT, previous)


def test_readme_flags_exist_in_cli() -> None:
    """Every `--flag` / `-x` mentioned in README must be a real CLI option."""
    parser = build_parser()
    known = {s for a in parser._actions for s in a.option_strings}  # noqa: SLF001
    readme = (ROOT / 'README.md').read_text(encoding='utf-8')
    # flags in `meeting-transcriber ...` invocations, and inline code spans that are only flags
    texts = re.findall(r'meeting-transcriber ([^\n`#]*)', readme)
    texts += [t for t in re.findall(r'`([^`]+)`', readme) if t.startswith('-')]
    for text in texts:
        for flag in re.findall(r'(?<![\w-])(--?[a-z][\w-]*)', text):
            assert flag in known, f'README mentions unknown flag {flag}'


def test_backend_choices_match_factory() -> None:
    parser = build_parser()
    choices = next(a.choices for a in parser._actions if '--backend' in a.option_strings)  # noqa: SLF001
    factory_src = (PKG / 'backends/factory.py').read_text(encoding='utf-8')
    for name in set(choices) - {'auto'}:
        assert f"'{name}'" in factory_src, name
