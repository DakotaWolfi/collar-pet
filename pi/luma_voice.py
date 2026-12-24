#!/usr/bin/env python3
import json, queue, re, threading, time
from pathlib import Path

import luma_talk

try:
    import numpy as np
except Exception:
    np = None

try:
    from vosk import Model, KaldiRecognizer, SetLogLevel
except Exception as e:
    Model = KaldiRecognizer = None
    SetLogLevel = None
    VOSK_IMPORT_ERROR = e
else:
    VOSK_IMPORT_ERROR = None


class LumaVoice:
    SAMPLE_RATE = 16000
    COMMAND_WINDOW_SECONDS = 6.0

    WAKE = "luma"
    # The only question she answers without being called.
    GOOD_GIRL = re.compile(r"\bwho(?:'s| is| was)?(?: (?:a|it|the|my|our|this|such a))? good (?:girl|wolf)\b")
    TOPICS = ("feel", "feeling", "name", "time", "battery", "song", "music", "playing", "joke", "friends")
    FILLERS = ("please", "the", "and", "can", "you", "a", "to", "my", "your", "now")   # ignored in commands
    BEFORE_WAKE = ("hey", "happy", "okay", "oh", "[unk]")     # "hey" is often heard as "happy"
    WAKE_CONFIDENCE = 0.65          # at the start of a sentence
    WAKE_CONFIDENCE_INSIDE = 0.9    # in the middle, and only with something to do after it
    SWITCH_CONFIDENCE = 0.77        # "on" and "off" sound alike

    # The recognizer can only answer with words from its list. With nothing but commands in
    # it, "Luna" became "Luma" and talking nearby became commands. These words give all the
    # other sounds a place to go. Measured in docs/LUMA.md.
    SOUND_ALIKES = tuple("""luna lunar lumen lima llama loom rumor puma human lou lucy luther lumber
        loony lose room movie loser lunatic illuminate volume plumber boomer tumor humor bloom gloom
        blue new uma ruler luke look""".split()) + (
        "loom a", "you ma", "who ma", "lou moss", "lou most", "lou miss", "loo moss", "blue moss",   # Lumos
        "lou moo", "loo moo", "blue moo", "lou mu", "you moo")                                  # Lumu
    COMMON_WORDS = tuple("""the a and is in on it to of that this you i we he she they was be are have
        can do not what with for at will my your me no yes so but if there here about just know like
        think want time good get go see come make take one two all out up down over then them because
        now some would could should really maybe never home water light yesterday later tomorrow cable
        side left right something eat empty only people day night please""".split())

    # Canonical commands understood by CollarPet.
    COMMANDS = (
        "tail happy", "tail home", "tail shy",
        "ears center", "ears perk", "ears relax", "ears left", "ears right",
        "ears twitch", "ears wiggle", "ears listen", "ears tilt", "ears stop",
        "lights on", "lights off", "lights dim", "lights brighter", "lights full",
        "stealth on", "stealth off",
        "attention", "wake up", "calm down", "status",
        "haptic feedback on", "haptic feedback off",
        "ears react on", "ears react off", "ears music on", "ears music off",
        "connect tail", "connect ears", "connect gear",
        "display test", "refresh display",
        "vu mode auto", "vu mode always", "vu mode off",
        "song matcher auto", "song matcher on", "song matcher off",
        "gear vu on", "gear vu off",
    )

    # Acoustic / word-order variants that Vosk may produce.
    ALIASES = {
        "happy tail": "tail happy",
        "home tail": "tail home",
        "shy tail": "tail shy",

        "center ears": "ears center",
        "perk ears": "ears perk",
        "perky ears": "ears perk",
        "relax ears": "ears relax",
        "left ears": "ears left",
        "right ears": "ears right",
        "twitch ears": "ears twitch",
        "wiggle ears": "ears wiggle",
        "listen ears": "ears listen",
        "tilt ears": "ears tilt",
        "stop ears": "ears stop",

        "light on": "lights on",
        "light off": "lights off",
        "dim lights": "lights dim",
        "dim light": "lights dim",
        "lights darker": "lights dim",
        "brighter lights": "lights brighter",
        "bright lights": "lights brighter",
        "lights bright": "lights brighter",
        "full lights": "lights full",
        "full light": "lights full",

        "haptic on": "haptic feedback on",
        "haptic off": "haptic feedback off",
        "feedback on": "haptic feedback on",
        "feedback off": "haptic feedback off",

        "ear react on": "ears react on",
        "ear react off": "ears react off",
        "ears reaction on": "ears react on",
        "ears reaction off": "ears react off",
        "ear music on": "ears music on",
        "ear music off": "ears music off",
        "music ears on": "ears music on",
        "music ears off": "ears music off",
        "tail connect": "connect tail",
        "connect ear": "connect ears",
        "ear connect": "connect ears",
        "ears connect": "connect ears",
        "gear connect": "connect gear",
        "active gear on": "gear vu on",
        "active gear off": "gear vu off",
        "vu gear on": "gear vu on",
        "vu gear off": "gear vu off",
        "music gear on": "gear vu on",
        "music gear off": "gear vu off",

        "stealth mode": "stealth on",
        "stealth mode on": "stealth on",
        "stealth mode off": "stealth off",
        "display refresh": "refresh display",
        "refresh screen": "refresh display",
        "clean display": "refresh display",
        "clean screen": "refresh display",
        # "view" sounds the same as "VU".
        **{f"{vu} {said}": f"vu mode {mode}" for vu in ("vu", "view", "vu mode", "view mode", "vu meter")
           for said, mode in (("auto", "auto"), ("automatic", "auto"), ("always", "always"),
                              ("always on", "always"), ("on", "always"), ("off", "off"))},
        "song matcher out": "song matcher auto",        # how the model often hears "auto"
        "view mode out": "vu mode auto",
        **{f"{name} {mode}": f"song matcher {mode}" for mode in ("auto", "on", "off")
           for name in ("song matching", "song detection", "song recognition", "music matcher")},
    }

    def __init__(self, model_path, callback, wake_callback=None, min_confidence=0.55, log=None, log_all=None):
        self.model_path = Path(model_path)
        self.callback = callback
        self.wake_callback = wake_callback
        self.min_confidence = float(min_confidence)
        self.log = log or print
        self.log_all = log_all or (lambda: False)     # also log what was not meant for Luma

        self._q = queue.Queue(maxsize=48)
        self._stop = threading.Event()
        self._thread = None

        self.ready = False
        self.last_error = ""
        self.last_text = ""
        self.last_confidence = 0.0
        self.last_command_time = 0.0
        self.last_wake_time = 0.0
        self.command_window_until = 0.0
        self._filter = None
        self._tail = None
        self._switch = ""             # "lights", while waiting for a clear "on" or "off"
        self._may_ask = False
        self.dropped_chunks = 0

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._worker, name="luma-vosk", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        try:
            self._q.put_nowait(None)
        except queue.Full:
            pass
        if self._thread:
            self._thread.join(timeout=2.0)
        self.ready = False

    def _resample(self, x, rate):
        """To 16 kHz. Without the low-pass, hiss above 8 kHz would be folded into the speech."""
        if rate == self.SAMPLE_RATE:
            return x
        if rate > 0 and rate % self.SAMPLE_RATE == 0:
            step = rate // self.SAMPLE_RATE
            if self._filter is None or self._filter[0] != step:
                n = np.arange(16 * step) - (16 * step - 1) / 2
                taps = np.sinc(n * 0.9 / step) * np.hamming(len(n))
                self._filter = (step, (taps / taps.sum()).astype(np.float32))
                self._tail = np.zeros(len(n) - 1, dtype=np.float32)
            taps = self._filter[1]
            x = np.concatenate([self._tail, x])
            count = max(0, (len(x) - len(taps)) // step + 1)
            self._tail = x[count * step:]
            return np.convolve(x, taps, "valid")[::step][:count] if count else x[:0]
        out_len = max(1, int(round(len(x) * self.SAMPLE_RATE / max(1, rate))))
        src = np.arange(len(x), dtype=np.float32)
        dst = np.linspace(0, max(0, len(x)-1), out_len, dtype=np.float32)
        return np.interp(dst, src, x).astype(np.float32)

    def feed_float(self, samples, input_rate):
        if not self.ready or np is None or samples is None or len(samples) < 1:
            return

        y = self._resample(np.asarray(samples, dtype=np.float32), int(input_rate))
        if not len(y):
            return

        pcm = (np.clip(y, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()

        try:
            self._q.put_nowait(pcm)
        except queue.Full:
            try:
                self._q.get_nowait()
            except queue.Empty:
                pass
            try:
                self._q.put_nowait(pcm)
            except queue.Full:
                self.dropped_chunks += 1

    @staticmethod
    def _norm(text):
        return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", str(text).lower())).strip()

    def _canonical_command(self, text):
        t = self._norm(text)
        for t in (t, " ".join(w for w in t.split() if w not in self.FILLERS)):
            if t in self.COMMANDS:
                return t
            if t in self.ALIASES:
                return self.ALIASES[t]
        return None

    def _match(self, words):
        """(command, confidence) for the words after the wake word, or (None, confidence)."""
        words = [(w, c) for w, c in words if w != "[unk]"]
        if not words:
            return None, 0.0
        text = " ".join(w for w, _ in words)
        confidence = sum(c for _, c in words) / len(words)
        command = self._canonical_command(text)
        if command:
            if confidence < self.min_confidence:
                return None, confidence
            if words[-1][0] in ("on", "off") and words[-1][1] < self.SWITCH_CONFIDENCE:
                return "ask on or off", confidence
            return command, confidence
        # Questions do no harm, so one lost or wrong word is fine.
        heard = text.split()
        best, best_score = None, 0.0
        for question, phrases in luma_talk.QUESTIONS.items():
            for phrase in phrases:
                wanted = phrase.split()
                common = sum(min(heard.count(w), wanted.count(w)) for w in set(wanted))
                score = 2.0 * common / (len(heard) + len(wanted))
                # "what song is it" is about the song, not about the time.
                score += 0.1 * sum(w in heard for w in wanted if w in self.TOPICS)
                if (common >= 2 or phrase == text) and score > best_score:
                    best, best_score = question, score
        if best and best_score >= 0.7 and confidence >= self.min_confidence:
            return "ask " + best, confidence
        return None, confidence

    def interpret(self, words, window_open):
        """words: [(word, confidence)] of one utterance. Returns (wake, command, confidence)."""
        if self.GOOD_GIRL.search(" ".join(w for w, _ in words)):
            sure = min(c for w, c in words if w in ("who", "who's", "good", "girl", "wolf"))
            if sure >= 0.7:
                return False, "ask good girl", sure
        if words[0][0] == "uma" and words[0][1] >= 0.95:        # the L gets lost now and then
            words = [(self.WAKE, words[0][1])] + list(words[1:])
        for i, (word, confidence) in enumerate(words):
            if word != self.WAKE:
                continue
            rest = [w for w in words[i + 1:] if w[0] != self.WAKE]
            command, sure = self._match(rest)
            at_start = all(w in self.BEFORE_WAKE for w, _ in words[:i])
            if at_start and confidence >= self.WAKE_CONFIDENCE:
                if command is None and any(c >= 0.7 for w, c in rest if w != "[unk]"):
                    command = "ask huh"
                return True, command, sure or confidence
            if confidence >= self.WAKE_CONFIDENCE_INSIDE and command:
                return True, command, sure
            return False, None, confidence
        if window_open:
            command, sure = self._match(words)
            return False, command or "ask huh", sure
        return False, None, 0.0

    def grammar(self):
        phrases = set(self.COMMANDS) | set(self.ALIASES)
        for questions in luma_talk.QUESTIONS.values():
            phrases.update(questions)
        return sorted({self.WAKE, "hey " + self.WAKE, "okay " + self.WAKE, "[unk]", *phrases,
                       *(f"{self.WAKE} {p}" for p in phrases), *(f"{p} please" for p in self.COMMANDS), *self.SOUND_ALIKES, *self.COMMON_WORDS})

    def _open_command_window(self):
        now = time.monotonic()
        self.command_window_until = now + self.COMMAND_WINDOW_SECONDS
        if now - self.last_wake_time >= 0.8:
            self.last_wake_time = now
            self.log(f"[LUMA] wake word detected; listening {self.COMMAND_WINDOW_SECONDS:.0f}s")
            if self.wake_callback is not None:
                try:
                    self.wake_callback()
                except Exception as e:
                    self.log(f"[LUMA] wake callback failed: {e}")

    def handle(self, words):
        """One finished utterance."""
        now = time.monotonic()
        window_open = now <= self.command_window_until
        wake, command, confidence = self.interpret(words, window_open)
        self.last_text = " ".join(w for w, _ in words)
        self.last_confidence = confidence
        if command == "ask on or off":
            self._switch = " ".join(w for w, _ in words if w not in (self.WAKE, "[unk]", "on", "off"))
        elif window_open and self._switch and words[-1][0] in ("on", "off") and command == "ask huh":
            command = self._canonical_command(f"{self._switch} {words[-1][0]}") or command
        if wake or window_open or self.log_all():       # other talk nearby is not written to the log
            heard = " ".join(f"{w}({c:.0%})" for w, c in words)
            self.log(f"[LUMA] heard {heard} -> {command or ('wake' if wake else 'nothing')}")
        if wake:
            self._open_command_window()
            self._may_ask = True
        if command == "ask huh":
            # Once per call, and then there is time to repeat it without the name.
            # More often would turn a noisy room into an endless conversation.
            if not self._may_ask:
                return
            self._may_ask = False
            self.command_window_until = now + self.COMMAND_WINDOW_SECONDS
            command = "ask huh|" + " ".join("..." if w == "[unk]" else w for w, _ in words if w != self.WAKE)
        if command is None or now - self.last_command_time < 0.6:
            return
        self.last_command_time = now
        if command != "ask on or off" and not command.startswith("ask huh"):
            self.command_window_until = 0.0
            self._switch = ""
        self.callback(command, confidence)

    def _worker(self):
        if VOSK_IMPORT_ERROR is not None:
            self.last_error = f"vosk unavailable: {VOSK_IMPORT_ERROR}"
            self.log(f"[LUMA] {self.last_error}")
            return
        if np is None:
            self.last_error = "numpy unavailable"
            self.log("[LUMA] numpy unavailable")
            return
        if not self.model_path.is_dir():
            self.last_error = f"model missing: {self.model_path}"
            self.log(f"[LUMA] {self.last_error}")
            return

        try:
            if SetLogLevel is not None:
                SetLogLevel(-1)

            model = Model(str(self.model_path))

            rec = KaldiRecognizer(model, self.SAMPLE_RATE, json.dumps(self.grammar()))
            rec.SetWords(True)

            self.ready = True
            self.log(
                f"[LUMA] ready, two-stage wake mode, "
                f"window={self.COMMAND_WINDOW_SECONDS:.0f}s, commands={len(self.COMMANDS)}"
            )

            while not self._stop.is_set():
                try:
                    pcm = self._q.get(timeout=0.25)
                except queue.Empty:
                    continue

                if pcm is None:
                    break

                if not rec.AcceptWaveform(pcm):
                    continue

                result = json.loads(rec.Result() or "{}")
                words = [(w["word"], float(w.get("conf", 0.0))) for w in result.get("result") or []]
                if words:
                    self.handle(words)

        except Exception as e:
            self.last_error = str(e)
            self.log(f"[LUMA] recognizer failed: {e}")
        finally:
            self.ready = False
