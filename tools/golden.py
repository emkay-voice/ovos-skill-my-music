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

"""Write the ovoscope golden utterances: test/end2end/golden_utterances_<lang>.jsonl.

    python tools/golden.py

One line per sentence in every .intent file, with the intent it should hit:
(a|b) becomes its first choice, {what} an artist. Of the many style sentences
the first ten in each intent are enough. Read the result through.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL_ID = "ovos-skill-my-music.emkay-voice"
CHOICE = re.compile(r"\(([^()]*)\)")


def first(sentence):
    sentence = CHOICE.sub(lambda m: m.group(1).split("|")[0], sentence)
    return " ".join(sentence.format(what="Queen").split())


def main():
    out = ROOT / "test" / "end2end"
    out.mkdir(parents=True, exist_ok=True)
    for folder in sorted((ROOT / "locale").iterdir()):
        rows = []
        for intent in sorted(folder.glob("*.intent")):
            for sentence in intent.read_text(encoding="utf-8").splitlines():
                if sentence.strip():
                    rows.append({"utterance": first(sentence), "lang": folder.name, "skill_id": SKILL_ID,
                                 "intent_label": intent.name, "machine_generated": True})
        seen, lines = set(), []
        many = {}
        for row in rows:
            many[row["intent_label"]] = many.get(row["intent_label"], 0) + 1
            if row["utterance"] not in seen and many[row["intent_label"]] <= 10:
                seen.add(row["utterance"])
                lines.append(json.dumps(row, ensure_ascii=False))
        (out / f"golden_utterances_{folder.name}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
