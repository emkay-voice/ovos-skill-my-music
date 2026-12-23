# <img src='https://raw.githubusercontent.com/emkay-voice/ovos-skill-my-music/main/icon.png' card_color='#AD1457' width='50' height='50' style='vertical-align:bottom'/> My music

**"Play some music"** plays music you like: the styles and artists you have chosen, and else more of
what was played last. Made for [Emkay](https://emkay.ai), works on any OpenVoiceOS.

This is an alpha.

A music catalog can't answer "some music": it needs a name. My music finds the name – and the music
comes from wherever your device already gets it.

## Examples

- "Play some music"
- "Play some jazz"
- "I like jazz"
- "Add Queen to my music"
- "I like this song"
- "I don't like jazz anymore"
- "What is my music?"

## What it plays

"Play some music" is, in this order:

1. **What you like** – one of your styles or artists at a time, at random. Songs from your own music
   folder come first.
2. **More of the last** – with nothing chosen: other songs by the last artist you asked for.
3. **Your own music**, mixed, if nothing has been played yet.
4. **A guess** – music from your country, or pop, never the same for long – and it tells you how to choose, at most once a day.

"Play some jazz" works with nothing chosen. A search for "jazz" mostly finds mixes of several hours,
so each style has a short list of artists ([styles.json](https://github.com/emkay-voice/ovos-skill-my-music/blob/main/styles.json)),
and it plays single songs by two of them in turn. Files in your own folder are found by their genre
tag as well.

Fourteen styles: jazz, rock, pop, classical, soul, blues, country, folk, electronic, hip hop, heavy
metal, reggae, calm music, and music from here (Danish music in Danish, and so on).

"Play Kim Larsen" is not this skill's: the catalogs play that, as before.

## Settings

In the control panel, under *Music → My music*: choose styles, add and remove artists, and forget
what was played last. What you say by voice shows up there too.

## Languages

ca-ES, da-DK, de-DE, en-US, es-ES, eu-ES, fr-FR, gl-ES, it-IT, nb-NO, nl-NL, pt-BR, pt-PT, sv-SE.
All but Danish and English are machine translated; corrections are welcome through
[OVOS Localize](https://openvoiceos.github.io/ovos-localize/).

## How it works

The package is a skill and a media provider (`opm.media.provider` "my-music") for OpenVoiceOS' OCP
pipeline. The provider answers when a music search has no name, or when the name is a style. It then
asks the other providers on the device – a music folder, YouTube, SoundCloud, or the house's music
through [ovos-media-provider-peer](https://github.com/emkay-voice/ovos-media-provider-peer) – and
answers with their songs. Radio and news are not asked, and nothing longer than a quarter of an hour
is played.

What you like and the artist played last are kept in the device's data folder
(`my-music/state.json`). Nothing leaves the device but the searches those other providers make.

The bus messages are in [docs/bus.yaml](https://github.com/emkay-voice/ovos-skill-my-music/blob/main/docs/bus.yaml).

## Category

**Music**

## Tags

#music #ocp

## Questions and ideas

Ask, share an idea or show what you made in [Store & Skills](https://github.com/orgs/emkay-voice/discussions/categories/store-skills) in Emkay's discussions – reading needs no account. Something that doesn't work goes in this repo's [issues](https://github.com/emkay-voice/ovos-skill-my-music/issues).

## License

Apache-2.0. Made by [emkay-voice](https://github.com/emkay-voice), maintained by Andreas Lorensen.
