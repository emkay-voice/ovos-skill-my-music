"""What is liked, what "some music" becomes, and what is said about it."""
import re

import pytest
from conftest import LANGS, ROOT, load, sent
from mediavocab import MediaType, Release, Signals, Work
from ovos_bus_client.message import Message
from ovos_skill_my_music import provider as P
from ovos_skill_my_music import taste as T


def song(title, artist="", seconds=200, own=False, genre="", kind=MediaType.MUSIC):
    work = Work(title=title, media_type=kind, runtime=seconds)
    if artist:
        work.extra = {"artist": artist}
    if genre:
        work.content_genres = [genre]
    return Release(work=work, uri=("file:///m/" if own else "https://x/") + title.replace(" ", "_"), match_confidence=0.5)


class Catalog:
    """Answers a name with songs by it, and nothing named with all it has (as a music folder does)."""

    def __init__(self, songs, folder=False):
        self.songs, self.folder, self.asked = songs, folder, []

    def search(self, signals, lang, **env):
        self.asked.append(signals)
        who = T.norm(signals.title or signals.artist)
        if not who:
            return self.songs if self.folder else []
        if signals.artist and not self.folder:
            return []
        return [s for s in self.songs if who in (P.names_of(s) if self.folder else T.norm(s.work.title))] + ([] if self.folder else [song("Something else")])


@pytest.fixture
def music():
    songs = [song(f"{a} - Song {i}", a) for s in T.STYLES["styles"].values() for a in s for i in range(3)]
    songs += [song(f"{a} - Sang {i}", a) for a in T.STYLES["local"]["da-DK"] for i in range(3)]
    web = Catalog(songs + [song("Miles Davis for 3 hours", "Miles Davis", 11000), song("100% Kim Larsen", kind=MediaType.RADIO)])
    folder = Catalog([], folder=True)
    p = P.MyMusicProvider(others={"web": web, "local": folder})
    p.web, p.folder = web, folder
    return p


def ask(p, title=None, medium=None, lang="da-DK"):
    return p.search(Signals(title=title, medium=medium, role="query"), lang)


@pytest.mark.parametrize("lang", LANGS)
def test_every_language_is_whole(lang):
    en, here = T.texts("en-US"), T.texts(lang)
    assert set(en["say"]) == set(here["say"]) and set(here["styles"]) - {"local"} == set(T.STYLES["styles"])
    for k, line in en["say"].items():
        assert set(re.findall(r"{\w+}", line)) == set(re.findall(r"{\w+}", here["say"][k])), k
    names = [T.norm(n) for v in here["styles"].values() for n in v]
    assert len(names) == len(set(names))
    for style, own in here["styles"].items():
        for n in own:
            assert T.style_in(n, lang) == style, n
    for w in here["music"]:
        assert T.just_music(w, lang) and not T.style_in(w, lang), w
    panel = load(ROOT / "locale" / lang / "controlpanel.json")
    used = set(re.findall(r'"(mym\.[\w.]+)"', (ROOT / "controlpanel.json").read_text()))
    assert set(panel) == used


def test_only_music_with_nothing_named_and_styles(music):
    assert ask(music, "kim larsen") == [] and ask(music, "papirsklip", MediaType.MUSIC) == []
    assert ask(music, medium=MediaType.RADIO) == [] and ask(music, "radio") == [] and ask(music) == []
    assert not music.web.asked


def test_what_is_liked_is_played(music):
    music.taste.like(artist="Queen")
    got = ask(music, medium=MediaType.MUSIC)
    assert len(got) == 3 and all("Queen" in r.work.title for r in got)
    assert [r.match_confidence for r in got] == [1.0, 0.999, 0.998]
    assert ask(music, "noget musik") and ask(music, "some music", lang="en-US")


@pytest.mark.parametrize("said", ["noget jazz", "jazz musik", "jazz", "lidt jazzmusik"])
def test_a_style_is_songs_by_its_artists(music, said):
    got = ask(music, said)
    assert len(got) == 6 and all(any(a in r.work.title for a in T.STYLES["styles"]["jazz"]) for r in got)
    assert all(r.work.runtime < 1000 for r in got)              # no mix of three hours
    first, second = (r.work.title.split(" - ")[0] for r in got[:2])
    assert first != second                                     # one of each in turn


