"""Offline evaluation on pinned public images; pass --fetch for fixture setup only."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import resource
import statistics
import tempfile
import time
from urllib.request import urlopen

from visual import encoder, recall, store

FIXTURES = {
    "graf1.png": "1504b769303c7bde00fa578eeaad3c68e02aceabeb1242e556f1f8d19e4bdea5",
    "graf3.png": "492e0e96f21748d093e1a29f4dbfd46528bd75966937e85ce7c8abc0f361fc15",
    "box.png": "1094629c1e2ebbc8a9ae2c9c63e18c1dff0f5f1481146e02f3b11a3d30feb20a",
    "box_in_scene.png": "8b0225ff76244a42bd1400c0904f8b7afea7d97b7d8115495e42e98ad347bd51",
    "left01.jpg": "9621899098adffa1440c8264606bb7be535ccfd9ad126ae8e0bd9b0c5a5b8676",
    "right01.jpg": "94a160342fade4d0c4d2e94b8cb6c1e144a6e7682389d2991257e3a28625cb2d",
    "as11-40-5927.jpg": "00abb7f448973f0d37a70adc0d677d851fec874f6b745b799f97eead3a62f362",
    "as11-40-5931.jpg": "c1df2c85fd3ab61ebce565f6b0565697e87a09e88068a471686e42bdaeefe0ae",
    "as12-47-6913.jpg": "d8b0ff79bc5efc0cc8176ba6042ab0bcd7584a8c1d4bf05a3b687618b832e855",
}
PAIRS = [
    ("graf1.png", "graf3.png", "mural workshop"),
    ("box.png", "box_in_scene.png", "packaging workshop"),
    ("left01.jpg", "right01.jpg", "camera calibration"),
    ("as11-40-5927.jpg", "as11-40-5931.jpg", "lunar experiment checklist"),
]


def fixtures(root, fetch):
    root.mkdir(parents=True, exist_ok=True)
    for name, expected in FIXTURES.items():
        path = root / name
        if fetch and not path.exists():
            stem = path.stem
            url = (f"https://images-assets.nasa.gov/image/{stem}/{stem}~small.jpg"
                   if stem.startswith("as") else
                   f"https://raw.githubusercontent.com/opencv/opencv/4.10.0/samples/data/{name}")
            with urlopen(url, timeout=30) as response:
                blob = response.read()
            if hashlib.sha256(blob).hexdigest() != expected:
                raise ValueError("download changed: " + name)
            path.write_bytes(blob)
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError("unexpected fixture: " + name)


def benchmark(root):
    os.environ.pop("RHIZOME_VISUAL_ARCHIVE", None)
    db = store()
    start = time.perf_counter()
    model = encoder()
    load_ms = round(1000 * (time.perf_counter() - start))
    ids = {}
    for source, _, cue in PAIRS:
        key = db.remember(model.encode(root / source), source)
        db.correct(key, cue)
        ids[key] = source
    for mode in ("caption", "visual", "combined"):
        rows = []
        durations = []
        for name, expected in ([(b, a) for a, b, _ in PAIRS] +
                               [("as12-47-6913.jpg", None), ("graf1.png", "graf1.png")]):
            start = time.perf_counter()
            hits = recall(image=root / name, mode=mode)["visual"]
            durations.append(1000 * (time.perf_counter() - start))
            top = ids[hits[0]["id"]] if hits else None
            rows.append(dict(query=name, top=top, expected=expected,
                             relevant=int(top == expected), returned=len(hits),
                             relevant_context=sum(ids[h["id"]] == expected for h in hits)))
        print(json.dumps(dict(mode=mode, rows=rows, median_ms=round(statistics.median(durations), 1),
                              model_load_ms=load_ms, peak_RSS_MiB=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss//1024)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("fixtures", type=Path)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    fixtures(args.fixtures, args.fetch)
    with tempfile.TemporaryDirectory() as state:
        os.environ["RHIZOME_VISUAL_STATE"] = state
        benchmark(args.fixtures)
