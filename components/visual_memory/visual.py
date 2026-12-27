"""Owner CLI and read-only stdio MCP server for the optional visual sidecar."""
import argparse
from functools import lru_cache
import json
import os
from pathlib import Path
import subprocess
import sys

from store import Store

HERE = Path(__file__).resolve().parent


def feature_enabled():
    """RHIZOME_VISUAL_ENABLED must be exactly '1'. Default off: no tool, no archive."""
    return os.environ.get("RHIZOME_VISUAL_ENABLED", "") == "1"


def route_confirmed_local():
    """Fail closed: the operator must declare RHIZOME_VISUAL_ROUTE=local before any
    retrieval. Remote, unknown, or unset all deny (work order step 4, 2026-12-27)."""
    return os.environ.get("RHIZOME_VISUAL_ROUTE", "") == "local"


@lru_cache(maxsize=1)
def encoder():
    from encoder import Encoder
    return Encoder(os.environ["RHIZOME_VISUAL_WEIGHTS"])


def store():
    return Store(os.environ.get("RHIZOME_VISUAL_STATE",
                                Path.home() / ".local/share/rhizome-stack/visual"))


def archive_search(query, budget, min_dense):
    archive = os.environ.get("RHIZOME_VISUAL_ARCHIVE")
    if not archive:
        return []
    env = {**os.environ, "RHIZOME_RHIZOMEML_PATH": archive, "HF_HUB_OFFLINE": "1",
           "TRANSFORMERS_OFFLINE": "1", "OMP_NUM_THREADS": "4", "MKL_NUM_THREADS": "4"}
    reply = subprocess.run(
        [sys.executable, str(HERE.parent / "query_memory_archive.py"), "-k", str(budget),
         "--require-manifest-model", "--snippet-chars", "320", "--context-chunks", "0", "--", query],
        env=env, capture_output=True, timeout=90, check=True, text=True)
    payload = json.loads(reply.stdout)
    if not payload["archive"]["inner_product"]:
        raise ValueError("visual bridge requires a normalized inner-product text archive")
    results = payload["results"]
    return [dict(uri=r["uri"], memory_get_path=f"rhizome://{r['archive_row']}", snippet=r["snippet"], provenance=r["provenance"],
                 dense=r["match"]["dense_score"], relation="associated_text")
            for r in results if (r["match"]["dense_score"] or 0) >= min_dense]


def recall(image="", text="", threshold=.72, budget=4, mode="combined", min_dense=.35):
    if not feature_enabled():
        raise ValueError("unavailable: visual_recall flag is off (RHIZOME_VISUAL_ENABLED != 1)")
    if not route_confirmed_local():
        raise PermissionError("denied-route: RHIZOME_VISUAL_ROUTE is not 'local'; retrieval refused before archive or image access")
    if not 0 < min_dense <= 1 or len(text) > 1024:
        raise ValueError("invalid text length or archive threshold")
    frame = encoder().encode(image) if image else None
    hits = store().search(frame, text, mode, threshold, budget)
    query = text or (frame.inferred if frame else "")
    via = None
    if frame and mode == "combined" and hits and hits[0]["owner_cue"]:
        via = hits[0]["id"]
        query = hits[0]["owner_cue"]
    memories = []
    archive_error = None
    remaining = budget - min(len(hits), max(1, budget - 1))
    if mode != "visual" and query and remaining:
        try:
            memories = archive_search(query, remaining, min_dense)
        except (subprocess.SubprocessError, ValueError, OSError) as exc:
            archive_error = f"text archive unavailable ({type(exc).__name__})"
    return dict(visual=hits[:budget-len(memories)], memories=memories, bridge_query=query,
                bridge_via=via, input_inference=frame.inferred if frame else None,
                archive_error=archive_error, archive_enabled=bool(os.environ.get("RHIZOME_VISUAL_ARCHIVE")),
                guidance="Candidate associations, not identity evidence. Owner cues describe the stored record only. Use memory_get_path only with the same archive generation.")


def serve():
    if not feature_enabled():
        raise SystemExit("visual_recall disabled: set RHIZOME_VISUAL_ENABLED=1 to start the server")
    from mcp.server.fastmcp import FastMCP
    server = FastMCP("Rhizome experimental visual recall")

    @server.tool()
    def visual_recall(image: str = "", text: str = "", threshold: float = .72,
                      budget: int = 4, min_dense: float = .35) -> dict:
        """Find candidate visual and written memories. Use one staged image basename or text; never stores input."""
        if image:
            if image != Path(image).name:
                raise ValueError("use a basename inside the operator's image inbox")
            root = Path(os.environ["RHIZOME_VISUAL_INBOX"]).resolve(strict=True)
            candidate = (root / image).resolve(strict=True)
            if candidate.parent != root or not candidate.is_file():
                raise ValueError("not an inbox file")
            image = str(candidate)
        return recall(image, text, threshold, budget, min_dense=min_dense)

    server.run()


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    add = sub.add_parser("remember")
    add.add_argument("image")
    add.add_argument("--origin", required=True)
    edit = sub.add_parser("correct")
    edit.add_argument("id")
    edit.add_argument("cue")
    edit.add_argument("--uri", default="")
    reject = sub.add_parser("reject")
    reject.add_argument("image")
    reject.add_argument("id")
    sub.add_parser("forget").add_argument("id")
    sub.add_parser("inspect")
    sub.add_parser("serve")
    search = sub.add_parser("recall")
    group = search.add_mutually_exclusive_group(required=True)
    group.add_argument("--image", default="")
    group.add_argument("--text", default="")
    search.add_argument("--threshold", type=float, default=.72)
    search.add_argument("--min-dense", type=float, default=.35)
    search.add_argument("--budget", type=int, default=4)
    search.add_argument("--mode", choices=["caption", "visual", "combined"], default="combined")
    a = p.parse_args()
    if a.cmd == "serve":
        return serve()
    if a.cmd == "remember":
        result = store().remember(encoder().encode(a.image), a.origin)
    elif a.cmd == "correct":
        store().correct(a.id, a.cue, a.uri)
        result = a.id
    elif a.cmd == "reject":
        store().reject(encoder().encode(a.image).id, a.id)
        result = a.id
    elif a.cmd == "forget":
        result = store().forget(a.id)
    elif a.cmd == "inspect":
        result = store().inspect()
    else:
        result = recall(a.image, a.text, a.threshold, a.budget, a.mode, a.min_dense)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
