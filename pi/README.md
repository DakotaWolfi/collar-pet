# CollarPet Orange Pi Runtime

This folder contains the latest synced Orange Pi runtime source from the `temp resurces/current/collar pet` bundle.

## Main entry point

- `collarpet.py`

## Additional runtime modules

- `collarpet_ble_client.py`
- `lora_link.py` (required by `collarpet.py`, copy both to the Orange Pi)
- `music_feel.py` (required by `collarpet.py`: how tail and ears move to music)
- `luma_voice.py`, `luma_talk.py` (what Luma hears and answers, see `docs/LUMA.md`)
- `print_friend.py` (required by `collarpet.py`: notices the Print Pet)
- `music_detect.py` (required by `collarpet.py`: hears whether there is music)
- `howl_detect.py` (used by `collarpet.py`: hears somebody howl)
- `epaper_stress.py` (required by `collarpet.py`: stress test of the display)
- `epaper_panel.py` (required by `collarpet.py`: owns the e-paper and knows every pixel)
- `wolf_face.py` (required by `collarpet.py`: draws the wolf from movable parts)
- `pet_life.py` (required by `collarpet.py`: thoughts, greetings, wandering moods)
- `iledcolor_collar.py` (required by `collarpet.py`: RGB collar panel)
- `luma_voice.py`
- `songlib.py`
- `epaper_driver_select.py`
- `epaper_driver_v2.py`
- `epaper_driver_v4.py`
- `brain/petmind_nn_v0_1.py`
- `brain/petmind_nn_v0_3.py`
- `brain/petmind_schema_v0_3.py`
- `brain/petmind_v0_3.onnx`
- `brain/petmind_v0_3.pt`
- `assets/wolves/*.png`

## Python dependencies (runtime)

- `numpy`
- `pyserial`
- `Pillow`
- `bleak` (when not using the local BLE broker)
- `vosk` (voice commands)
- `waveshare-epaper` / Waveshare `waveshare_epd` module for your panel

## External resources expected by the runtime

- Song DB at `/home/jenna/collarpet/songdb`
- Voice model at `/home/jenna/collarpet/models/vosk-model-small-en-us-0.15`
- Runtime state and logs under `/home/jenna/collarpet/state` and `/home/jenna/collarpet/logs`

These external resources are currently not versioned in Git.
