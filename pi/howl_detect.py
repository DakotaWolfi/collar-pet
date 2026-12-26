"""Hears a howl: one voice, held in one breath, that glides up or down.

Talking breaks off after a moment, a fan or a whistle on one note does not glide,
and a melody goes up and down in steps. A howl is a long, clear tone with a slow bend.
"""
import math
from collections import deque

import numpy as np


class HowlDetector:
    FFT = 2048
    LOW_HZ, HIGH_HZ = 85.0, 1100.0     # the pitch itself, from a deep voice to a small wolf
    CLEAR = 0.80                # how periodic the sound is, 1.0 is a perfect tone
    LOUD_DBFS = -48.0
    ABOVE_ROOM_DB = 8.0
    JUMP = 3.0                  # semitones between two chunks; more is a new sound
    GAP_SECONDS = 0.10
    SECONDS, SECONDS_MUSIC = 1.6, 1.9
    LONGEST = 12.0              # no lungs last longer, that is a siren
    GLIDE = 1.8                 # semitones between the lowest and the highest part
    TURN, TURN_SHARE = 1.0, 0.5 # a bend back by this much, or by half of the glide, is a turn
    TURNS = 1                   # up, hold, down; a long howl may turn once more
    MISSED_SECONDS = 1.4        # a long sound that was no howl is worth a line in the log
    PAUSE = 4.0                 # one howl is reported once

    def __init__(self, rate=48000, hop=1536):
        self.rate, self.dt = rate, hop / rate
        self.buffer = np.zeros(self.FFT)
        self.window = np.hanning(self.FFT)
        freqs = np.fft.rfftfreq(2 * self.FFT, 1.0 / rate)
        self.band = (freqs >= 75.0) & (freqs <= 3000.0)
        self.short, self.long = int(rate / self.HIGH_HZ), int(rate / self.LOW_HZ)
        self.fade = np.fft.irfft(np.abs(np.fft.rfft(self.window, 2 * self.FFT)) ** 2)[:self.long + 2]
        self.fade = self.fade / self.fade[0]
        self.levels = deque(maxlen=max(1, round(10.0 / self.dt)))
        self.track = []             # pitch in semitones, one value per chunk
        self.gap = 0
        self.since = 1e9
        self.sound = []             # (pitch, clear, dbfs) of everything loud, for the log
        self.hush = 0
        self.missed = ""
        self.seconds = self.glide = self.hz = 0.0   # of the last howl

    def pitch(self, samples):
        """Pitch in Hz and how clear it is."""
        samples = samples[-self.FFT:]
        self.buffer = np.concatenate([self.buffer[samples.size:], samples])
        power = np.abs(np.fft.rfft(self.buffer * self.window, 2 * self.FFT)) ** 2
        same = np.fft.irfft(power * self.band)[:self.long + 2]
        if same[0] <= 1e-15:
            return 0.0, 0.0
        same = same / same[0] / self.fade
        part = same[self.short:self.long + 1]
        tops = np.flatnonzero((part >= same[self.short - 1:self.long]) & (part > same[self.short + 1:self.long + 2]))
        if not tops.size:
            return 0.0, 0.0
        best = part[tops].max()
        lag = int(tops[np.argmax(part[tops] >= 0.92 * best)]) + self.short   # not an octave too low
        a, b, c = same[lag - 1:lag + 2]
        bend = a - 2 * b + c
        return self.rate / (lag + (0.5 * (a - c) / bend if bend else 0.0)), float(b)

    def update(self, samples, dbfs, music=False):
        """One chunk of sound. Returns True once, while the howl is still going on."""
        self.since += self.dt
        hz, clear = self.pitch(samples)
        room = float(np.percentile(self.levels, 25)) if self.levels else -60.0
        self.levels.append(dbfs)
        note = 12.0 * math.log2(hz / 100.0) if hz > 0 else 0.0
        loud = dbfs >= max(self.LOUD_DBFS, min(-20.0, room + self.ABOVE_ROOM_DB))
        self._remember(loud, hz, clear, dbfs)
        good = clear >= self.CLEAR and loud
        if good and self.track and abs(note - self.track[-1]) > self.JUMP * (self.gap + 1):
            for octave in (-12.0, 12.0):        # the tracker slipped, not the voice
                if abs(note + octave - self.track[-1]) <= self.JUMP:
                    note += octave
                    break
            else:
                good = False
        if not good:
            self.gap += 1
            if self.gap * self.dt > self.GAP_SECONDS:
                self.track = []
            return False
        self.gap = 0
        self.track.append(note)
        if self.since < self.PAUSE or not self._howl(music):
            return False
        self.since = 0.0
        return True

    def _remember(self, loud, hz, clear, dbfs):
        """Describes a long sound that was not taken for a howl. Numbers only, no recording."""
        self.missed = ""
        if loud:
            self.hush = 0
            self.sound.append((hz, clear, dbfs))
            return
        self.hush += 1
        if not self.sound or self.hush * self.dt <= self.GAP_SECONDS:
            return
        sound, self.sound = self.sound, []
        seconds = len(sound) * self.dt
        if self.MISSED_SECONDS <= seconds <= self.LONGEST and self.since > seconds + 1.0:
            curve = " ".join(f"{h:.0f}" if c >= self.CLEAR else f"({h:.0f})" for h, c, _ in sound[::3])
            clear = sum(c for _, c, _ in sound) / len(sound)
            self.missed = f"{seconds:.1f}s clear={clear:.2f} {max(d for *_, d in sound):.0f}dBFS Hz: {curve[:400]}"

    def _howl(self, music):
        seconds = len(self.track) * self.dt
        if not (self.SECONDS_MUSIC if music else self.SECONDS) <= seconds <= self.LONGEST:
            return False
        track = np.convolve(self.track, np.ones(3) / 3.0, mode="valid")
        low, high = np.percentile(track, (1, 99))
        if high - low < self.GLIDE:
            return False
        if self._turns(track, max(self.TURN, self.TURN_SHARE * (high - low))) > self.TURNS + (seconds >= 2.0):
            return False
        if self._melody(track):
            return False
        self.seconds, self.glide, self.hz = seconds, high - low, 100.0 * 2 ** (float(np.median(track)) / 12.0)
        return True

    def _melody(self, track):
        """The voice rests on a note, jumps, and rests on another one. A howl slides."""
        still, last, end, i = max(3, round(0.2 / self.dt)), None, 0, 0
        while i + still <= track.size:
            stop = i + still
            if np.ptp(track[i:stop]) > 0.5:
                i += 1
                continue
            while stop < track.size and abs(track[stop] - np.median(track[i:stop])) <= 0.4:
                stop += 1
            note = float(np.median(track[i:stop]))
            if last is not None and abs(note - last) >= 0.7:
                between = track[max(0, end - 3):i + 3]
                if between.size > 5 and np.abs(between[5:] - between[:-5]).max() >= 0.7 * abs(note - last):
                    return True
            last, end, i = note, stop, stop
        return False

    def _turns(self, track, size):
        turns, way, top, bottom = 0, 0, track[0], track[0]
        for note in track:
            top, bottom = max(top, note), min(bottom, note)
            if way >= 0 and top - note >= size:
                turns += way > 0
                way, bottom = -1, note
            elif way <= 0 and note - bottom >= size:
                turns += way < 0
                way, top = 1, note
        return turns
