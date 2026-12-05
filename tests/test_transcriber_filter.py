"""Whisper boiler-plate hallucination filter (commit 1a715ea)."""

from __future__ import annotations

import pytest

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
    ],
)
def test_real_speech_is_kept(text: str) -> None:
    assert not _looks_like_hallucination(text)
