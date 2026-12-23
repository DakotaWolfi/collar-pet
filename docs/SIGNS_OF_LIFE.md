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
- Thoughts change together with the clock. In a simulated quiet evening the display changes about 80 times per hour instead of 60.
- Stealth hides thoughts and greetings.
- With PetMind in `LIVE` mode the neural network chooses the mood. Petting and greetings interrupt it for a few seconds. Music and wandering moods only step in while the network says idle (music also when sleepy), which is about nine times out of ten on the collar.
- Age, bond and the badges that were met are stored in `state/pet_memory.json`.

Switch everything off with `COLLARPET_LIFE=0` in the environment of the service.
