from __future__ import annotations

from pathlib import Path

import pytest

from gremlin.config import load_config


def test_loads_minimal_config(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text("bot:\n  name: Тест\n", encoding="utf-8")

    config, env = load_config(path)

    assert config.bot.name == "Тест"
    assert config.behavior.context_messages == 100
    assert config.behavior.random_reply_chance == 0.07
    assert env.bot_token == ""


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_config(tmp_path / "nope.yaml")


def test_bad_chance_raises(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text("behavior:\n  random_reply_chance: 2.0\n", encoding="utf-8")

    with pytest.raises(ValueError, match="invalid config"):
        load_config(path)


def test_non_mapping_raises(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text("- just\n- a list\n", encoding="utf-8")

    with pytest.raises(ValueError, match="словарь"):
        load_config(path)
