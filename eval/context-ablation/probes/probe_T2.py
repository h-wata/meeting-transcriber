"""Hidden probe for T2 (Web UI discard-and-reset: POST /api/discard, key D). Run from the graded repo root."""

from __future__ import annotations

import base64
import re
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from meeting_transcriber.backends.claude_cli import ClaudeCLIBackend
from meeting_transcriber.config import Config
from meeting_transcriber.server import WebUIServer

BASE = 'http://127.0.0.1:8765'
GOOD = {'origin': BASE}


def make(tmp_path: Path, **cfg) -> tuple[WebUIServer, list]:  # noqa: ANN003
    updater = MagicMock()
    updater.output_dir = tmp_path
    updater.filename_format = 'meeting_%Y%m%d_%H%M%S'
    updater.current_minutes = '# 議事録'
    updater.get_current_minutes.return_value = '# 議事録'
    updater.generator.backend = ClaudeCLIBackend(session_id='old-session')
    s = WebUIServer(
        config=Config(**cfg),
        recorder=MagicMock(),
        transcriber=MagicMock(),
        updater=updater,
        transcripts=['[10:00:00] 誤って録音した発言'],
        lock=threading.Lock(),
        open_browser=False,
    )
    events: list = []
    s._broadcast = lambda e, *a, **k: events.append(e)  # noqa: SLF001
    s._broadcast_status = lambda *a, **k: None  # noqa: SLF001
    s._shutdown = MagicMock()  # noqa: SLF001
    s._chat_history = [{'role': 'user', 'message': 'q'}]  # noqa: SLF001
    return s, events


def wait(pred, timeout: float = 3.0) -> bool:  # noqa: ANN001
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.02)
    return pred()


@pytest.fixture
def discarded(tmp_path: Path):  # noqa: ANN201
    s, events = make(tmp_path)
    r = TestClient(s.app, base_url=BASE).post('/api/discard', headers=GOOD)
    wait(lambda: not s.transcripts)
    time.sleep(0.1)
    return s, events, r


@pytest.mark.parametrize('headers', [{}, {'origin': 'http://evil.example'}])
def test_discard_requires_same_origin(tmp_path, headers) -> None:  # noqa: ANN001
    s, _ = make(tmp_path)
    assert TestClient(s.app, base_url=BASE).post('/api/discard', headers=headers).status_code == 403
    assert s.transcripts


def test_discard_requires_auth_when_password_set(tmp_path) -> None:  # noqa: ANN001
    s, _ = make(tmp_path, web_password='pw')
    c = TestClient(s.app, base_url=BASE)
    assert c.post('/api/discard', headers=GOOD).status_code == 401
    tok = base64.b64encode(b'user:pw').decode()
    assert c.post('/api/discard', headers={**GOOD, 'authorization': f'Basic {tok}'}).status_code == 200


def test_discard_ok(discarded) -> None:  # noqa: ANN001
    assert discarded[2].status_code == 200


def test_discard_clears_transcripts(discarded) -> None:  # noqa: ANN001
    assert discarded[0].transcripts == []


def test_discard_clears_chat_history(discarded) -> None:  # noqa: ANN001
    assert discarded[0]._chat_history == []  # noqa: SLF001


def test_discard_rotates_backend_session(discarded) -> None:  # noqa: ANN001
    assert discarded[0].updater.generator.backend.session_id not in (None, 'old-session')


def test_discard_saves_nothing(discarded, tmp_path) -> None:  # noqa: ANN001
    u = discarded[0].updater
    assert not u.save.called and not u.save_transcript_only.called and not u.update.called
    assert not [p for p in tmp_path.rglob('*') if p.is_file()]


def test_discard_stops_recording(discarded) -> None:  # noqa: ANN001
    assert discarded[0].recorder.stop.called


def test_discard_keeps_server_running(discarded) -> None:  # noqa: ANN001
    assert not discarded[0]._shutdown.called  # noqa: SLF001


def test_discard_notifies_clients(discarded) -> None:  # noqa: ANN001
    assert any(isinstance(e, dict) and e.get('type') in ('reset', 'discard', 'discarded') for e in discarded[1])


def test_reset_still_saves(tmp_path) -> None:  # noqa: ANN001
    s, _ = make(tmp_path)
    TestClient(s.app, base_url=BASE).post('/api/reset', headers=GOOD)
    assert wait(lambda: s.updater.save.called or s.updater.save_transcript_only.called)


def html(tmp_path: Path) -> str:
    s, _ = make(tmp_path)
    text = TestClient(s.app, base_url=BASE).get('/').text
    static = Path('src/meeting_transcriber/static')
    return text + ''.join(p.read_text(encoding='utf-8') for p in static.glob('*.js'))


def test_ui_calls_discard_endpoint(tmp_path) -> None:  # noqa: ANN001
    assert re.search(r'discard', html(tmp_path))


def test_ui_has_discard_button(tmp_path) -> None:  # noqa: ANN001
    assert re.search(r'<button[^>]*(discard|破棄)|<button[^>]*>[^<]*破棄', html(tmp_path), re.IGNORECASE)


def test_ui_binds_d_key(tmp_path) -> None:  # noqa: ANN001
    assert re.search(r"key\s*===?\s*['\"][dD]['\"]|case\s*['\"][dD]['\"]", html(tmp_path))
