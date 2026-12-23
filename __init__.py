# Copyright 2026 emkay-voice
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""My music: "play some music" plays music you like.

"I like jazz", "add Kim Larsen to my music" – and from then on "play some music" is that, from wherever this device
has music. Before anything is chosen it goes on from what was played last. The playing is provider.py, for
OpenVoiceOS' OCP; here is what one says and the control panel's page. Made for Emkay, works on any OpenVoiceOS.

No threads of its own and nothing that waits for the bus: Emkay runs in a browser (Pyodide), where neither works.
"""
import time

from ovos_utils import classproperty
from ovos_utils.process_utils import RuntimeRequirements
from ovos_workshop.decorators import intent_handler
from ovos_workshop.skills import OVOSSkill

from . import provider
from . import taste as T
from .provider import MyMusicProvider

BUS = provider.BUS
#: "I took something Danish – say what you like": not more often than this (seconds)
HINT_EVERY = 20 * 3600


class MyMusicSkill(OVOSSkill):

    @classproperty
    def runtime_requirements(self):
        return RuntimeRequirements(
            internet_before_load=False, network_before_load=False,
            requires_internet=False, requires_network=False,
            no_internet_fallback=True, no_network_fallback=True)

    def initialize(self):
        self.taste = T.Taste()
        self._hinted = 0.0
        provider.attach(self.bus)
        self.add_event("ovos.common_play.play", self.handle_played)
        self.add_event("ovos.common_play.status.response", self.handle_played)
        for name, handler in (("guessed", self.handle_guessed), ("status", self.handle_status),
                              ("styles", self.handle_styles), ("artists", self.handle_artists),
                              ("form", self.handle_form), ("add", self.handle_add), ("remove", self.handle_remove),
                              ("forget", self.handle_forget)):
            self.add_event(BUS + name, handler)

    # -- by voice ---------------------------------------------------------------

    def _say(self, key, **values):
        self.speak(T.texts(self.lang)["say"][key].format(**values))

    def _name(self, style) -> str:
        return T.styles_of(self.lang).get(style, style)

    def _style_said(self, utterance) -> str:
        """The style named in a sentence that has one: "I like jazz"."""
        said = f" {T.norm(utterance)} "
        names = [(T.norm(n), s) for s in T.styles_of(self.lang) for n in T.texts(self.lang)["styles"][s]]
        return next((s for n, s in sorted(names, key=lambda p: -len(p[0])) if f" {n} " in said), "")

    @intent_handler("like_style.intent")
    def handle_like_style(self, message):
        """"I like jazz"."""
        self._like(style=self._style_said(message.data.get("utterance", "")))

    @intent_handler("like.intent")
    def handle_like(self, message):
        """"Add Kim Larsen to my music"."""
        what = (message.data.get("what") or "").strip()
        style = T.style_in(what, self.lang)
        self._like(style=style, artist="" if style else what.title() if what.islower() else what)

    @intent_handler("like_this.intent")
    def handle_like_this(self, message):
        """"I like this song": more by whoever it is."""
        last = self.taste.now
        if last.get("artist") and time.time() - last.get("at", 0) < 3 * 3600:
            self._like(artist=last["artist"])
        else:
            self._say("this_none")

    def _like(self, style="", artist=""):
        if not style and not artist:
            return self._say("unknown")
        new = self.taste.like(style=style, artist=artist)
        self._say("added" if new else "there", what=self._name(style) if style else artist)

    @intent_handler("dislike_style.intent")
    def handle_dislike_style(self, message):
        """"I don't like jazz"."""
        self._drop(style=self._style_said(message.data.get("utterance", "")))

    @intent_handler("dislike.intent")
    def handle_dislike(self, message):
        """"Remove Kim Larsen from my music"."""
        what = (message.data.get("what") or "").strip()
        style = T.style_in(what, self.lang)
        self._drop(style=style, artist="" if style else what)

    def _drop(self, style="", artist=""):
        gone = (style or artist) and self.taste.drop(style=style, artist=artist)
        self._say("removed" if gone else "not_there", what=self._name(style) if style else artist)

    @intent_handler("what.intent")
    def handle_what(self, message):
        """"What is my music?"."""
        mine = [self._name(s) for s in self.taste.styles] + self.taste.artists
        if not mine:
            return self._say("list_none")
        lines = T.texts(self.lang)["say"]
        self._say("list", what=mine[0] if len(mine) == 1 else f"{', '.join(mine[:-1])} {lines['and']} {mine[-1]}")

    # -- what is played -----------------------------------------------------------

    def handle_played(self, message):
        self.taste.played((message.data or {}).get("media"))

    def handle_guessed(self, message):
        """Nothing was known, so the provider took something: say how to choose."""
        if time.time() - self._hinted > HINT_EVERY:
            self._hinted = time.time()
            self._say("guess", what=self._name(message.data.get("style", "")))

    # -- the control panel ---------------------------------------------------------

    def _answer(self, message, data):
        self.bus.emit(message.response(data))

    def handle_status(self, message):
        last = self.taste.last
        self._answer(message, {"chosen": ", ".join([self._name(s) for s in self.taste.styles] + self.taste.artists),
                               "last": last.get("artist", "")})

    def handle_styles(self, message):
        mine = self.taste.styles
        self._answer(message, {"styles": [{"id": s, "name": n, "on": s in mine, "off": s not in mine,
                                           "who": ", ".join(T.artists_of(s, self.lang)[:4])}
                                          for s, n in T.styles_of(self.lang).items()]})

    def handle_artists(self, message):
        self._answer(message, {"artists": [{"id": a, "name": a} for a in self.taste.artists]})

    def handle_form(self, message):
        self._answer(message, {"artist": ""})

    def handle_add(self, message):
        """A style's button (id), or the box for an artist."""
        data = message.data or {}
        style = data.get("id") if data.get("id") in T.styles_of(self.lang) else ""
        self._answer(message, {"ok": bool(style or data.get("artist")) and
                               (self.taste.like(style=style, artist=data.get("artist") or "") or True)})

    def handle_remove(self, message):
        what = str((message.data or {}).get("id") or "")
        self._answer(message, {"ok": self.taste.drop(style=what) if what in self.taste.styles else self.taste.drop(artist=what)})

    def handle_forget(self, message):
        self.taste.forget_last()
        self._answer(message, {"ok": True})


__all__ = ["MyMusicSkill", "MyMusicProvider"]
