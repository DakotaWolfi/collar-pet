"""What Luma answers. She is a girl. Pure text, no hardware: collarpet.py hands in the facts.

answer(question, facts, rng) returns (face, text). The face is a name from wolf_face.FACES.
"""

# What can be said after "Luma". Only words that the speech model knows.
QUESTIONS = {
    "feel": ("how do you feel", "how are you", "how are you feeling", "are you okay"),
    "who": ("who are you", "what is your name"),
    "time": ("what time is it", "what is the time"),
    "battery": ("how is your battery", "battery", "are you hungry"),
    "friends": ("who is here", "who is there", "who is near", "any friends"),
    "song": ("what song is this", "what song is that", "what is playing", "what music is this"),
    "praise": ("good girl", "good wolf", "well done", "you are cute", "you are the cutest", "you are the cutest wolf"),
    "good girl": ("who is a good girl", "who's a good girl", "who is the good girl", "who is a good wolf"),
    "boy": ("good boy",),
    "love": ("i love you", "love you"),
    "howl": ("howl", "can you howl"),
    "joke": ("tell me a joke", "joke"),
    "hello": ("hello", "good morning"),
    "thanks": ("thank you", "thanks"),
    "night": ("good night",),
    "play": ("how can i play with you", "can i play with you", "play with me", "what can we play"),
    "help": ("help", "what can you do", "what can i say"),
}

FEEL = {
    "idle": ("calm. Just watching the world.", "fine. A bit of nothing is nice."),
    "content": ("good. Warm and happy.", "really content right now."),
    "curious": ("curious! Something is going on.", "nosy. What is over there?"),
    "searching": ("a little lonely. Where is everyone?",),
    "tracking": ("focused. I am on a trail.",),
    "listening": ("all ears. I like this sound.",),
    "happy": ("happy! Wag wag wag!", "great! Best day!"),
    "social": ("happy. So many friends!",),
    "smug": ("very cute today. As always.",),
    "sleep": ("sleepy... zzz.",),
    "sleepy": ("tired. Carry me?", "sleepy. Yaaawn."),
    "annoyed": ("grumpy. Pet me, maybe?",),
    "suspicious": ("watchful. Someone is up to something.",),
    "startled": ("jumpy! What was that?",),
    "overwhelmed": ("a bit overwhelmed. Quiet corner?",),
    "confused": ("confused. Head tilt.",),
    "foxfound": ("excited! FOX! FOX!",),
}
JOKES = (
    "What is a wolf's favourite key? The howl key.",
    "Why did the fox cross the hall? The badge said so.",
    "I would tell a UDP joke, but you might not get it.",
    "There are 10 kinds of wolves: those who know binary, and those who don't.",
    "My bark is worse than my byte.",
    "I ate a clock once. It was time consuming.",
    "Why do wolves love Wi-Fi? Strong pack-ets.",
    "I chased my tail. It was a recursive function.",
    "What do you call a wolf at a hacker camp? Aware wolf.",
    "Why was the badge so tired? Too many LEDs last night.",
    "My favourite protocol? Bark over IP.",
    "There is no place like 127.0.0.1. Except your neck.",
    "I do not have fleas. I have features.",
    "Where do wolves store files? In the claw-d.",
    "Knock knock. Race condition. Who is there?",
)

told = []       # every joke once before one comes again


def answer(question, facts, rng):
    pick = rng.choice
    battery = facts.get("battery", -1)
    friends = facts.get("friends", [])
    if question == "feel":
        mood = facts.get("mood", "idle")
        text = "I feel " + pick(FEEL.get(mood, FEEL["idle"]))
        if 0 <= battery <= 15:
            return "sleepy", "I feel weak. Only " + f"{battery}% battery left."
        if facts.get("reason") == "being petted":
            return "petted", "I feel loved. You petted me!"
        if mood in ("idle", "content") and facts.get("boredom", 0.0) >= 0.7:
            return "searching", "I feel bored. Play with me?"
        if mood in ("idle", "content") and facts.get("bond", 0.0) >= 0.3 and rng.random() < 0.4:
            return "happy", "I feel safe. I am with you."
        return mood, text
    if question == "who":
        return "smug", f"I am Luma, your collar wolf. Day {facts.get('days', 1)} with you."
    if question == "time":
        return "idle", f"It is {facts['clock']:%H:%M}."
    if question == "battery":
        if battery < 0:
            return "confused", "I cannot feel my battery."
        if battery <= 20:
            return "sleepy", f"Only {battery}%. Feed me, please!"
        return "content", f"{battery}%. " + ("I am full!" if battery >= 80 else "I am fine.")
    if question == "friends":
        if facts.get("fox"):
            return "foxfound", "A FOX! Very close!"
        if not friends:
            return "searching", "Nobody I know. Only you."
        names = friends[0] if len(friends) == 1 else f"{friends[0]} and {len(friends) - 1} more"
        return "social", f"I smell {names}!"
    if question == "song":
        if facts.get("song"):
            return "singing", f"This is {facts['song']}!"
        return "listening", "I do not know this one."
    if question == "praise":
        return "petted", pick(("Yes! I am! Wag wag!", "Say it again!", "You are a good wolf too!"))
    if question == "good girl":
        return "petted", pick(("ME! Me me me!", "I am! I am! Wag wag!", "Is it me? It is ME!"))
    if question == "boy":
        return "smug", "Good GIRL, please! But thank you."
    if question == "love":
        return "in love", pick(("I love you too!", "Forever yours. Awoo!"))
    if question == "howl":
        return "singing", pick(("AWOOOOO!", "Awoo! Awoo! AWOOOO!"))
    if question == "joke":
        fresh = [joke for joke in JOKES if joke not in told] or list(JOKES)
        joke = pick(fresh)
        if len(fresh) == len(JOKES):
            told.clear()
        told.append(joke)
        return "happy", joke
    if question == "hello":
        return "happy", pick(("Hello you!", "Hi! I missed you."))
    if question == "thanks":
        return "happy", pick(("Any time!", "You are welcome. Treat?"))
    if question == "night":
        return "sleep", "Good night. I keep watch."
    if question == "play":
        return "happy", pick(("Say howl! Or tell me I am a good wolf.", "Ask me for a joke. Or poke me with a remote!"))
    if question == "help":
        return "curious", "Ask: how do you feel, who is here, what song is this, tell me a joke"
    if question == "status":
        text = f"Mood: {facts.get('mood', 'idle')}. "
        text += f"Battery {battery}%. " if battery >= 0 else ""
        return facts.get("mood", "idle"), text + (f"{len(friends)} friends near." if friends else "Nobody near.")
    if question == "on or off":
        return "confused", "On or off? Say it again."
    return "confused", "I didn't understand that."
