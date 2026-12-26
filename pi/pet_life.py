"""Small signs of life: moods when nothing happens, thoughts, greetings, ears that rest.

Pure logic without hardware access. collarpet.py asks, this module answers:
  - it never opens a Bluetooth connection and never sends anything itself
  - thoughts change together with the clock on the display and only every few minutes,
    because every change of an e-paper leaves a faint shadow
  - ear positions stay inside the 3..5 range that active mode always used
"""
import math
import random
import textwrap
from datetime import datetime

THOUGHT_CHARS = 21
THOUGHT_LINES = 2
RETURN_SECONDS = 30 * 60        # somebody away for this long is greeted again
GREETING_GAP = 20.0             # in a crowd, not everybody gets a greeting
GREETING_SECONDS = 15.0
THOUGHT_MINUTES = 5
ATTENTION_GAP = 10.0            # pressing the button quickly counts once
HOWL_SECONDS = 12.0
PET_WINDOW = 45.0               # petting of this time counts together
PETS_LOVELY, PETS_TOO_MUCH = 10, 30     # reports of the ESP32, one per 0.6 s of petting
BOOP_SECONDS = 6.0
BOOP_SPAM_COUNT, BOOP_SPAM_WINDOW = 7, 20.0
PET_BREAK = 20.0                # then it needs a rest
PACK_SECONDS = 45.0             # another howl within this time: a pack
DRIFT_WAIT = (180.0, 420.0)
DRIFT_LENGTH = (20.0, 40.0)

THOUGHTS = {
    "idle": ("Just looking around.", "Tail check. Still there.", "I like it up here.",
             "Counting the seconds.", "Nice neck. Good view.", "Standing guard."),
    "content": ("This is nice.", "All is well.", "Warm and happy."),
    "curious": ("What is that?", "Ooh. Let me see!", "Something smells new.", "Sniff sniff."),
    "searching": ("Anybody out there?", "Where is everyone?", "Looking for friends."),
    "tracking": ("I can hear a signal.", "Following the trail."),
    "happy": ("Best day!", "Wag wag wag!", "Again! Again!"),
    "social": ("So many friends!", "Hello hello hello!", "Everyone smells nice."),
    "smug": ("I am the good one.", "Yes, I am that cute.", "Go on. Admire me."),
    "listening": ("Ears up!", "I like this sound.", "Shh. I am listening."),
    "sleep": ("Zzz...", "Zzz... chasing foxes.", "Five more minutes."),
    "sleepy": ("Yaaawn.", "Is it bedtime yet?", "My eyes are heavy."),
    "annoyed": ("Hmpf.", "Grumble grumble."),
    "suspicious": ("I am watching you.", "Who goes there?"),
    "startled": ("Eep!", "What was THAT?"),
    "overwhelmed": ("A lot is going on.", "Can we find a quiet corner?"),
    "confused": ("Huh?", "Head tilt."),
    "foxfound": ("FOX! FOX! FOX!", "Found you, fox!"),
}
BORED = ("Is it snack time?", "Poke me. I dare you.", "I would chase a ball now.")
NIGHT = ("Late, isn't it?", "The moon is up. Awoo.", "Hackers never sleep.")
MORNING = ("Good morning!", "Stretch... and go.")
BONDED = ("You are my favourite.", "We make a good team.", "I trust you.")
HOWLS = ("AWOOOOOO!", "Awoo! Awoo! AWOOOO!", "AWOOO! I hear you!")
PACK = ("The pack is here! AWOOOO!", "AWOOO! Everybody howl!")
SCRITCHES = ("Mmmh. Scritches.", "Left. No, right. Yes!", "Leg goes thump thump.")
BOOPS = ("Boop!", "Hey! My nose!", "Boop received.", "*sneeze*")
BOOP_SPAM = ("My nose is no button!", "Boop limit reached.")
LOVES_PETTING = ("Never stop!", "Best paws in the world.", "Melting...")
TOO_MUCH = ("Too many pets! My fur!", "Okay, okay! Break, please.", "Pet overload!")
PETTED = ("That feels good.", "More, please.", "Right there. Yes.")

# How long the ears hold one position, and which positions suit the mood.
EAR_STYLE = {
    "sleep": ((20.0, 60.0), ((5, 5), (5, 5), (4, 5))),
    "sleepy": ((12.0, 30.0), ((5, 5), (4, 5), (5, 4))),
    "calm": ((10.0, 30.0), ((4, 4), (5, 5))),
    "content": ((6.0, 16.0), ((4, 4), (5, 5), (4, 5))),
    "curious": ((0.8, 3.0), ((3, 3), (3, 4), (4, 3), (3, 5), (5, 3))),
    "searching": ((1.0, 3.0), ((3, 5), (5, 3), (3, 3))),
    "tracking": ((1.0, 3.0), ((3, 3), (3, 4), (4, 3))),
    "foxfound": ((0.5, 1.5), ((3, 3), (3, 5), (5, 3))),
    "listening": ((2.0, 6.0), ((3, 3), (3, 4), (4, 3))),
    "startled": ((0.5, 2.0), ((3, 3), (5, 5))),
    "happy": ((0.6, 2.0), ((3, 3), (4, 4), (3, 4), (4, 3))),
    "social": ((1.0, 4.0), ((3, 3), (4, 4), (3, 5), (5, 3))),
    "annoyed": ((4.0, 10.0), ((5, 5), (5, 4))),
    "suspicious": ((3.0, 8.0), ((3, 5), (5, 3))),
    "overwhelmed": ((5.0, 12.0), ((5, 5),)),
}
EAR_DEFAULT = ((3.0, 12.0), ((4, 4), (4, 5), (5, 4), (3, 4), (4, 3)))
LIVELY = ("happy", "excited", "foxfound", "social")


