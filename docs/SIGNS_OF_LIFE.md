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

A quick refresh only drives the pixels that differ between the new and the *previous* picture in the controller. The program has to deliver both. Up to 9.10.1 the previous picture was never updated, so old lines stayed visible, and a changing face made that obvious.

- Mood, thought, song, stealth and a lost link are shown after two seconds. Everything else waits and is collected for 15 seconds. The activity (resting, active) never causes a refresh, it changes together with the next one.
- Values that are not on the screen no longer cause a refresh, and an identical picture is not sent.
- After six quick refreshes the next new face comes with a full, flashing refresh that cleans the panel. After twelve, any change does. At most every two minutes.
