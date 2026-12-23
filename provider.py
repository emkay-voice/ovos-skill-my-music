# Copyright 2026 emkay-voice – Apache-2.0
"""The media provider: "play some music" and "play some jazz" for OpenVoiceOS' OCP.

A catalog can't answer "some music": it needs a name. This one makes the name – something you like, more of what was
played last, anything from your own music, or a guess – and asks the other providers on the device for it, so the
music comes from wherever this device has music. It answers nothing else; "play Kim Larsen" is the catalogs'.
"""
import random
import time
from typing import ClassVar, List, Optional, Set

from mediavocab import MediaType, Release, Signals
from ovos_plugin_manager.templates.media_provider import MediaProvider
from ovos_utils.log import LOG

from . import taste as T

NAME = "my-music"
BUS = "ovos.my_music."
#: radio and news are not music one chose, and this one doesn't ask itself
NOT_ASKED = {NAME, "my-radio", "pyradios", "radio-browser", "tunein", "news", "somafm"}
#: how many songs one "play some music" gives
SONGS = 20
#: the others get this long; OCP's own window is 5 s in a house and 15 elsewhere
SECONDS = 4.2
#: with enough songs the rest get only this much more; after HURRY seconds one artist's are enough
GRACE, HURRY = 0.4, 2.0
#: how long what the music folder has is remembered
OWN_SECONDS = 300

_bus = None


def attach(bus) -> None:
    """The bus to say on what was guessed (the skill's own)."""
    global _bus
    _bus = bus


def runtime(release) -> float:
    try:
        return float(getattr(release.work, "runtime", None) or getattr(release, "duration", None) or 0)
    except (TypeError, ValueError):
        return 0.0


def names_of(release) -> list:
    """Who a song is by, as far as it says: its artist, those credited, and what stands before " - " in the title."""
    extra = release.work.extra if isinstance(release.work.extra, dict) else {}
    names = [extra.get("artist"), *(getattr(getattr(c, "entity", None), "name", "") for c in release.work.credits or [])]
    if " - " in release.work.title:
        names.append(release.work.title.split(" - ", 1)[0])
    return [n for n in (T.norm(x) for x in names) if n]


def by(releases, artist) -> list:
    """Those by this artist. Queen is not Queen Latifah – so only when none says just the name, one that has it in it."""
    want = T.norm(artist)
    just = [r for r in releases if want in names_of(r)]
    return just or [r for r in releases if set(want.split()) <= set(" ".join([T.norm(r.work.title), *names_of(r)]).split())]


def is_song(release) -> bool:
    kind = str(getattr(release.work.media_type, "value", release.work.media_type) or "")
    return bool(release.uri) and kind != "radio" and (not runtime(release) or 45 < runtime(release) <= T.SONG_MAX)


def is_own(release) -> bool:
    """From a music folder: here, or in the house that lends it."""
    extra = release.extra if isinstance(release.extra, dict) else {}
    return (release.uri or "").startswith("file:") or extra.get("lent_by_provider") == "local"


def is_leftover(release) -> bool:
    """SoundCloud has the well-known songs as clips of 30 seconds only. What is whole there is mostly remixes, and
    songs by somebody else of that name – good to have when nobody else has any."""
    extra = release.extra if isinstance(release.extra, dict) else {}
    return "soundcloud" in f"{extra.get('lent_by_provider')} {release.uri} {extra.get('provider')}"


def one_of_each(songs, artist="") -> list:
    """The same song only once: "Kim Larsen - Papirsklip" and "Papirsklip (Live)" are one."""
    seen, out = set(), []
    for r in songs:
        title = T.norm(r.work.title.split("(")[0].split("[")[0])
        key = " ".join(title.replace(T.norm(artist), " ").split()) or title
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


