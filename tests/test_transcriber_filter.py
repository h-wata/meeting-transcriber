"""Whisper boiler-plate hallucination filter (commit 1a715ea)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from meeting_transcriber import transcriber as tm
from meeting_transcriber.transcriber import _looks_like_hallucination


@pytest.mark.parametrize(
    'text',
    [
        'ご視聴ありがとうございました',
        '  ご視聴ありがとうございました。',
        'ご清聴ありがとうございました!',
        '最後までご視聴いただきありがとうございました',
        'チャンネル登録よろしくお願いします',
        '高評価とチャンネル登録お願いします',
        '[音楽]',
        'Thanks for watching!',
        'Please subscribe.',
        # Whisper often loops the same phrase inside one segment
        'ご視聴ありがとうございました ご視聴ありがとうございました',
        'ご視聴ありがとうございました。チャンネル登録お願いします',
    ],
)
def test_boilerplate_is_dropped(text: str) -> None:
    assert _looks_like_hallucination(text)


@pytest.mark.parametrize(
    'text',
    [
        '',
        'ご視聴ありがとうございました、では次の議題に移ります',
        '本日はご参加ありがとうございました',
        'チャンネル登録者数の推移を確認しましょう',
        '音楽の著作権について議論します',
        'Thanks for watching the demo, any questions?',
        # short real utterances that an over-broad list would eat
        'いいね！',
        'いいね、それで行こう',
        'フォロー',
        'Thank you.',
        'お疲れ様でした',
    ],
)
def test_real_speech_is_kept(text: str) -> None:
    assert not _looks_like_hallucination(text)


def test_file_progress_reported_for_dropped_segments(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Dropping a segment must not make the progress bar skip ahead or stall."""
    segs = [SimpleNamespace(text=t, start=float(i), end=float(i + 1)) for i, t in enumerate(['議題です', '[音楽]'])]
    model = SimpleNamespace(transcribe=lambda *a, **k: (iter(segs), SimpleNamespace(duration=2.0)))
    monkeypatch.setattr(tm, 'WhisperModel', lambda *a, **k: model)
    calls: list[float] = []
    out = list(tm.Transcriber(device='cpu').transcribe_file(tmp_path / 'x.wav', lambda s, _d: calls.append(s)))
    assert [o[2] for o in out] == ['議題です']
    assert calls == [0.0, 1.0]
