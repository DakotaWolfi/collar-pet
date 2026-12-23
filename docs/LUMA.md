# Luma, the voice of the collar

Say "Luma" and then the sentence, with or without a short pause. The collar buzzes when it hears its name and listens for six seconds. The answer appears in a speech bubble.

Questions:

- how do you feel / how are you
- who are you / what is your name
- what time is it
- how is your battery / are you hungry
- who is here / any friends
- what song is this
- good boy / good girl / good wolf / well done / you are cute
- I love you
- howl
- tell me a joke
- hello / good morning / good night / thank you
- status
- help

Commands: lights on/off, stealth on/off, attention, wake up, calm down, haptic feedback on/off, tail happy/home/shy, ears perk/relax/left/right/twitch/wiggle/tilt/center/listen/stop, ears react on/off, ears music on/off, gear vu on/off, connect tail/ears/gear, display test.

## How it listens

`pi/luma_voice.py` uses the small English Vosk model. It can only answer with words from a list. Up to 9.11.0 this list held nothing but commands, so "Luna" became "Luma" and any talk nearby became commands. Now it also holds words that sound like Luma and common English words, which are simply ignored.

Measured on the collar's Pi with two computer voices, half of the sentences with noise:

| | woken by "Luma" | understood | woken by something else |
|---|---|---|---|
| old list | 61 of 72 | not counted | 29 of 72 |
| new list | 71 of 72 | 68 of 72 | 0 of 72 |
| new list, slower speech that was not used for tuning | 60 of 72 | 60 of 72 | 3 of 72 |

These are clean computer voices. Real voices in a loud hall will do worse.

- The name counts at the start of a sentence, or in the middle if it is very clear and a command follows.
- "On" and "off" sound alike. When unsure, Luma asks.
- Sentences without the name are not written to the log.

To add a question, extend `QUESTIONS` and `answer()` in `pi/luma_talk.py`. The words must exist in the model; Vosk prints a warning otherwise.