class MyMusicProvider(MediaProvider):
    name: ClassVar[str] = NAME
    #: without this OCP holds its answers down to 50 when music is asked for
    SERVED_MEDIA: ClassVar[tuple] = (MediaType.MUSIC,)

    def __init__(self, config: Optional[dict] = None, others: Optional[dict] = None):
        super().__init__(config)
        self.taste = T.Taste()
        self._others = others
        self._own, self._own_at = None, 0.0
        self._open = set()      # the questions not everybody had answered, the last time

    @property
    def others(self) -> dict:
        """The other providers here, made the first time they are needed."""
        if self._others is None:
            from ovos_config import Configuration
            from ovos_plugin_manager.media_provider import load_media_providers
            conf = {k: v for k, v in (Configuration().get("media_providers") or {}).items() if isinstance(v, dict)}
            self._others = load_media_providers({**conf, **{n: {"enabled": False} for n in NOT_ASKED}}) or {}
        return self._others

    def ask(self, questions, lang, env, enough=None) -> list:
        """What the others have for each question (a list each), side by side where there are threads.
        `enough(found, late)`: there is no need to wait for the slowest."""
        jobs = [(i, p, q) for i, q in enumerate(questions) for p in self.others.values()]
        found = [[] for _ in questions]

        def one(job):
            i, provider, q = job
            try:
                return i, list(provider.search(q, lang, **env) or [])
            except Exception as e:  # noqa: BLE001 - one provider less
                LOG.debug(f"{NAME}: {getattr(provider, 'name', provider)}: {e}")
                return i, []
        try:
            from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
            pool = ThreadPoolExecutor(max_workers=max(1, len(jobs)))
            futures = {pool.submit(one, j): j[0] for j in jobs}
        except RuntimeError:            # a browser has no threads
            for job in jobs:
                i, got = one(job)
                found[i] += got
            return found
        began, waiting = time.monotonic(), set(futures)
        until = began + SECONDS
        while waiting and (left := until - time.monotonic()) > 0:
            done, waiting = wait(waiting, timeout=min(left, 0.25), return_when=FIRST_COMPLETED)
            for f in done:
                i, got = f.result()
                found[i] += got
            if enough and enough(found, time.monotonic() - began > HURRY):
                until, enough = min(until, time.monotonic() + GRACE), None
        self._open = {futures[f] for f in waiting}
        pool.shutdown(wait=False, cancel_futures=True)
        return found

    def own_music(self, lang, env) -> list:
        """What the music folders have, here or in the house (asked again after some minutes). Catalogs have nothing
        for a question without a name, so this is quick."""
        if self._own is None or time.monotonic() - self._own_at > OWN_SECONDS:
            self._remember(self.ask([Signals(medium=MediaType.MUSIC, role="query")], lang, env)[0])
        return list(self._own)

    def _remember(self, found) -> None:
        self._own, self._own_at = [r for r in found if is_own(r) and is_song(r)], time.monotonic()

    def by_artists(self, artists, lang, env, genre="") -> list:
        """Songs by these, mixed; those of one's own music first. `genre`: also one's own music tagged with it."""
        questions = [Signals(title=a, medium=MediaType.MUSIC, role="query") for a in artists]
        known = self._own is not None and time.monotonic() - self._own_at < OWN_SECONDS
        folder = not known or bool(self._own)
        if folder:          # a folder of one's own answers an artist, a catalog a title
            questions += [Signals(artist=a, medium=MediaType.MUSIC, role="query") for a in artists]
        if not known:
            questions.append(Signals(medium=MediaType.MUSIC, role="query"))
        n, piles = len(artists), []

        def enough(found, late):
            some = [sum(not is_leftover(r) for r in by([r for r in found[i] if is_song(r)], a)) >= 3 for i, a in enumerate(artists)]
            return any(some) if late else all(some)
        found = self.ask(questions, lang, env, enough)
        if not known and (found[-1] or len(questions) - 1 not in self._open):      # nothing, or no answer yet
            self._remember(found[-1])
        for i, artist in enumerate(artists):
            hits = by([r for r in found[i] + [r for r in (found[n + i] if folder else []) if is_own(r)] if is_song(r)], artist)
            random.shuffle(hits)
            hits.sort(key=lambda r: (not is_own(r), is_leftover(r)))
            piles.append(one_of_each(hits, artist))
        if genre:
            names = {genre, *(T.norm(x) for x in T.texts(lang)["styles"].get(genre, []))}
            own = [r for r in self._own or [] if any(T.norm(g) in names or genre in T.norm(g) for g in r.work.content_genres or [])]
            random.shuffle(own)
            piles.insert(0, one_of_each(own))
        out = []
        while any(piles):
            out += [p.pop(0) for p in piles if p]
        return one_of_each(out)

    def of_style(self, style, lang, env) -> list:
        artists = T.artists_of(style, lang)
        return self.by_artists(random.sample(artists, min(2, len(artists))), lang, env, genre=style)

    def some_music(self, lang, env, message=None) -> list:
        """Nothing named: what you like; else more of the last; else your own music; else a guess."""
        liked = [("style", s) for s in self.taste.styles] + [("artist", a) for a in self.taste.artists]
        random.shuffle(liked)
        for kind, what in liked[:2]:
            songs = self.of_style(what, lang, env) if kind == "style" else self.by_artists([what], lang, env)
            if songs:
                return songs
        last = self.taste.last
        if last.get("artist"):
            songs = self.by_artists([last["artist"]], lang, env)
            again = [r for r in songs if T.norm(r.work.title) == T.norm(last.get("title"))]
            songs = [r for r in songs if r not in again] + again       # the one just heard comes last
            if songs:
                return songs
        own = self.own_music(lang, env)
        if own:
            random.shuffle(own)
            return one_of_each(own)
        style = T.LOCAL if T.lang_of(lang) in T.STYLES[T.LOCAL] else "pop"
        songs = self.of_style(style, lang, env)
        if songs and _bus is not None:
            from ovos_bus_client.message import Message, dig_for_message
            asked = dig_for_message()
            data = {"style": style, "lang": lang}
            _bus.emit(asked.forward(BUS + "guessed", data) if asked else Message(BUS + "guessed", data))
        return songs

    def search(self, signals: Signals, lang: str = "en-us", *,
               supported_playback_types: Optional[Set[str]] = None,
               blocked_genres: Optional[Set[str]] = None,
               region: Optional[str] = None,
               session_id: Optional[str] = None) -> List[Release]:
        if supported_playback_types and "audio" not in supported_playback_types:
            return []
        if signals.medium not in (None, MediaType.MUSIC) or signals.artist:
            return []
        env = {k: v for k, v in (("supported_playback_types", supported_playback_types), ("blocked_genres", blocked_genres),
                                 ("region", region), ("session_id", session_id)) if v}
        title = signals.title or ""
        style = T.style_in(title, lang) if title else ""
        if style:
            songs = self.of_style(style, lang, env)
        elif (not title and signals.medium == MediaType.MUSIC) or (title and T.just_music(title, lang)):
            songs = self.some_music(lang, env)
        else:
            return []
        # above every catalog's own score, and in this order
        return [r.model_copy(update={"match_confidence": round(1 - i / 1000, 3)}) for i, r in enumerate(songs[:SONGS])]
