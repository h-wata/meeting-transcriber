"""Minutes update / output layout / templates (formerly spec.md §3.4, §3.7, §7.2)."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

import pytest

from meeting_transcriber.backends.base import Backend
from meeting_transcriber.config import TranscriptEntry
from meeting_transcriber.minutes import MinutesGenerator, MinutesUpdater
from meeting_transcriber.templates import BUILTIN_TEMPLATES, TemplateManager

START = datetime(2024, 12, 19, 14, 30, 52)


class RecordingBackend(Backend):
    def __init__(self) -> None:
        self.prompts: list[str] = []

    def generate(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return f'# 議事録 v{len(self.prompts)}\n\n## 決定事項\n- x\n'

    @staticmethod
    def check_available() -> bool:
        return True


def entries(texts: list[str], offset: int = 0) -> list[TranscriptEntry]:
    return [TranscriptEntry(START, t, i + offset) for i, t in enumerate(texts)]


def make_updater(tmp_path: Path, **kw) -> tuple[MinutesUpdater, RecordingBackend]:  # noqa: ANN003
    backend = RecordingBackend()
    tm = TemplateManager(tmp_path / 'templates')
    gen = MinutesGenerator(backend, tm)
    upd = MinutesUpdater(gen, tmp_path / 'out', tm.get_template('default'), START, **kw)
    return upd, backend


def test_builtin_template_set() -> None:
    assert set(BUILTIN_TEMPLATES) == {'default', '1on1', 'brainstorm', 'standup', 'client'}


@pytest.mark.parametrize('name', sorted(BUILTIN_TEMPLATES))
def test_builtin_templates_render_all_placeholders(tmp_path: Path, name: str) -> None:
    tm = TemplateManager(tmp_path)
    tpl = tm.get_template(name)
    ctx = TemplateManager.get_default_context(START, START, update_count=1)
    rendered = tm.render(tpl, {**ctx, 'transcript': ''})
    assert not re.findall(r'\{\{\s*\w+\s*\}\}', rendered)
    assert tpl.info.display_name


def test_incremental_update_sends_only_new_entries(tmp_path: Path) -> None:
    upd, backend = make_updater(tmp_path)
    first = entries(['旧発言A', '旧発言B'])
    assert upd.update(first).success
    second = first + entries(['新発言C'], offset=2)
    res = upd.update(second)
    assert res.success and res.new_entries_count == 1 and res.update_number == 2
    assert '新発言C' in backend.prompts[-1]
    assert '旧発言A' not in backend.prompts[-1]


def test_no_new_entries_is_noop(tmp_path: Path) -> None:
    upd, backend = make_updater(tmp_path)
    e = entries(['a'])
    upd.update(e)
    res = upd.update(e)
    assert res.success and res.new_entries_count == 0 and len(backend.prompts) == 1


def test_session_dir_layout_and_history(tmp_path: Path) -> None:
    upd, _ = make_updater(tmp_path, version_history=True)
    e = entries(['a'])
    upd.update(e)
    upd.update(e + entries(['b'], 1))
    upd.save(e)
    session = tmp_path / 'out' / 'meeting_20241219_143052'
    assert {p.name for p in session.iterdir()} == {'minutes.md', 'minutes_final.md', 'transcript_raw.txt', 'history'}
    assert sorted(p.name for p in (session / 'history').iterdir()) == ['minutes_v001.md', 'minutes_v002.md']


def test_simple_mode_writes_single_file(tmp_path: Path) -> None:
    upd, _ = make_updater(tmp_path, simple_mode=True)
    upd.update(entries(['a']))
    path = upd.save(entries(['a']))
    assert path == tmp_path / 'out' / 'meeting_20241219_143052.md'
    assert [p.name for p in (tmp_path / 'out').iterdir()] == [path.name]