def test_without_a_folder_only_the_artists_are_asked_for(music):
    ask(music, "noget jazz")                                   # asks what is in the folder too: nothing
    assert [bool(s.title) for s in music.web.asked].count(False) == 3
    music.web.asked.clear()
    ask(music, "noget jazz")
    assert [bool(s.title) for s in music.web.asked] == [True, True]


def test_a_piece_of_classical_music(music):
    music.web.songs = [song(f"Frédéric Chopin: Nocturne No. {i}", "Somebody at the piano") for i in range(3)] + [song("Open Relationship", "Chopin")]
    music.web.search = lambda signals, lang, **env: music.web.songs if signals.title else []
    assert P.by(music.web.songs, "Chopin Nocturne") == music.web.songs[:3]


def test_the_music_from_here(music):
    got = ask(music, "noget dansk musik")
    assert got and all(any(a in r.work.title for a in T.STYLES["local"]["da-DK"]) for r in got)
    assert not T.style_in("music from here", "en-US")


def test_ones_own_music_comes_first(music):
    music.folder.songs = [song("So What", "Miles Davis", own=True, genre="Jazz"), song("Hjem", "Ukendt", own=True, genre="jazz-funk"),
                          song("Rock", "Somebody", own=True, genre="Rock")]
    assert {r.work.title for r in ask(music, "noget jazz")[:1]} <= {"So What", "Hjem"}
    assert "Rock" not in {r.work.title for r in ask(music, "noget jazz")}
    # by another artist than the ones a style has, and not the folder's again and again
    music.taste.like(artist="Somebody")
    assert [r.work.title for r in ask(music, medium=MediaType.MUSIC)] == ["Rock"]
    music.taste.drop(artist="Somebody")
    # nothing liked and nothing heard: the folder
    assert {r.work.title for r in ask(music, medium=MediaType.MUSIC)} == {"So What", "Hjem", "Rock"}


def test_soundclouds_come_last(music):
    odd = song("Loud in the Library", "Queen")
    odd.extra["lent_by_provider"] = "soundcloud"
    music.web.songs.insert(0, odd)
    music.taste.like(artist="Queen")
    music.web.songs = [s for s in music.web.songs if "Latifah" not in s.work.title]
    odd.work.title = "Loud in the Library of Queen"
    assert ask(music, medium=MediaType.MUSIC)[-1].work.title == odd.work.title


def test_more_of_the_last(music):
    assert music.taste.played({"title": "Kim Larsen - Sang 1", "artist": "Kim Larsen", "media_type": 0, "length": 200000})
    got = [r.work.title for r in ask(music, medium=MediaType.MUSIC)]
    assert len(got) == 3 and got[-1] == "Kim Larsen - Sang 1"


def test_what_it_took_itself_is_not_the_last(music):
    song = {"title": "Kim Larsen - Sang 1", "artist": "Kim Larsen", "media_type": 2, "length": 200000}
    assert music.taste.played({**song, "skill_id": "my-music"})
    assert music.taste.last == {} and music.taste.now["artist"] == "Kim Larsen"
    assert music.taste.played({**song, "skill_id": "peer"}) and music.taste.last["artist"] == "Kim Larsen"
    music.taste.forget_last()
    assert music.taste.last == music.taste.now == {}


def test_what_counts_as_the_last():
    t = T.Taste()
    assert not t.played({"title": "DR P3", "artist": "", "media_type": 7, "length": 0})
    assert not t.played({"title": "DR P3", "artist": "DR", "media_type": 0, "length": -1})
    assert not t.played({"title": "Jazz for 3 hours", "artist": "Mixes", "media_type": 2, "length": 11000000})
    assert t.last == {}
    assert t.played({"title": "Kim Larsen - Papirsklip", "artist": "HamDerFraVestjylland", "media_type": 2, "length": 200000})
    assert t.last["artist"] == "Kim Larsen"


