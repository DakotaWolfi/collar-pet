#!/usr/bin/env python3
"""Take songs out of the compact song index without fingerprinting again.

Usage: songdb_disable.py <songdb folder> <file with one UUID per line> [--apply]

Without --apply it only lists the songs. With --apply the songs get enabled=0 in
songs.csv and their entries leave the index, so that common sounds of the other
songs count again. The old index and catalog are kept, and nothing is deleted.
Stop collarpet.service first; it has the index open.
"""
import csv
import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np

SID_BITS_SHIFT = 22
CHUNK = 4_000_000


def rebuild(index, new, drop_sids):
    """Copy the index without the postings of drop_sids. Needs little RAM."""
    manifest = json.loads((index / "manifest.json").read_text(encoding="utf-8"))
    offsets = np.fromfile(index / "offsets.u32", dtype="<u4").astype(np.int64)
    postings = np.memmap(index / "postings.u32", dtype="<u4", mode="r")
    if offsets[-1] != len(postings) or len(postings) != int(manifest["occurrence_count"]):
        raise SystemExit("The index does not match its manifest. Nothing changed.")

    drop = np.zeros(1024, dtype=bool)
    drop[list(drop_sids)] = True
    new.mkdir()
    new_offsets = np.zeros(len(offsets), dtype="<u4")
    kept = 0
    with (new / "postings.u32").open("wb") as out:
        for start in range(0, len(postings), CHUNK):
            part = np.asarray(postings[start:start + CHUNK])
            keep = ~drop[part >> SID_BITS_SHIFT]
            part[keep].tofile(out)
            # Kept postings before each position inside this chunk.
            before = np.concatenate([[0], np.cumsum(keep)])
            a = np.searchsorted(offsets, start, side="left")
            b = np.searchsorted(offsets, start + len(part), side="right")
            new_offsets[a:b] = kept + before[offsets[a:b] - start]
            kept += int(before[-1])
    new_offsets.tofile(new / "offsets.u32")
    shutil.copy2(index / "unique_hashes.u32", new)
    shutil.copy2(index / "sid_map.json", new)  # song numbers stay the same
    manifest["occurrence_count"] = kept
    (new / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    if int(new_offsets[-1]) != kept or (new / "postings.u32").stat().st_size != kept * 4:
        raise SystemExit("The new index is inconsistent. The old one is still in use.")
    return len(postings), kept


def main():
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    root = Path(sys.argv[1])
    wanted = {line.split()[0] for line in Path(sys.argv[2]).read_text(encoding="utf-8").splitlines()
              if line.strip() and not line.startswith("#")}
    with (root / "songs.csv").open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fields, rows = reader.fieldnames, list(reader)
    unknown = wanted - {row["uuid"] for row in rows}
    if unknown:
        raise SystemExit(f"Not in songs.csv: {', '.join(sorted(unknown))}. Nothing changed.")
    for row in rows:
        if row["uuid"] in wanted:
            print(f"  disable: {row['artist']} - {row['title']} ({row['duration']} s)")
            row["enabled"] = "0"
    if "--apply" not in sys.argv:
        print("Only listed. Add --apply to change the library.")
        return

    sid_map = json.loads((root / "index/sid_map.json").read_text(encoding="utf-8"))
    drop = {sid for sid, uid in enumerate(sid_map) if uid in wanted}
    stamp = time.strftime("%Y%m%d-%H%M%S")
    new = root / f"index.new-{stamp}"
    old_count, kept = rebuild(root / "index", new, drop)

    with (root / "songs.csv.new").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    shutil.copy2(root / "songs.csv", root / f"songs.csv.before-{stamp}")
    (root / "index").rename(root / f"index.before-{stamp}")
    new.rename(root / "index")
    (root / "songs.csv.new").replace(root / "songs.csv")
    print(f"Done: {len(drop)} songs disabled, {old_count:,} -> {kept:,} index entries.")
    print(f"Old files: index.before-{stamp} and songs.csv.before-{stamp}")


if __name__ == "__main__":
    main()
