"""Private SQLite sidecar. No image bytes or filesystem paths in the database."""
import hashlib
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import numpy as np


def tokens(value):
    return set(re.findall(r"\w+", value.casefold()))


def overlap(query, document):
    words = tokens(query)
    return len(words & tokens(document)) / max(1, len(words))


class Store:
    def __init__(self, directory):
        directory = Path(directory)
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if directory.stat().st_mode & 0o077:
            raise ValueError("visual state directory must be private (mode 0700)")
        self.path = directory / "visual.sqlite3"
        with closing(self.connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS images(
                    id TEXT PRIMARY KEY, observed TEXT NOT NULL, origin TEXT NOT NULL,
                    created TEXT NOT NULL, cue TEXT DEFAULT '', uri TEXT DEFAULT '',
                    corrected TEXT DEFAULT '');
                CREATE TABLE IF NOT EXISTS rejected(
                    stimulus TEXT, id TEXT REFERENCES images ON DELETE CASCADE,
                    PRIMARY KEY(stimulus,id));
                CREATE TABLE IF NOT EXISTS encodings(
                    id TEXT REFERENCES images ON DELETE CASCADE, space TEXT, vector BLOB,
                    inferred TEXT, PRIMARY KEY(id,space));
            """)

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA secure_delete=ON")
        return db

    def remember(self, frame, origin):
        with closing(self.connect()) as db, db:
            db.execute("INSERT OR IGNORE INTO images(id,observed,origin,created) VALUES(?,?,?,?)",
                       (frame.id, frame.observed, origin[:256], now()))
            db.execute("INSERT OR REPLACE INTO encodings VALUES(?,?,?,?)",
                       (frame.id, frame.space, frame.vector.astype('<f4').tobytes(), frame.inferred))
        return frame.id

    def correct(self, key, cue, uri=""):
        if uri and not re.fullmatch(r"rhizome://[^\s]{1,240}", uri):
            raise ValueError("expected a local rhizome:// citation")
        if len(cue) > 512:
            raise ValueError("cue too long")
        with closing(self.connect()) as db, db:
            if not db.execute("UPDATE images SET cue=?,uri=?,corrected=? WHERE id=?",
                              (cue, uri, now(), key)).rowcount:
                raise KeyError(key)

    def reject(self, stimulus, key):
        """Owner veto of one proposed match; no original stimulus is retained."""
        with closing(self.connect()) as db, db:
            db.execute("INSERT OR IGNORE INTO rejected VALUES(?,?)", (stimulus, key))

    def forget(self, key):
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM rejected WHERE stimulus=?", (key,))
            return bool(db.execute("DELETE FROM images WHERE id=?", (key,)).rowcount)

    def inspect(self):
        with closing(self.connect()) as db:
            return [dict(row) for row in db.execute(
                "SELECT id,observed,origin,created,cue,uri,corrected,space,inferred "
                "FROM images JOIN encodings USING(id) ORDER BY created,id")]

    def search(self, frame=None, text="", mode="combined", threshold=.72, budget=3):
        if not 1 <= budget <= 10 or not 0 < threshold <= 1:
            raise ValueError("budget must be 1..10 and threshold in (0,1]")
        if mode not in {"combined", "caption", "visual"}:
            raise ValueError("unknown retrieval mode")
        if bool(frame) == bool(text.strip()):
            raise ValueError("supply exactly one image or nonempty text")
        query = frame.inferred if frame else text
        best = {}
        with closing(self.connect()) as db:
            rows = db.execute("SELECT * FROM images JOIN encodings USING(id) "
                              "WHERE id NOT IN (SELECT id FROM rejected WHERE stimulus=?) "
                              "ORDER BY space", (frame.id if frame else "",))
            for row in rows:
                label = overlap(query, row["inferred"])
                cue = overlap(query, row["cue"])
                exact = bool(frame and frame.id == row["id"])
                visual = 0.
                if frame and frame.space == row["space"]:
                    visual = float(np.clip(frame.vector @ np.frombuffer(row["vector"], '<f4'), 0, 1))
                if mode == "visual":
                    score = max(visual, float(exact))
                elif mode == "caption":
                    score = label
                elif frame:
                    score = max(float(exact), visual, .8 * label)
                else:
                    score = max(label, cue)
                if score < threshold or (row["id"] in best and best[row["id"]]["score"] >= score):
                    continue
                best[row["id"]] = dict(id=row["id"], score=score, visual=visual, lexical=label,
                    relation="same_file" if exact else "candidate", observed=row["observed"],
                    inferred=row["inferred"], owner_cue=row["cue"], owner_reference=row["uri"],
                    origin=row["origin"], stored_at=row["created"], cue_updated_at=row["corrected"],
                    encoding=row["space"])
        return sorted(best.values(), key=lambda item: (item["relation"] != "same_file", -item["score"], item["id"]))[:budget]


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(data):
    return hashlib.sha256(data).hexdigest()
