# Using the NPU of the Orange Pi

> **Status:** not used yet. This page explains what the NPU can and cannot do for CollarPet.

The **Orange Pi Zero 3W** has an Allwinner **A733**: two fast Cortex-A76 cores, six efficient Cortex-A55 cores and an NPU rated at up to 3 TOPS ([CNX Software](https://www.cnx-software.com/2026/04/15/orange-pi-zero-3w-an-allwinner-a733-sbc-in-raspberry-pi-zero-form-factor/)). An NPU only runs neural networks that were converted for it. It does not speed up ordinary programs.

## What it would do for today's work

| Work | Neural network? | Gain from the NPU |
|---|---|---|
| Song recognition (FFT, fingerprints, table search) | no | none |
| Luma voice commands (Vosk / Kaldi) | partly, but inside Vosk, which runs on the CPU | none without a different speech recogniser |
| PetMind V0.3 (28 values, 16 steps, 1.4 MB) | yes | none worth having: about 0.12 ms per run on a desktop PC, needed twice per second |
| E-paper, Bluetooth, LoRa link | no | none |

So the NPU is not a boost for what the collar does today. It is room for **new senses**.

## What it is good for

1. **Hearing what happens, not only music.** A small sound classifier (YAMNet class) can tell laughter, applause, cheering, barking or a siren from the microphone that is already there. The pet could perk up when somebody laughs. Best first candidate: no new hardware. A model of this size may well run on one CPU core, so try it there first and move it to the NPU only if the measured load or heat says so.
2. **A better ear for "Luma"**: a trained wake-word network instead of the restricted Vosk grammar.
3. **Seeing**, if a camera is ever fitted. This is the kind of work that really needs an NPU. A camera on a collar in a crowd also needs people's consent.

## How a model gets there

According to the [Radxa documentation for the same chip](https://docs.radxa.com/en/cubie/a7z/app-dev/npu-dev/cubie-acuity-usage):

1. On an x86 PC, the ACUITY toolkit (a Docker container) imports the model. ONNX is supported.
2. Choose NPU version `v3` for the A733, then quantise. In Radxa's example `uint8` gave a wrong answer, while `pcq` (int8 per channel) and `int16` agreed with the original. Always compare with the original.
3. Export produces `network_binary.nb`. Copy it to the board and run it with `vpm_run` or the awnn library.

## What is unknown

- Whether a model really runs. The system image on the collar has the driver (`/dev/vipcore`, kernel 6.6.98-sun60iw2) and the library `libVIPhal.so`; the test program `vpm_run` is missing. Check with `python3 npu_check.py` ([tools/npu_check.py](../tools/npu_check.py)). It only reads.
- Speed and heat on the real board. The sources above give no measured times.
- Kernel support: the NPU depends on the manufacturer's kernel, so do not change the image of a working collar for this. Use a second SD card.
