"""ClaudeCLIBackend contract (formerly ADR-0001, spec.md §3.10/§3.11).

- ANTHROPIC_API_KEY is stripped so `claude -p` bills the Max-plan/OAuth path, never the API key
- `--bare` is never passed (it disables OAuth/keychain auth)
- JSON output: total_cost_usd accumulates; non-JSON falls back to raw text
- session errors mark the session dead and retry once with a fresh UUID
"""

from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace

import pytest

from meeting_transcriber.backends.claude_cli import ClaudeCLIBackend


class FakeRun:
    def __init__(self, *responses: SimpleNamespace) -> None:
        self.responses = list(responses)
        self.calls: list[dict] = []

    def __call__(self, cmd, **kwargs):  # noqa: ANN001, ANN204
        self.calls.append({'cmd': cmd, **kwargs})
        return self.responses.pop(0)


def ok(result: str = 'minutes', cost: float = 0.01) -> SimpleNamespace:
    return SimpleNamespace(returncode=0, stdout=json.dumps({'result': result, 'total_cost_usd': cost}), stderr='')


@pytest.fixture
def fake_run(monkeypatch: pytest.MonkeyPatch) -> FakeRun:
    fr = FakeRun(ok(), ok(), ok())
    monkeypatch.setattr(subprocess, 'run', fr)
    return fr


def test_api_key_is_stripped_and_no_bare(fake_run, monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'sk-ant-should-not-leak')
    ClaudeCLIBackend().generate('p')
    call = fake_run.calls[0]
    assert 'ANTHROPIC_API_KEY' not in call['env']
    assert '--bare' not in call['cmd']
    assert call['cmd'][:2] == ['claude', '-p']
    assert call['cmd'][call['cmd'].index('--output-format') + 1] == 'json'


def test_session_id_and_model_flags(fake_run) -> None:  # noqa: ANN001
    ClaudeCLIBackend(session_id='abc', model='opus').generate('p')
    cmd = fake_run.calls[0]['cmd']
    assert cmd[cmd.index('--session-id') + 1] == 'abc'
    assert cmd[cmd.index('--model') + 1] == 'opus'


def test_cost_accumulates(fake_run) -> None:  # noqa: ANN001
    b = ClaudeCLIBackend()
    assert b.generate('p') == 'minutes'
    b.generate('p')
    assert b.last_cost_usd == pytest.approx(0.01)
    assert b.cumulative_cost_usd == pytest.approx(0.02)


def test_non_json_falls_back_to_raw_text(monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(subprocess, 'run', FakeRun(SimpleNamespace(returncode=0, stdout=' plain \n', stderr='')))
    assert ClaudeCLIBackend().generate('p') == 'plain'


def test_session_error_retries_once_with_new_uuid(monkeypatch) -> None:  # noqa: ANN001
    fr = FakeRun(SimpleNamespace(returncode=1, stdout='', stderr='Session ID abc is already in use'), ok('second'))
    monkeypatch.setattr(subprocess, 'run', fr)
    b = ClaudeCLIBackend(session_id='abc')
    assert b.generate('p') == 'second'
    assert len(fr.calls) == 2
    assert b.session_id != 'abc'
    assert b.has_persistent_context


def test_non_session_error_is_raised(monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(subprocess, 'run', FakeRun(SimpleNamespace(returncode=2, stdout='', stderr='boom')))
    with pytest.raises(RuntimeError, match='boom'):
        ClaudeCLIBackend(session_id='abc').generate('p')


def test_base_backend_defaults() -> None:
    b = ClaudeCLIBackend()
    assert not b.has_persistent_context
    assert b.cumulative_cost_usd == 0.0
