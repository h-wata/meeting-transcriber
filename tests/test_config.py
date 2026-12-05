"""Config invariants (formerly spec.md §3.6/§6.2 and the README config examples)."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest
import yaml

from meeting_transcriber.config import Config

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / 'src/meeting_transcriber/data/config_template.yaml'
EXAMPLE = ROOT / 'examples/config.yaml'


def test_merge_args_preserves_every_field() -> None:
    """Every Config field must survive merge_args (regression: claude_cli_model / web_password were dropped)."""
    sentinel = Config(claude_cli_model='opus', web_username='alice', web_password='pw', whiteboard=True)
    merged = sentinel.merge_args()
    for f in dataclasses.fields(Config):
        assert getattr(merged, f.name) == getattr(sentinel, f.name), f.name


def test_merge_args_cli_overrides_and_ignores_none() -> None:
    merged = Config(model_size='small').merge_args(model_size='medium', language=None)
    assert merged.model_size == 'medium'
    assert merged.language == 'ja'


@pytest.mark.parametrize('path', [TEMPLATE, EXAMPLE])
def test_shipped_config_loads_with_known_keys_only(path: Path) -> None:
    data = yaml.safe_load(path.read_text(encoding='utf-8'))
    unknown = set(data) - {f.name for f in dataclasses.fields(Config)}
    assert not unknown
    Config.from_file(path)


def test_example_config_matches_packaged_template() -> None:
    assert EXAMPLE.read_text(encoding='utf-8') == TEMPLATE.read_text(encoding='utf-8')


def test_missing_config_file_gives_defaults(tmp_path: Path) -> None:
    assert Config.from_file(tmp_path / 'nope.yaml') == Config()
