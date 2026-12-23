# Copyright 2026 emkay-voice – Apache-2.0
"""What music is liked here, and what was played last – one file in the device's own data folder.

The skill (by voice, and the control panel) writes it and the media provider reads it. Both may be there more than
once in a process, so the file is what they share.
"""
import json
import re
import threading
import time
from pathlib import Path

HERE = Path(__file__).parent
STYLES = json.loads((HERE / "styles.json").read_text(encoding="utf-8"))
#: "music from here": the artists of the language
LOCAL = "local"
#: longer than this is a mix or a whole concert, not a song (seconds)
OWN = "my-music"        # the provider's name (provider.py), OCP's skill_id for what it found
SONG_MAX = 15 * 60
_lock = threading.RLock()


def state_file() -> Path:
    try:
        from ovos_config.locations import get_xdg_data_save_path
        base = Path(get_xdg_data_save_path())
    except Exception:  # noqa: BLE001
        base = Path.home() / ".local" / "share" / "mycroft"
    return base / "my-music" / "state.json"


def norm(text) -> str:
    return " ".join(re.sub(r"[^\w\s&+]", " ", str(text or "").replace("'", "").replace("’", "").lower()).split())


def lang_of(lang) -> str:
    """The locale folder of a language: da-DK for da-dk and da."""
    want = str(lang or "en-US").replace("_", "-").lower()
    folders = sorted(d.name for d in (HERE / "locale").iterdir() if d.is_dir())
    return next((f for f in folders if f.lower() == want), None) or \
        next((f for f in folders if f.split("-")[0].lower() == want.split("-")[0]), "en-US")


def texts(lang) -> dict:
    return json.loads((HERE / "locale" / lang_of(lang) / "music.json").read_text(encoding="utf-8"))


def styles_of(lang) -> dict:
    """The styles there are in a language: id -> what it is called."""
    names = texts(lang)["styles"]
    return {s: n[0] for s, n in names.items() if s != LOCAL or lang_of(lang) in STYLES[LOCAL]}


def _bare(text, filler) -> str:
    """Without "some", "music" and the like: "noget dansk musik" and "dansk musik" are both "dansk"."""
    said = f" {norm(text)} "
    for w in sorted((norm(w) for w in filler), key=len, reverse=True):
        while f" {w} " in said:
            said = said.replace(f" {w} ", " ")
    return said.strip()


def style_in(text, lang) -> str:
    """The style that is all there is to it: "some jazz", "jazz music", "jazz" -> jazz; "" for anything else."""
    words = texts(lang)
    said = _bare(text, words["filler"])
    return next((s for s in styles_of(lang) for n in words["styles"][s] if said and said == _bare(n, words["filler"])), "")


def just_music(text, lang) -> bool:
    """"some music", "my music": nothing named."""
    said = norm(text)
    return said in {norm(w) for lng in {lang_of(lang), "en-US"} for w in texts(lng)["music"]}


def artists_of(style, lang) -> list:
    return STYLES[LOCAL].get(lang_of(lang), []) if style == LOCAL else STYLES["styles"].get(style, [])


class Taste:
    def _load(self) -> dict:
        try:
            d = json.loads(state_file().read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _change(self, fn):
        with _lock:
            d = self._load()
            out = fn(d)
            f = state_file()
            f.parent.mkdir(parents=True, exist_ok=True)
            new = f.with_suffix(".new")
            new.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
            new.replace(f)
            return out

    @property
    def styles(self) -> list:
        return [s for s in self._load().get("styles") or [] if s == LOCAL or s in STYLES["styles"]]

    @property
    def artists(self) -> list:
        return [a for a in self._load().get("artists") or [] if isinstance(a, str)]

    @property
    def last(self) -> dict:
        """The last song somebody asked for: what "some music" goes on from."""
        return self._load().get("last") or {}

    @property
    def now(self) -> dict:
        """The last song at all, those this skill found too: what "I like this song" is about."""
        return self._load().get("now") or {}

    def like(self, style="", artist="") -> bool:
        """False when it was there already."""
        key, value = ("styles", style) if style else ("artists", " ".join(str(artist).split())[:80])

        def add(d):
            have = d.setdefault(key, [])
            if not value or norm(value) in {norm(v) for v in have} or len(have) >= 200:
                return False
            have.append(value)
            return True
        return self._change(add)

    def drop(self, style="", artist="") -> bool:
        key, value = ("styles", style) if style else ("artists", artist)

        def remove(d):
            have = d.get(key) or []
            d[key] = [v for v in have if norm(v) != norm(value)]
            return len(d[key]) < len(have)
        return self._change(remove)

    def forget_last(self) -> None:
        self._change(lambda d: (d.pop("last", None), d.pop("now", None)))

    def played(self, media) -> bool:
        """Something OCP plays: a song by someone is what "some music" goes on from."""
        if not isinstance(media, dict):
            return False
        title, artist = str(media.get("title") or "").strip(), str(media.get("artist") or "").strip()
        try:
            kind, length = int(media.get("media_type") or 0), float(media.get("length") or 0) / 1000
        except (TypeError, ValueError):
            return False
        # OCP says what was asked for, not what it is: GENERIC and MUSIC may be a song, all else isn't; a song has a length
        if kind not in (0, 2) or not 20 < length <= SONG_MAX or not title:
            return False
        if " - " in title:       # "Kim Larsen - Papirsklip" on somebody's own channel
            first = title.split(" - ", 1)[0].strip()
            artist = artist if artist and norm(artist) in norm(first) else first
        if not artist:
            return False
        song = {"artist": artist[:80], "title": title[:200], "at": int(time.time())}
        # what this skill took itself isn't what one asked for: a guess would be the same artist for ever after
        self._change(lambda d: d.update({"now": song} if media.get("skill_id") == OWN else {"now": song, "last": song}))
        return True