def wrap(text):
    return textwrap.wrap(text, THOUGHT_CHARS)[:THOUGHT_LINES]


class PetLife:
    def __init__(self, rng=None):
        self.rng = rng or random.Random()
        self.born = ""
        self.attention_count = 0
        self.last_attention = -math.inf
        self.reaction = ("", "", 0.0)          # mood, reason, until
        self.last_greeting = -math.inf
        self.last_howl = -math.inf
        self.pets = []
        self.pet_break = -math.inf
        self.boops = []
        self.boop_break = -math.inf
        self.event_thought = ("", 0.0)         # text, until
        self.thought = ""
        self.thought_key = None
        self.drift_mood = ""
        self.drift_until = 0.0
        self.next_drift = None
        self.ear_until = 0.0
        self.ear_mood = ""
        self.ear_pose = None
        self.tail_wagging = False
        self.tail_until = 0.0

    # -- memory ---------------------------------------------------------
    def load(self, data, seen_devices):
        data = data if isinstance(data, dict) else {}
        try:
            self.attention_count = max(0, int(data.get("attention_count", 0)))
        except (TypeError, ValueError):
            self.attention_count = 0
        # A pet from before this version is as old as its first memory.
        memories = [str(d.get("first_seen", "")) for d in seen_devices.values() if isinstance(d, dict)]
        dates = [d for d in [str(data.get("born", ""))] + memories if self._date(d)]
        self.born = min(dates, key=self._date) if dates else ""

    def dump(self):
        self.born = self.born or datetime.now().isoformat(timespec="seconds")
        return {"born": self.born, "attention_count": self.attention_count}

    @staticmethod
    def _date(text):
        try:
            date = datetime.fromisoformat(text).date()
        except (TypeError, ValueError):
            return None
        return date if date.year >= 2025 else None   # clock not set yet

    @property
    def bond(self):
        """0..1. Only grows: a pet that is left alone for a while holds no grudge."""
        return 1.0 - math.exp(-self.attention_count / 40.0)

    def days_together(self, today):
        born = self._date(self.born)
        return max(1, (today - born).days + 1) if born else 1

    # -- events ---------------------------------------------------------
    def attention(self, now):
        if now - self.last_attention >= ATTENTION_GAP:
            self.attention_count += 1
        self.last_attention = now
        self._react("happy", "being petted", self.rng.choice(PETTED), now, 10.0 + 8.0 * self.bond)

    def booped(self, now):
        """One tap on the display. Returns True when there is something new to show."""
        if now < max(self.boop_break, self.pet_break):
            return False
        self.boops = [t for t in self.boops if now - t < BOOP_SPAM_WINDOW] + [now]
        if len(self.boops) >= BOOP_SPAM_COUNT:
            self.boops = []
            self.boop_break = now + 10.0
            self._react("annoyed", "too many boops", self.rng.choice(BOOP_SPAM), now, 10.0)
            return True
        again = self.reacting(now)[1] == "booped"
        if again:
            self.reaction = ("startled", "booped", now + BOOP_SECONDS)
            self.event_thought = (self.event_thought[0], now + BOOP_SECONDS)
            return False
        self._react("startled", "booped", self.rng.choice(BOOPS), now, BOOP_SECONDS)
        return True

    def petted(self, now, scritch=False):
        """Somebody pets the collar itself. Returns True when there is something new to show."""
        if now < self.pet_break:
            return False
        self.pets = [t for t in self.pets if now - t < PET_WINDOW] + [now]
        if len(self.pets) >= PETS_TOO_MUCH:
            self.pets = []
            self.pet_break = now + PET_BREAK
            self._react("overwhelmed", "too much petting", self.rng.choice(TOO_MUCH), now, 12.0)
            return True
        if now - self.last_attention >= ATTENTION_GAP:
            self.attention_count += 1
            self.last_attention = now
        lovely = len(self.pets) >= PETS_LOVELY
        reason = "loves petting" if lovely else "getting scritches" if scritch else "being petted"
        seconds = 10.0 + 8.0 * self.bond
        if self.reacting(now)[1] == reason:
            # Same words, only longer: the e-paper does not have to follow every pat.
            self.reaction = ("happy", reason, now + seconds)
            self.event_thought = (self.event_thought[0], now + seconds)
            return False
        self._react("happy", reason, self.rng.choice(LOVES_PETTING if lovely else SCRITCHES if scritch else PETTED), now, seconds)
        return True

    def calm(self):
        self.pets = []
        self.boops = []
        self.reaction = ("", "", 0.0)
        self.event_thought = ("", 0.0)
        self.drift_mood = ""

    def meet(self, name, known, away_seconds, now):
        """Somebody with a badge came near. away_seconds: since the last meeting."""
        if known and away_seconds < RETURN_SECONDS:
            return
        if now - self.last_greeting < GREETING_GAP:
            return
        self.last_greeting = now
        name = "".join(c for c in str(name) if " " <= c <= "~").strip()
        if not name or name.count(":") == 5:         # only a Bluetooth address
            name = "somebody"
        name = name[:16].strip()
        if not known:
            self._react("curious", "somebody new", f"Who is {name}?", now, GREETING_SECONDS)
        elif away_seconds >= 86400:
            self._react("happy", "old friend", f"{name}! I missed you!", now, GREETING_SECONDS)
        else:
            self._react("social", "friend is back", f"Hi again, {name}!", now, GREETING_SECONDS)

    def friend(self, mood, reason, words, now):
        """The Print Pet arrived or has news. Being petted is more important."""
        if self.reacting(now)[0]:
            return
        self._react(mood, reason, words, now, GREETING_SECONDS)

    def howl(self, now):
        """Somebody howls. Returns False while it still answers the howl before."""
        again = now - self.last_howl
        if again < HOWL_SECONDS:
            return False
        self.last_howl = now
        self._react("happy", "howling", self.rng.choice(PACK if again < PACK_SECONDS else HOWLS), now, HOWL_SECONDS)
        return True

    def talk(self, mood, now, seconds):
        """The mood of an answer. The words are on the answer screen."""
        self.reaction = (mood, "talking", now + seconds)

    def _react(self, mood, reason, thought, now, seconds):
        self.reaction = (mood, reason, now + seconds)
        # Words and face end together: one display refresh instead of two.
        self.event_thought = (thought, now + seconds)

    # -- mood -----------------------------------------------------------
    def reacting(self, now):
        mood, reason, until = self.reaction
        return (mood, reason) if mood and now < until else (None, None)

    def drifting(self, now, boredom, hour):
        """Once in a while the mood wanders for a moment, without any cause."""
        if self.next_drift is None:
            self.next_drift = now + self.rng.uniform(*DRIFT_WAIT)
        if self.drift_mood and now < self.drift_until:
            return self.drift_mood, "daydreaming"
        self.drift_mood = ""
        if now >= self.next_drift:
            choices = ["content", "content", "curious", "smug"]
            if boredom >= 0.6:
                choices += ["searching"] * 3
            if hour >= 23 or hour < 6:
                choices += ["sleepy"] * 4
            self.drift_mood = self.rng.choice(choices)
            self.drift_until = now + self.rng.uniform(*DRIFT_LENGTH)
            self.next_drift = self.drift_until + self.rng.uniform(*DRIFT_WAIT)
            return self.drift_mood, "daydreaming"
        return None, None

    # -- thoughts -------------------------------------------------------
    def think(self, now, clock, mood, boredom=0.0, stealth=False, song="", friends=0):
        """The line under the status. New every five minutes or with another mood."""
        if stealth:
            self.thought_key = None
            self.thought = ""
            return ""
        text, until = self.event_thought
        if text and now < until:
            self.thought = text
            self.thought_key = None
            return text
        key = (clock.hour, clock.minute // THOUGHT_MINUTES, mood)
        if key == self.thought_key:
            return self.thought
        lines = list(THOUGHTS.get(mood, THOUGHTS["idle"]))
        if mood in ("idle", "content"):
            days = self.days_together(clock.date())
            lines.append(f"Day {days} with you.")
            if boredom >= 0.6:
                lines += BORED
            if clock.hour >= 23 or clock.hour < 5:
                lines += NIGHT
            elif 6 <= clock.hour < 10:
                lines += MORNING
            if self.bond >= 0.3:
                lines += BONDED
        if song and mood in ("happy", "listening"):
            lines += ["I know this one!"] * 3
        if friends >= 2:
            lines.append(f"{friends} badges near me.")
        self.thought = self.rng.choice([line for line in lines if line != self.thought])
        self.thought_key = key
        return self.thought

    # -- gear -----------------------------------------------------------
    def next_ears(self, mood, now):
        """New ear position, or None while the ears should stay where they are."""
        hold, poses = EAR_STYLE.get(mood, EAR_DEFAULT)
        if now < self.ear_until and mood == self.ear_mood:
            return None
        self.ear_mood = mood
        self.ear_until = now + self.rng.uniform(*hold)
        pose = self.rng.choice(poses)
        if pose == self.ear_pose:
            return None
        self.ear_pose = pose
        return pose

    def tail_wags(self, mood, moving, now):
        """True while wagging. The tail wags for a moment and then rests."""
        if now >= self.tail_until:
            self.tail_wagging = not self.tail_wagging
            lively = mood in LIVELY or moving
            if self.tail_wagging:
                span = (4.0, 9.0) if lively else (2.0, 5.0)
            else:
                span = (0.5, 2.0) if lively else (4.0, 12.0)
            self.tail_until = now + self.rng.uniform(*span)
        return self.tail_wagging
