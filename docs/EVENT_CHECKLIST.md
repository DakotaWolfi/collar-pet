# Event checklist

For taking CollarPet to an event such as 40C3. Do the first part at home, with time to spare.

## At home

1. Keep a copy of the files that work now: `/home/jenna/collarpet/` on the Orange Pi, and the old firmware files for the collar and the remotes.
2. `python tools/make_lora_key.py`, once.
3. Flash the collar (`esp32/collarpet_esp32`, **USB CDC On Boot: Enabled**) and **all** remotes (`remote/collarpet_remote`). Old remotes cannot hear the new channel.
4. Check that the runtime on the Orange Pi is not newer than the one these changes are based on. This must print `9.5.8-audio-speech-gate` (or a `9.7` version, if it was already updated): `grep -m1 '^VERSION' /home/jenna/collarpet/collarpet.py`
5. Copy `pi/collarpet.py`, `pi/lora_link.py`, `pi/music_feel.py`, `pi/music_detect.py`, `pi/howl_detect.py`, `pi/pet_life.py`, `pi/print_friend.py`, `pi/wolf_face.py`, `pi/epaper_panel.py`, `pi/luma_voice.py`, `pi/luma_talk.py`, `pi/epaper_stress.py`, `pi/epaper_driver_v2.py` and `pi/epaper_driver_v4.py` to the Orange Pi, create `state/rgb_collar_address` (see `pi/services/README.md`) and restart the runtime.
6. Check on the collar display: `L` in the top line means that remotes are connected over LoRa.

## Test

- [ ] FIND from every remote
- [ ] RGB collar panel connects and shows mood and song
- [ ] Stealth on and off
- [ ] A tail move and an ear action
- [ ] "Luma, active gear on", then play music: tail and ears move with it. Watch the first minutes that nothing pulls or gets stuck
- [ ] Tail active mode (it never worked before this version)
- [ ] VU meter: play music, change the theme, restart the runtime, the theme is still set
- [ ] Restart only the ESP32: the link returns within seconds
- [ ] Stop the runtime: remotes show `BRAIN OFFLINE`, FIND still works
- [ ] Emergency link: with the runtime running, connect the USB cable between the Orange Pi and the ESP32. It takes over only when the UART fails
- [ ] Reboot other remotes
- [ ] Shutdown from a remote, then from the PT35: all remotes switch off too
- [ ] An evening of normal use: temperature at the neck, and how long the battery lasts

## Take along

- USB cable for the emergency link, and one to flash the ESP32 and the remotes
- A laptop with this repository, the key files, and both firmwares already built once, so that no downloads are needed
- Spare LoRa antenna, power bank, small screwdriver, tape

## At the event

- FLASHBANG is limited to three flashes per second, but bright flashes still bother people in a crowd. Ask first.
- The collar has a microphone for music and voice commands. Audio is processed on the Orange Pi and not recorded, but say so when somebody asks.
- `events.jsonl` and `pet_memory.json` remember the badges and beacons that were seen, with name and time.
