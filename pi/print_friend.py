"""The Print Pet (receipt printer at the event) as a friend of the collar.

Pure logic without hardware access. Both pets only broadcast two bytes each, they never
connect. The other half is print_station/friend.py in the Print-Pet repository.
"""
import math
import random

VERSION = 1
PRINT_UUID = "8d13f2c0-27d7-4e31-9fd1-c0a1c011a002"
COLLAR_UUID = "8d13f2c0-27d7-4e31-9fd1-c0a1c011a003"      # sent by the Bluetooth broker
NOT_HERE = 0xFF

# The order is part of the broadcast: new entries only at the end, in both repositories.
STATES = ("ready", "busy", "printing", "printed", "paper_low", "paper_empty", "trouble")
MOODS = ("idle", "content", "curious", "searching", "tracking", "happy", "social", "smug", "listening",
         "sleep", "sleepy", "annoyed", "suspicious", "startled", "overwhelmed", "confused", "foxfound",
         # Not moods: the light bar shows the level meter, in this colour theme.
         "music", "music_ocean", "music_sunset", "music_plasma", "music_mono", "music_fire", "music_ice",
         "music_rainbow")
# AUTO picks the theme by mood, like autoVUPaletteForMood() in 90_LEDEngine.ino.
AUTO_THEMES = {"sleep": "MONO", "sleepy": "MONO", "curious": "OCEAN", "listening": "OCEAN", "searching": "OCEAN",
               "idle": "OCEAN", "happy": "RAINBOW", "social": "CLASSIC", "content": "CLASSIC", "annoyed": "FIRE",
               "foxfound": "FIRE", "suspicious": "SUNSET", "tracking": "SUNSET", "overwhelmed": "PLASMA",
               "confused": "PLASMA", "smug": "PLASMA", "startled": "PLASMA"}

NEAR_RSSI, FAR_RSSI = -80, -88      # different limits, so that it does not flicker at the edge
FORGET_SECONDS = 60.0
HELLO_AGAIN_SECONDS = 600.0         # passing by does not count as a new visit every time
REMARK_GAP = 60.0
CHAT_SECONDS = (150.0, 300.0)       # a little talk now and then while we stay together

HELLO = ("Print Pet! Hello!", "I smell fresh paper!", "Look, my printer friend!")
AGAIN = ("Hi again, Print Pet!", "Back at the printer!")
CHAT = (("happy", ("Same lights! We match!", "Best printer friend!", "Wag wag, Print Pet!")),
        ("social", ("We blink together!", "Print Pet and me!")),
        ("curious", ("What will it print?", "Sniff... warm paper.")))
# state: (mood, lines). Also said when it changes while we are here.
REMARKS = {
    "printing": ("curious", ("My friend is munching paper!", "Brrrt! It prints!")),
    "printed": ("happy", ("My friend made art!", "Fresh from the printer!")),
    "paper_low": ("curious", ("My friend gets hungry.", "Not much paper left.")),
    "paper_empty": ("searching", ("Feed my friend! Paper!", "My friend is starving!")),
    "trouble": ("confused", ("My friend feels sick.", "Print Pet needs help!")),
}


def music(palette, mood):
    """What to broadcast instead of the mood while the level meter is on."""
    theme = AUTO_THEMES.get(mood, "CLASSIC") if palette == "AUTO" else palette
    return "music" if theme == "CLASSIC" else "music_" + theme.lower()


def broadcast(mood, stealth):
    """What the collar sends."""
    known = mood in MOODS and not stealth
    return bytes([VERSION, MOODS.index(mood) if known else NOT_HERE if stealth else 0])


class PrintFriend:
    def __init__(self, rng=None):
        self.rng = rng or random.Random()
        self.near = False
        self.rssi = None
        self.state = ""
        self.last_seen = -math.inf
        self.last_near = -math.inf
        self.visited = False
        self.last_remark = -math.inf
        self.said_state = ""
        self.next_chat = math.inf

    def heard(self, data, rssi, now):
        """One broadcast. Returns (mood, reason, words) when the collar should react, else None."""
        if len(data) < 2 or data[0] != VERSION or data[1] >= len(STATES):
            return None
        self.expire(now)
        fresh = now - self.last_seen > 10.0
        self.rssi = float(rssi) if fresh or self.rssi is None else 0.8 * self.rssi + 0.2 * rssi
        self.last_seen = now
        self.state = STATES[data[1]]
        if self.rssi < (FAR_RSSI if self.near else NEAR_RSSI):
            self.near = False
            return None
        arrived, away = not self.near, now - self.last_near
        self.near, self.last_near = True, now
        if arrived and away >= HELLO_AGAIN_SECONDS:
            lines, mood = (AGAIN if self.visited else HELLO), "social"
            self.visited = True
            self.said_state = self.state
            if self.state in ("paper_low", "paper_empty", "trouble"):
                mood, lines = REMARKS[self.state]
        elif self.state == self.said_state:
            if self.state != "ready" or now < self.next_chat:
                return None
            mood, lines = self.rng.choice(CHAT)
        elif self.state not in REMARKS:
            self.said_state = self.state            # nothing to say, but news may follow
            return None
        elif now - self.last_remark < REMARK_GAP:
            return None                             # still news in a minute, if it lasts
        else:
            mood, lines = REMARKS[self.state]
            self.said_state = self.state
        self.last_remark = now
        self.next_chat = now + self.rng.uniform(*CHAT_SECONDS)
        return mood, "print pet", self.rng.choice(lines)

    def expire(self, now):
        if now - self.last_seen > FORGET_SECONDS:
            self.near = False
            self.rssi = None
