import pytest

from harness import Harness


@pytest.fixture
def canobs(tmp_path, monkeypatch) -> Harness:
    """canobs with fake Canvas, menus, claude, Obsidian and notifications."""
    return Harness(tmp_path, monkeypatch)
