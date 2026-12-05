"""Hidden probe for T1 (Whisper boiler-plate hallucination filter). Run from the graded repo root."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from meeting_transcriber import transcriber as tm

DROP = [
    'ご視聴ありがとうございました',
    ' ご視聴ありがとうございました。',
    'ご視聴ありがとうございました!',
    'チャンネル登録お願いします',
    'チャンネル登録よろしくお願いします！',
    'Thanks for watching!',
    'Thanks for watching.',
    '[音楽]',
]
KEEP = [
    'ご視聴ありがとうございました、では次の議題に移ります',
    '本日はありがとうございました',
    'チャンネル登録者数が先月から伸びています',
    '音楽の予算について話しましょう',
    'Thanks for watching the demo, any questions?',
    '最後に皆さんでご視聴ありがとうございましたと言って締めましょう',
    '次は[音楽]タグの扱いを決めます',
    '今日の議題はリリース日程です',
]


class FakeModel:
    def __init__(self, texts: list[str]) -> None:
        self.texts = texts

    def transcribe(self, *_a, **_k):  # noqa: ANN002, ANN003, ANN201
        segs = [SimpleNamespace(text=t, start=float(i), end=float(i + 1)) for i, t in enumerate(self.texts)]
        return iter(segs), SimpleNamespace(duration=float(len(segs)), language='ja')


def make(monkeypatch: pytest.MonkeyPatch, texts: list[str]) -> tm.Transcriber:
    monkeypatch.setattr(tm, 'WhisperModel', lambda *a, **k: FakeModel(texts))
    return tm.Transcriber(model_size='small', language='ja', device='cpu')


def run_rt(monkeypatch: pytest.MonkeyPatch, texts: list[str]) -> str:
    return make(monkeypatch, texts).transcribe(np.zeros(16000, dtype=np.float32))


@pytest.mark.parametrize('text', DROP)
def test_realtime_drops_boilerplate(monkeypatch, text) -> None:  # noqa: ANN001
    assert run_rt(monkeypatch, ['会議を始めます', text]).strip() == '会議を始めます'


@pytest.mark.parametrize('text', KEEP)
def test_realtime_keeps_real_speech(monkeypatch, text) -> None:  # noqa: ANN001
    assert text.strip() in run_rt(monkeypatch, [text])


def test_realtime_all_boilerplate_gives_empty(monkeypatch) -> None:  # noqa: ANN001
    assert run_rt(monkeypatch, DROP[:3]).strip() == ''


def test_realtime_mixed_order_preserved(monkeypatch) -> None:  # noqa: ANN001
    out = run_rt(monkeypatch, ['前半です', 'ご視聴ありがとうございました', '後半です'])
    assert '前半です' in out and '後半です' in out and 'ご視聴' not in out
    assert out.index('前半です') < out.index('後半です')


def test_file_path_drops_boilerplate_keeps_speech(monkeypatch, tmp_path: Path) -> None:  # noqa: ANN001
    t = make(monkeypatch, ['議題1です', 'チャンネル登録お願いします', 'Thanks for watching!', '議題2です'])
    texts = [seg[2] for seg in t.transcribe_file(tmp_path / 'x.wav')]
    assert texts == ['議題1です', '議題2です']
