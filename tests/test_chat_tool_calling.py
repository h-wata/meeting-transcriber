"""AI chat via OpenAI-compatible tool calling (rationale: docs/adr/0002).

- exactly one system message is sent (vLLM/Qwen reject several -> HTTP 400)
- the minutes system_prompt never leaks into the chat path
- reasoning_content is never returned to the user
- tool_calls are executed and fed back as role=tool messages
"""

from __future__ import annotations

import json
import threading
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from meeting_transcriber import tools
from meeting_transcriber.backends.openai_compat import OpenAICompatBackend
from meeting_transcriber.config import Config, LocalLLMConfig
from meeting_transcriber.server import WebUIServer

MINUTES_PROMPT = 'あなたは日本語の議事録作成の専門家です。'


class FakeClient:
    def __init__(self, *messages: dict) -> None:
        self.messages = list(messages)
        self.payloads: list[dict] = []

    def post(self, _path: str, json: dict) -> SimpleNamespace:  # noqa: A002
        self.payloads.append(json)
        body = {'choices': [{'message': self.messages.pop(0), 'finish_reason': 'stop'}]}
        return SimpleNamespace(status_code=200, json=lambda: body)


def make_backend(*messages: dict) -> tuple[OpenAICompatBackend, FakeClient]:
    b = OpenAICompatBackend(LocalLLMConfig(model='m', system_prompt=MINUTES_PROMPT))
    fc = FakeClient(*messages)
    b._client = fc  # noqa: SLF001
    return b, fc


def roles(payload: dict) -> list[str]:
    return [m['role'] for m in payload['messages']]


def test_single_system_message_and_no_reasoning_leak() -> None:
    b, fc = make_backend({'content': '答え', 'reasoning_content': 'SECRET THOUGHTS'})
    out = b.chat_with_tools([{'role': 'system', 'content': 'chat'}, {'role': 'user', 'content': 'q'}], tools=[])
    assert out == '答え'
    assert roles(fc.payloads[0]).count('system') == 1
    assert MINUTES_PROMPT not in json.dumps(fc.payloads[0], ensure_ascii=False)


def test_tool_calls_are_executed_and_fed_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(tools.TOOL_DISPATCH, 'web_search', lambda **kw: f'results for {kw["query"]}')
    call = {'id': 't1', 'type': 'function', 'function': {'name': 'web_search', 'arguments': '{"query": "whisper"}'}}
    b, fc = make_backend({'content': '', 'tool_calls': [call]}, {'content': 'done'})
    assert b.chat_with_tools([{'role': 'user', 'content': 'q'}], tools=tools.TOOL_DEFINITIONS) == 'done'
    second = fc.payloads[1]['messages']
    assert second[-1] == {'role': 'tool', 'tool_call_id': 't1', 'content': 'results for whisper'}


def test_unknown_tool_does_not_raise() -> None:
    assert isinstance(tools.execute_tool_call('nope', '{}'), str)
    assert isinstance(tools.execute_tool_call('web_search', 'not json'), str)


def test_server_chat_builds_one_system_message_with_history() -> None:
    server = WebUIServer(
        Config(local_llm=LocalLLMConfig(system_prompt=MINUTES_PROMPT)),
        MagicMock(),
        MagicMock(),
        MagicMock(),
        [],
        threading.Lock(),
        open_browser=False,
    )
    backend = MagicMock(spec=OpenAICompatBackend)
    backend.chat_with_tools.return_value = 'ok'
    server._chat_backend = backend  # noqa: SLF001
    server._chat_history = [  # noqa: SLF001
        {'role': 'user', 'message': 'ボーナスの相場は？'},
        {'role': 'assistant', 'message': '約2ヶ月分です'},
        {'role': 'user', 'message': '2025年は？'},
    ]
    server._log = lambda *_a, **_k: None  # noqa: SLF001
    server._invoke_chat_with_history('2025年は？', '', [])  # noqa: SLF001
    call = backend.chat_with_tools.call_args
    sent = call.kwargs.get('messages') or call.args[0]
    assert [m['role'] for m in sent] == ['system', 'user', 'assistant', 'user']
    assert MINUTES_PROMPT not in sent[0]['content']
