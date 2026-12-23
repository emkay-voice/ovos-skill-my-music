"""Shared fixtures. The package is installed (pip install -e .), so it is
imported as ovos_skill_my_music."""
import itertools
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

_TMP = tempfile.mkdtemp(prefix="my-music-tests-")
os.environ["XDG_CONFIG_HOME"] = os.path.join(_TMP, "config")
os.environ["XDG_DATA_HOME"] = os.path.join(_TMP, "data")

import pytest  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
LANGS = sorted(p.name for p in (ROOT / "locale").iterdir() if p.is_dir())
_ids = itertools.count(1)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def own_file(tmp_path, monkeypatch):
    from ovos_skill_my_music import taste
    monkeypatch.setattr(taste, "state_file", lambda: tmp_path / "state.json")


@pytest.fixture
def skill():
    from ovos_utils.fakebus import FakeBus
    from ovos_skill_my_music import MyMusicSkill
    MyMusicSkill.__del__ = lambda self: None
    # the language normally comes with what was said; here a test sets it
    MyMusicSkill.lang = property(lambda self: getattr(self, "_test_lang", "en-US"),
                                    lambda self, value: setattr(self, "_test_lang", value))
    bus = FakeBus()
    bus.sent = []
    original_emit = bus.emit

    def emit(message):
        bus.sent.append(message)
        return original_emit(message)
    bus.emit = emit
    s = MyMusicSkill(bus=bus, skill_id=f"ovos-skill-my-music.test{next(_ids)}")
    s.said, s.replies = [], []
    s.speak = lambda text, *a, **k: s.said.append(text)
    s.get_response = lambda dialog="", *a, **k: (s.said.append(dialog), s.replies.pop(0) if s.replies else None)[1]
    s.ask_yesno = lambda prompt, *a, **k: (s.said.append(prompt), s.replies.pop(0) if s.replies else None)[1]
    yield s
    s.shutdown()


def sent(skill, msg_type):
    return [m for m in skill.bus.sent if m.msg_type == msg_type]
