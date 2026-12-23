# Song recognition

CollarPet contains a local known-song matcher. It recognises songs that have already been added to its fingerprint database without requiring a cloud music-recognition service.

This remains separate from Luma speech recognition and from the more general music-reactive gear analysis.

## Processing flow

```text
microphone audio
      |
      +---------------------------> Luma voice recogniser
      |
      +---------------------------> generic audio / music analysis
      |
      v
short rolling audio window
      |
      +--> reject silence / near-silence
      |
      v
fingerprint extraction
      |
      v
lookup against local fingerprint index
      |
      v
candidate vote counts
      |
      v
acquire / hold / switch decision
      |
      +--> UI song announcement
      +--> remote state
      +--> optional known-song reactions
```

The current Linux runtime uses a six-second song window and attempts matching every two seconds. The database is split into a catalog, per-song fingerprints and an indexed representation for fast lookup.

## Audio gate

Very quiet or zero-filled audio is rejected before fingerprint matching. Otherwise normalised silence can create a repeatable artificial fingerprint and produce false recognitions.

The current default gate is approximately `-60 dBFS`, configurable with `COLLARPET_SONG_GATE_DBFS`.

## Acquire and hold thresholds

Current defaults are:

```text
new-song acquire threshold: 70 votes
current-song hold threshold: 40 votes
```

A new identity must clear the stronger threshold. Once a song is already locked, the lower hold threshold helps it survive quiet passages or short weak sections without flickering away.

The thresholds are configurable with `COLLARPET_SONG_ACQUIRE_VOTES` and `COLLARPET_SONG_HOLD_VOTES`. Do not set them much lower: with 8 votes, ratio 1.5 and gap 3, which an old systemd override used, 7 of 16 simulated unknown songs were announced as a wrong title. With the defaults it was none.

## How much of the library is searched

Very common hashes say little about a song and take long to look up. The matcher skips hashes with more than 2048 entries (`COLLARPET_SONG_MAX_POSTINGS_PER_HASH`) and then uses the rarest ones first, up to 1,000,000 entries per attempt (`COLLARPET_SONG_MAX_POSTINGS`). Lower the second value if a match takes longer than the two-second interval; the console shows the time as `worker=`.

Up to 9.7.0 the matcher used at most 320 hashes. In a simulation with strong background noise the right song then got about 35 votes, below the 70 it needs. It now gets about 200.

## Switching between songs

A different candidate is not allowed to replace the current song merely because it wins by one vote.

The current defaults also require roughly a `1.20` score ratio and a `25` vote absolute gap before switching.

## User-visible behaviour

When a new known song is accepted, CollarPet can temporarily give the e-paper display to a full-screen announcement with artist, title and confidence information. The current announcement time is about two seconds.

A known song can also trigger higher-level reactions. One implemented example is the optional Tail Company known-song wag.

## Logging

Known-song matches use the `[SONG]` console prefix.

During audio/voice bench work, a useful combined filter is:

```bash
tail -F /home/jenna/collarpet/logs/collarpet-console.log \
  | grep --line-buffered -Ei '\[LUMA|\[SONG|\[MUSIC|\[MUSIC FEEL|\[EARS|\[TAIL|\[GEAR VU|AUDIO'
```

This shows known-song recognition next to Luma, generic music detection and reactive gear.

## Database structure

```text
songdb/
  songs.csv
  fingerprints/
  index/
    manifest.json
    sid_map.json
    unique_hashes.u32
    offsets.u32
    postings.u32
```

To take duplicates, previews or medleys out of the library without fingerprinting everything again, stop the service and run `pi/songdb_disable.py`. It lists the songs first, keeps the old index and catalog, and deletes nothing.

Generated index data is runtime data and does not need to be committed to the repository.

## Scope

The matcher is not intended to identify arbitrary unknown music from the internet. It recognises songs that were deliberately prepared and added to the local database.

Luma voice recognition and music-feel analysis remain separate consumers of the shared microphone pipeline.
