"""Song matcher and library cleanup on a small made-up song library."""
import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_pi_lora import PI, load_runtime

FIELDS = ["uuid", "artist", "title", "album", "enabled", "duration"]


def make_library(root, songs):
    """songs: list of (hashes, times). Same format as the index on the Pi."""
    index = root / "index"
    index.mkdir(parents=True)
    packed = np.sort(np.concatenate([(h.astype(np.uint64) << np.uint64(32)) | np.uint64(sid << 22) | t.astype(np.uint64)
                                     for sid, (h, t) in enumerate(songs)]))
    hashes = (packed >> np.uint64(32)).astype("<u4")
    unique, first = np.unique(hashes, return_index=True)
    unique.tofile(index / "unique_hashes.u32")
    np.append(first, len(hashes)).astype("<u4").tofile(index / "offsets.u32")
    (packed & np.uint64(0xFFFFFFFF)).astype("<u4").tofile(index / "postings.u32")
    (index / "sid_map.json").write_text(json.dumps([f"song-{i}" for i in range(len(songs))]))
    (index / "manifest.json").write_text(json.dumps({
        "format": "collarpet-songdb-compact-v1", "song_count": len(songs),
        "unique_hash_count": len(unique), "occurrence_count": len(hashes), "sid_bits": 10, "time_bits": 22}))
    with (root / "songs.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows({"uuid": f"song-{i}", "artist": "Mél", "title": f"Title {i}", "enabled": "1"} for i in range(len(songs)))


class SongDb(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.cp = load_runtime(self.tmp.name)
        self.root = Path(self.tmp.name) / "songdb"
        rng = np.random.default_rng(4)
        self.songs = [(rng.integers(0, 50000, 40000).astype(np.uint32), np.sort(rng.integers(0, 4000, 40000)).astype(np.uint32))
                      for _ in range(6)]
        self.songs[5] = self.songs[2]  # an exact duplicate
        make_library(self.root, self.songs)

    def match(self, sid, start=1500, keep=0.2, noise=4000):
        rng = np.random.default_rng(sid)
        h, t = self.songs[sid]
        window = np.flatnonzero((t >= start) & (t < start + 129))
        window = window[rng.random(len(window)) < keep]
        db = self.cp.SongFingerprintDB()
        result = db.match(np.append(h[window], rng.integers(0, 50000, noise)).tolist(),
                          np.append(t[window].astype(int) - start, rng.integers(0, 129, noise)).tolist())
        self.diag = db.last_diag
        return result, len(window)

    def test_finds_the_song_in_noise(self):
        result, sent = self.match(1)
        self.assertEqual(result["uuid"], "song-1")
        self.assertGreaterEqual(result["votes"], sent)
        self.assertGreater(result["gap"], 0)

    def test_duplicate_is_ambiguous_until_it_is_disabled(self):
        result, _ = self.match(2)
        self.assertEqual(result["gap"], 0)
        wanted = self.root / "list.txt"
        wanted.write_text("# double\nsong-5  Title 5\n")
        tool = [sys.executable, str(PI / "songdb_disable.py"), str(self.root), str(wanted)]
        before = (self.root / "songs.csv").read_bytes()
        subprocess.run(tool, check=True, capture_output=True)
        self.assertEqual((self.root / "songs.csv").read_bytes(), before)
        subprocess.run(tool + ["--apply"], check=True, capture_output=True)

        result, sent = self.match(2)
        self.assertEqual(result["uuid"], "song-2")
        self.assertGreater(result["gap"], sent // 2)
        postings = np.fromfile(self.root / "index/postings.u32", dtype="<u4")
        self.assertEqual(len(postings), 5 * 40000)
        self.assertFalse((postings >> 22 == 5).any())
        self.assertEqual(len(list(self.root.glob("index.before-*"))), 1)
        # Every other song still has exactly its own entries, under the same hashes.
        offsets = np.fromfile(self.root / "index/offsets.u32", dtype="<u4")
        unique = np.fromfile(self.root / "index/unique_hashes.u32", dtype="<u4")
        hashes = np.repeat(unique, np.diff(offsets.astype(np.int64)))
        for sid in range(5):
            self.assertTrue(np.array_equal(hashes[postings >> 22 == sid], np.sort(self.songs[sid][0])))

    def test_unknown_audio(self):
        db = self.cp.SongFingerprintDB()
        self.assertIsNone(db.match([4000000000, 4000000001], [0, 1]))
        self.assertIsNone(db.match([], []))


if __name__ == "__main__":
    unittest.main()
