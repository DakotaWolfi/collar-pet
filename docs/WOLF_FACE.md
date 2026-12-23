# The parametric wolf

![All faces](images/collarpet-wolf-faces.png)

`pi/wolf_face.py` draws the wolf from movable parts. The shapes were traced from the main wolf (`pi/assets/wolves/wolf_idle.png`), so it is the same character, but every part can move.

| Part | Settings |
|---|---|
| Ears | `ear_left`, `ear_right` in degrees, `ear_length` |
| Eyes | `eyes`: open, closed, joy, spiral, star, heart. `lid`, `lid_tilt`, `pupil`, `look_x`, `look_y`, `wink` |
| Brows | `brow_left`, `brow_right`, `brow_tilt` |
| Mouth | `mouth`: line, open, o, wave. `smile`, `smirk`, `mouth_open` |
| Head | `tilt`, `turn` |
| Symbol | `symbol`: zzz, ?, !, note, heart, bolt, dots |

## A new face

Add a line to `FACES`, then look at the result. This works on any PC with Python and Pillow:

```bash
python pi/wolf_face.py faces.png
```

```python
"proud": Face(lid=0.2, smile=0.8, ear_left=-8, ear_right=-8, tilt=-4),
```

A face with the name of a mood is used for that mood. `REASONS` connects a face to a special moment, for example being petted.

## On the display

- The expression varies a little with each new thought, so it needs no e-paper refreshes of its own.
- If drawing fails, the finished picture is shown instead. `COLLARPET_FACES=drawings` always uses the pictures.
- The remotes (from 5.4.0) have the same faces as bitmaps. After changing `FACES`, run `python tools/make_remote_faces.py` and flash them.
- The shutdown and reboot screens still use the finished pictures.
