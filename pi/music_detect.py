"""Hears whether there is music, no matter how loud it is.

Notes hold their pitch for a moment, again and again. Voices glide, noise has no
pitch, and the tones of a fan or a power supply never stop. So this counts tones
that stay on one frequency for about a quarter of a second, but not forever.
(Idea: "continuous frequency activation", Seyerlehner et al., 2007.)
"""
from collections import deque

import numpy as np


class MusicDetector:
    FFT = 4096
    LOW_HZ, HIGH_HZ = 150.0, 5000.0
    PEAK_DB = 7.0               # a tone stands out this much from its surroundings
    NARROW_DB = 3.0             # and is a narrow peak, not a hill
    NOTE_SECONDS = 0.25
    HUM_SHARE = 0.5             # tones that are there nearly all the time are no notes
    HUM_SECONDS = 5.0
    WINDOW_SECONDS = 3.0
    ENTER, STAY = 2.6, 1.9      # steady tones at the same time, average of the window
    NEW_NOTES = 8               # in the window, without its busiest half second
    ENTER_SECONDS = 1.0
    LEAVE_SECONDS = 6.0         # a break or a solo voice does not end the music
    SILENCE_SECONDS = 2.5
    QUIET_DBFS = -64.0          # soft music from a phone across the table is at -60
    VOICE_DB = 10.0             # somebody talks over the music: this much louder, with fewer notes
    VOICE_SECONDS = 1.5         # after a word the notes need a moment to show again
    VOICE_LONGEST = 20.0        # then the music has to prove itself in spite of the voice

    def __init__(self, rate=48000, hop=1536):
        self.dt = hop / rate
        self.buffer = np.zeros(self.FFT)
        self.window = np.hanning(self.FFT)
        freqs = np.fft.rfftfreq(self.FFT, 1.0 / rate)
        self.band = np.flatnonzero((freqs >= self.LOW_HZ) & (freqs <= self.HIGH_HZ))
        n = self.band.size
        self.run = np.zeros(n, dtype=np.int32)
        self.missed = np.zeros(n, dtype=np.int32)
        self.share = np.zeros(n)
        self.steady = deque(maxlen=max(1, round(self.WINDOW_SECONDS / self.dt)))
        self.fresh = deque(maxlen=self.steady.maxlen)
        self.note = max(2, round(self.NOTE_SECONDS / self.dt))
        self.music = False
        self.score = 0.0
        self.above = self.below = self.silent = 0.0
        self.reason = ""
        self.levels = deque(maxlen=max(1, round(10.0 / self.dt)))
        self.level = -60.0          # loudness without the voices on top
        self.talking = False        # right now something louder covers the music
        self.since_voice = self.since_notes = 1e9
        self.talked = 1e9
        self.usual = 0.0            # notes at the same time without a voice
        self.voices = deque(maxlen=max(1, round(0.7 / self.dt)))

    def update(self, samples, dbfs):
        """One chunk of sound. Returns True while there is music."""
        samples = samples[-self.FFT:]
        self.buffer = np.concatenate([self.buffer[samples.size:], samples])
        spectrum = np.abs(np.fft.rfft(self.buffer * self.window))[self.band]
        level = 20.0 * np.log10(spectrum + 1e-9)
        total = np.cumsum(np.concatenate([[0.0], np.pad(level, 20, mode="edge")]))
        around = (total[41:] - total[:-41]) / 41.0
        beside = np.pad(level, 1, mode="edge")
        tone = (level - around > self.PEAK_DB) & (level >= np.maximum(beside[:-2], beside[2:]) - self.NARROW_DB)

        self.share += (tone - self.share) * (self.dt / self.HUM_SECONDS)
        self.missed = np.where(tone, 0, self.missed + 1)
        self.run = np.where(self.missed <= 1, self.run + 1, 0)
        share = np.pad(self.share, 1)       # the tones of a fan flutter between neighbours
        hum = np.maximum(np.maximum(share[:-2], share[2:]), self.share) > self.HUM_SHARE
        notes = (self.run >= self.note) & ~hum
        self.steady.append(int(notes.sum()))
        self.fresh.append(int((notes & (self.run == self.note) & (self.missed == 0)).sum()))
        self.score = sum(self.steady) / self.steady.maxlen

        self.levels.append(dbfs)
        self.level = float(np.percentile(self.levels, 35))
        # A voice covers many of the notes. When the music itself gets louder, they stay.
        voice = dbfs > self.level + self.VOICE_DB and self.steady[-1] < max(self.ENTER, 0.75 * self.usual)
        if not self.talking:
            self.usual += (self.steady[-1] - self.usual) * (self.dt / 4.0)
        self.since_voice = 0.0 if voice else self.since_voice + self.dt
        self.voices.append(voice)           # a drum is loud too, but short
        if sum(self.voices) >= 0.35 * self.voices.maxlen:
            self.talked = 0.0
        else:
            self.talked += self.dt
        self.talking = self.talked < 0.7    # also between the words
        self.since_notes = 0.0 if self.score >= self.STAY else self.since_notes + self.dt
        covered = self.since_voice < self.VOICE_SECONDS and self.since_notes < self.VOICE_LONGEST

        self.silent = self.silent + self.dt if dbfs < self.QUIET_DBFS else 0.0
        self.above = self.above + self.dt if self.score >= self.ENTER and self._keeps_changing() else 0.0
        if self.score >= self.STAY:
            self.below = 0.0
        elif not covered:
            self.below += self.dt
        if self.music:
            if self.silent >= self.SILENCE_SECONDS or self.below >= self.LEAVE_SECONDS:
                self.reason = "silence" if self.silent >= self.SILENCE_SECONDS else "no notes"
                self.music = False
        elif self.above >= self.ENTER_SECONDS and self.silent < 0.5:
            self.music = True
        return self.music

    def _keeps_changing(self):
        """Notes keep starting. A machine that is switched on brings all its tones at once."""
        fresh, part = list(self.fresh), max(1, self.fresh.maxlen // 6)
        parts = sorted(sum(fresh[i:i + part]) for i in range(0, part * 6, part))
        return sum(parts[:-1]) >= self.NEW_NOTES