def test_with_nothing_known_it_guesses_and_says_how_to_choose(music, skill):
    skill._test_lang = "da-DK"
    got = ask(music, medium=MediaType.MUSIC)
    assert got and all(any(a in r.work.title for a in T.STYLES["local"]["da-DK"]) for r in got)
    assert len(skill.said) == 1 and "dansk musik" in skill.said[0]
    ask(music, medium=MediaType.MUSIC)
    assert len(skill.said) == 1                                # not every time
    got = ask(music, medium=MediaType.MUSIC, lang="en-US")
    assert any(a in got[0].work.title for a in T.STYLES["styles"]["pop"])


def test_one_that_fails_or_is_slow_is_left_out(music):
    class Bad:
        def search(self, *a, **k):
            raise RuntimeError("no net")
    music._others = {"bad": Bad(), **music._others}
    music.taste.like(artist="Queen")
    assert len(ask(music, medium=MediaType.MUSIC)) == 3


def test_the_slowest_is_not_waited_for(music):
    import time

    class Slow:
        def search(self, *a, **k):
            time.sleep(3)
            return []
    music._others = {"slow": Slow(), **music._others}
    began = time.monotonic()
    assert ask(music, "noget jazz") and time.monotonic() - began < 1.5


def test_by_voice(skill):
    skill._test_lang = "da-DK"
    say = lambda intent, u, **d: getattr(skill, intent)(Message("x", {"utterance": u, **d}))
    say("handle_what", "hvad er min musik")
    say("handle_like_style", "jeg kan godt lide jazz")
    say("handle_like_style", "jeg elsker heavy metal")
    say("handle_like", "tilføj kim larsen til min musik", what="kim larsen")
    say("handle_like", "tilføj blues til min musik", what="blues")
    assert skill.taste.styles == ["jazz", "metal", "blues"] and skill.taste.artists == ["Kim Larsen"]
    say("handle_like_style", "jeg kan godt lide jazz")
    assert "allerede" in skill.said[-1]
    say("handle_what", "hvad er min musik")
    assert skill.said[-1] == "Din musik er jazz, heavy metal, blues og Kim Larsen."
    say("handle_dislike_style", "jeg kan ikke lide blues mere")
    say("handle_dislike", "fjern kim larsen fra min musik", what="kim larsen")
    say("handle_dislike", "fjern abba fra min musik", what="abba")
    assert skill.said[-1] == "Det var ikke en del af din musik."
    assert skill.taste.styles == ["jazz", "metal"] and skill.taste.artists == []
    say("handle_like_this", "jeg kan godt lide den her sang")
    assert "ikke, hvem" in skill.said[-1]
    skill.handle_played(Message("ovos.common_play.play", {"media": {"title": "Susan Himmelblå", "artist": "Kim Larsen", "media_type": 2, "length": 200000}}))
    say("handle_like_this", "jeg kan godt lide den her sang")
    assert skill.taste.artists == ["Kim Larsen"]
    # the player went on by itself; how it is doing otherwise is nothing new
    skill.bus.emit(Message("ovos.common_play.status.response", {"player_state": 1, "media": {
        "title": "Tusind stykker", "artist": "Anne Linnet", "media_type": 2, "length": 200000, "skill_id": "my-music"}}))
    skill.bus.emit(Message("ovos.common_play.status.response", {"player_state": 1}))
    say("handle_like_this", "jeg kan godt lide den her sang")
    assert skill.taste.artists == ["Kim Larsen", "Anne Linnet"]


def test_the_control_panel(skill):
    def panel(what, **data):
        skill.bus.emit(Message(P.BUS + what, data))
        return sent(skill, P.BUS + what + ".response")[-1].data
    skill._test_lang = "da-DK"
    assert panel("status") == {"chosen": "", "last": ""}
    assert len(panel("styles")["styles"]) == 14
    assert panel("add", id="jazz")["ok"] and panel("add", artist="Queen")["ok"] and not panel("add", artist="")["ok"]
    assert panel("status")["chosen"] == "jazz, Queen" and panel("artists")["artists"] == [{"id": "Queen", "name": "Queen"}]
    assert next(s for s in panel("styles")["styles"] if s["id"] == "jazz")["on"]
    assert panel("remove", id="jazz")["ok"] and panel("remove", id="Queen")["ok"] and panel("status")["chosen"] == ""
