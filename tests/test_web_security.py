"""Web UI security & session flow (formerly spec.md §3.8, ADR-0003, commit e6eb327).

- Host header allow-list (DNS rebinding) -> 421
- Origin check on every non-GET/HEAD/OPTIONS request (CSRF) -> 403
- WebSocket checks Origin + Host before accept
- Optional Basic auth (only when web_password is set)
- /api/save filename sanitisation (path traversal)
- reset clears state and rotates backend session ids; server keeps running
"""

from __future__ import annotations

import base64
import threading
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from meeting_transcriber.backends.claude_cli import ClaudeCLIBackend
from meeting_transcriber.config import Config
from meeting_transcriber.server import WebUIServer

BASE = 'http://127.0.0.1:8765'
GOOD_ORIGIN = {'origin': BASE}


def make_server(tmp_path: Path, **cfg) -> WebUIServer:  # noqa: ANN003
    updater = MagicMock()
    updater.output_dir = tmp_path
    updater.filename_format = 'meeting_%Y%m%d_%H%M%S'
    updater.current_minutes = ''
    updater.get_current_minutes.return_value = ''
    return WebUIServer(
        config=Config(**cfg),
        recorder=MagicMock(),
        transcriber=MagicMock(),
        updater=updater,
        transcripts=[],
        lock=threading.Lock(),
        open_browser=False,
    )


@pytest.fixture
def server(tmp_path: Path) -> WebUIServer:
    s = make_server(tmp_path)
    s._broadcast = lambda *_a, **_k: None  # noqa: SLF001
    return s


@pytest.fixture
def client(server: WebUIServer) -> TestClient:
    return TestClient(server.app, base_url=BASE)


def test_foreign_host_rejected(server: WebUIServer) -> None:
    c = TestClient(server.app, base_url='http://evil.example:8765')
    assert c.get('/').status_code == 421


def test_index_served_on_loopback(client: TestClient) -> None:
    assert client.get('/').status_code == 200


@pytest.mark.parametrize('path', ['/api/update', '/api/save', '/api/pause', '/api/reset', '/api/discard', '/api/quit'])
@pytest.mark.parametrize('headers', [{}, {'origin': 'http://evil.example'}])
def test_state_changing_requests_require_same_origin(client: TestClient, path: str, headers: dict) -> None:
    assert client.post(path, headers=headers).status_code == 403


@pytest.mark.parametrize('origin', [None, 'http://evil.example'])
def test_websocket_rejects_foreign_origin(client: TestClient, origin: str | None) -> None:
    headers = {'origin': origin} if origin else {}
    with pytest.raises(WebSocketDisconnect), client.websocket_connect('/ws', headers=headers) as ws:
        ws.receive_json()


def test_websocket_rejects_foreign_host(client: TestClient) -> None:
    with pytest.raises(WebSocketDisconnect), client.websocket_connect('/ws', headers=GOOD_ORIGIN) as ws:
        ws.receive_json()  # TestClient sends Host: testserver


def test_websocket_accepts_same_origin(server: WebUIServer, client: TestClient) -> None:
    server._build_status = dict  # noqa: SLF001
    with client.websocket_connect('/ws', headers={**GOOD_ORIGIN, 'host': '127.0.0.1:8765'}) as ws:
        assert ws.receive_json()['type'] == 'init'


def test_basic_auth_when_password_set(tmp_path: Path) -> None:
    c = TestClient(make_server(tmp_path, web_password='pw').app, base_url=BASE)
    assert c.get('/').status_code == 401
    token = base64.b64encode(b'user:pw').decode()
    r = c.get('/', headers={'authorization': f'Basic {token}'})
    assert r.status_code == 200
    assert 'mt_auth' in r.cookies
    assert c.get('/').status_code == 200  # cookie keeps the session


def test_no_auth_by_default(client: TestClient) -> None:
    assert client.get('/').status_code == 200


@pytest.mark.parametrize('bad', ['../evil', 'a/b', 'a\\b', '..', 'x' * 129, 'a;rm'])
def test_save_rejects_unsafe_filenames(server: WebUIServer, client: TestClient, tmp_path: Path, bad: str) -> None:
    server.transcripts.append('line')
    out = tmp_path / 'custom'
    client.post('/api/save', json={'filename': bad, 'output_dir': str(out)}, headers=GOOD_ORIGIN)
    written = list(out.rglob('*')) if out.exists() else []
    assert not written
    assert not (tmp_path / 'evil.txt').exists()


def test_save_accepts_japanese_filename(server: WebUIServer, client: TestClient, tmp_path: Path) -> None:
    server.transcripts.append('line')
    client.post('/api/save', json={'filename': '定例_2024-12', 'output_dir': str(tmp_path)}, headers=GOOD_ORIGIN)
    assert (tmp_path / '定例_2024-12.txt').read_text(encoding='utf-8') == 'line'


def test_reset_clears_state_and_rotates_session(server: WebUIServer) -> None:
    backend = ClaudeCLIBackend(session_id='old')
    server.updater.generator.backend = backend
    server.transcripts.append('line')
    server._chat_history = [{'role': 'user', 'message': 'q'}]  # noqa: SLF001
    server._do_reset(save=True)  # noqa: SLF001
    assert server.transcripts == []
    assert server._chat_history == []  # noqa: SLF001
    assert backend.session_id not in (None, 'old')
    server.recorder.stop.assert_called_once()
    server.updater.save.assert_called_once()
