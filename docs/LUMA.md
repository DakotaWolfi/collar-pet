# Luma, the voice of the collar

Say "Luma" and then the sentence, with or without a short pause. The collar buzzes when it hears her name, and she listens for six seconds. The answer appears in a speech bubble.

Questions:

- how do you feel / how are you
- who are you / what is your name
- what time is it
- how is your battery / are you hungry
- who is here / any friends
- what song is this
- good girl / good wolf / well done / you are cute (she is a girl, and says so)
- I love you
- howl
- tell me a joke
- how can I play with you
- hello / good morning / good night / thank you
- status
- help

She also answers "Who is a good girl?" without being called. It is the only sentence that needs no name.

Commands: lights on/off, dim lights (half as bright), brighter lights (twice as bright), full lights, stealth on (only a remote or the handheld can end it, because anybody nearby could say it), VU mode auto/always/off, song matcher auto/on/off, refresh display, attention, wake up, calm down, haptic feedback on/off, tail happy/home/shy, ears perk/relax/left/right/twitch/wiggle/tilt/center/listen/stop, ears react on/off, ears music on/off, gear vu on/off, connect tail/ears/gear, display test.

## How it listens

`pi/luma_voice.py` uses the small English Vosk model. It can only answer with words from a list. Up to 9.11.0 this list held nothing but commands, so "Luna" became "Luma" and any talk nearby became commands. Now it also holds words that sound like Luma and common English words, which are simply ignored.

Measured on the collar's Pi with two computer voices, half of the sentences with noise:

| | woken by "Luma" | understood | woken by something else |
|---|---|---|---|
| old list | 61 of 72 | not counted | 29 of 72 |
| new list | 71 of 72 | 67 of 72 | 1 of 72 |
| commands added in 9.13.0 | 51 of 56 | 48 of 56 | |
| slower speech that was not used for tuning (9.12.0) | 60 of 72 | 60 of 72 | 3 of 72 |

These are clean computer voices. With the owner's own voice in a quiet room (2026-12-24) she recognised her name nearly every time and ignored Luna, Lunar and Lumos. A loud hall will do worse.

- The name counts at the start of a sentence, or in the middle if it is very clear and a command follows.
- "On" and "off" sound alike. When unsure, Luma asks.
- When she does not understand, she says so once and shows the words she heard. For six more seconds she listens without the name.
- Sentences without the name are not written to the log. To see them for half an hour: `touch ~/collarpet/state/luma_log_all`

To add a question, extend `QUESTIONS` and `answer()` in `pi/luma_talk.py`. The words must exist in the model; Vosk prints a warning otherwise.
