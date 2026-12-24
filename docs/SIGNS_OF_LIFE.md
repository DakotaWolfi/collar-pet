# Signs of life

`pi/pet_life.py` makes the pet behave like something that is awake, also when nothing happens. It needs no new hardware.

- **Thoughts.** One short line at the bottom of the collar display. It fits the mood, the time of day, the song, the number of badges nearby and the days you have been together.
- **Meeting others.** A new badge: "Who is ...?". Back after half an hour: "Hi again!". Back after a day: "I missed you!". At most one greeting every 20 seconds, so that a crowd does not flood the display.
- **Bond.** ATTENTION from a remote or from Luma counts as petting. The pet is happy for a moment, longer the better it knows you. The bond never shrinks.
- **Wandering mood.** Every few minutes the mood drifts for half a minute: content, curious, smug, looking for friends when bored, sleepy at night.
- **Music comes before darkness.** Before, the pet slept in every dark room, also at a party.
- **Resting gear.** In active mode the ears hold a position that suits the mood and then move. The tail wags for a moment and rests. Before, both moved twice per second without a pause. The range of the servos is unchanged.
- **A face that moves.** The wolf looks around, turns its ears and winks. See [The parametric wolf](WOLF_FACE.md).

## Limits

- It never opens a Bluetooth connection. Gear moves only in active mode, as before.
- Thoughts change every five minutes, with the mood, or when something happens. See [the e-paper](#the-e-paper).
- Stealth hides thoughts and greetings.
- With PetMind in `LIVE` mode the neural network chooses the mood. Petting and greetings interrupt it for a few seconds. Music and wandering moods only step in while the network says idle (music also when sleepy), which is about nine times out of ten on the collar.
- Age, bond and the badges that were met are stored in `state/pet_memory.json`.

Switch everything off with `COLLARPET_LIFE=0` in the environment of the service.

## The e-paper

Every picture goes through `pi/epaper_panel.py`, which remembers what each pixel shows.

- A quick refresh only drives the pixels that differ between the new and the *previous* picture in the controller. Up to 9.10.1 the previous picture was never updated, so old lines stayed visible.
- One quick push is sometimes a little weak. Pixels that just changed are therefore driven a second time together with the next refresh, without flashing.
- A full, flashing refresh happens only at the start, for the shutdown and reboot screens, after a display error, and on request: "Luma, refresh display" or from a remote.
- Petting, greetings, songs and stealth are shown after two seconds, a new mood or thought after ten, everything else after fifteen. The activity (resting, active) never causes a refresh. An identical picture is not sent.
- A mood lasts at least eight seconds, except for real events such as petting or a fox.

Stress test: say "Luma, display test", or write the number of seconds into `~/collarpet/state/epaper_stress`. Another picture appears every second for five minutes, never with a full refresh. At the end a half white, half black picture stays for a minute; old pictures would be visible there. On 2026-12-24 the real panel showed 300 pictures in 300 seconds and had almost no ghosts. The result is in `logs/collarpet.log`.

`MIC!` in the top line means that the microphone delivers nothing at all, usually a loose wire. Luma cannot hear then.

## The Print Pet is a friend

The [Print Pet](https://github.com/DakotaWolfi/Print-Pet), the receipt printer at the event, sends its state over Bluetooth (`print_station/friend.py`). The collar greets it, and notices when it prints or runs out of paper (`pi/print_friend.py`). Petting is more important, and in stealth the collar does not react.

In return the collar broadcasts its mood, so the LEDs of the Print Pet can play the same animation (`print_station/collar_lights.py` there has the formulas of `90_LEDEngine.ino`; change both together). In stealth it broadcasts "not here". This needs the Bluetooth broker from this repository: `sudo bash pi/services/install-print-friend.sh` installs it, checks it and puts the old one back if something is wrong. The beacon for the PT35 is separate and unchanged.

`print_pet` in `state/status.json` shows what the collar sees.
