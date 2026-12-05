"""Backend selection invariants (formerly spec.md §3.3.1/§3.3.7, ADR-0001).

- auto order: local OpenAI-compat -> claude-agent -> claude-cli -> api
- a cloud OpenAI-compat endpoint is never chosen by auto (no silent paid fallback)
- 'local' / 'local_llm' are deprecated aliases of 'openai_compat'
"""

from __future__ import annotations

import pytest

from meeting_transcriber.backends import factory
from meeting_transcriber.backends.api import AnthropicAPIBackend
from meeting_transcriber.backends.claude_agent import ClaudeAgentBackend
from meeting_transcriber.backends.claude_cli import ClaudeCLIBackend
from meeting_transcriber.backends.openai_compat import OpenAICompatBackend
from meeting_transcriber.config import Config, LocalLLMConfig


@pytest.fixture
def availability(monkeypatch: pytest.MonkeyPatch) -> dict:
    state = {'local': False, 'agent': False, 'cli': False}
    monkeypatch.setattr(OpenAICompatBackend, 'check_available', staticmethod(lambda *a, **k: state['local']))
    monkeypatch.setattr(ClaudeAgentBackend, 'check_available', staticmethod(lambda: state['agent']))
    monkeypatch.setattr(ClaudeCLIBackend, 'check_available', staticmethod(lambda: state['cli']))
    monkeypatch.delenv('ANTHROPIC_API_KEY', raising=False)
    monkeypatch.setattr(AnthropicAPIBackend, '__init__', lambda self: None)
    monkeypatch.setattr(ClaudeAgentBackend, '__init__', lambda self: None)
    return state


@pytest.mark.parametrize(
    ('local', 'agent', 'cli', 'api_key', 'expected'),
    [
        (True, True, True, True, OpenAICompatBackend),
        (False, True, True, True, ClaudeAgentBackend),
        (False, False, True, True, ClaudeCLIBackend),
        (False, False, False, True, AnthropicAPIBackend),
    ],
)
def test_auto_priority(availability, monkeypatch, local, agent, cli, api_key, expected) -> None:  # noqa: ANN001
    availability.update(local=local, agent=agent, cli=cli)
    if api_key:
        monkeypatch.setenv('ANTHROPIC_API_KEY', 'x')
    assert isinstance(factory.get_backend(Config(backend='auto')), expected)


def test_auto_without_any_backend_raises(availability) -> None:  # noqa: ANN001
    with pytest.raises(RuntimeError):
        factory.get_backend(Config(backend='auto'))


def test_auto_never_selects_cloud_openai_compat(availability, monkeypatch) -> None:  # noqa: ANN001
    availability.update(local=True, cli=True)
    monkeypatch.setenv('GROQ_API_KEY', 'k')
    cloud = LocalLLMConfig(base_url='https://api.groq.com/openai/v1', api_key_env='GROQ_API_KEY')
    cfg = Config(backend='auto', local_llm=cloud)
    assert isinstance(factory.get_backend(cfg), ClaudeCLIBackend)


def test_cloud_openai_compat_requires_key(availability, monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.delenv('GROQ_API_KEY', raising=False)
    cfg = Config(backend='openai_compat', local_llm=LocalLLMConfig(api_key_env='GROQ_API_KEY'))
    with pytest.raises(RuntimeError, match='GROQ_API_KEY'):
        factory.get_backend(cfg)


@pytest.mark.parametrize('alias', ['local', 'local_llm'])
def test_local_alias_is_deprecated(availability, alias) -> None:  # noqa: ANN001
    availability['local'] = True
    with pytest.warns(DeprecationWarning):
        assert isinstance(factory.get_backend(Config(backend=alias)), OpenAICompatBackend)


def test_session_id_and_model_reach_claude_cli(availability) -> None:  # noqa: ANN001
    availability['cli'] = True
    b = factory.get_backend(Config(backend='claude-cli', claude_cli_model='opus'), session_id='sid')
    assert b.session_id == 'sid'
    assert b.model == 'opus'
