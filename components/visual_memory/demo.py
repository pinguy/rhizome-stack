"""Independent client: real stdio MCP, temporary FAISS archive, verified public photos."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import pickle
import sys
import tempfile
import time

from benchmark import fixtures
from visual import encoder, store, archive_search, HERE


def make_archive(path):
    import faiss
    import numpy as np
    from sentence_transformers import SentenceTransformer
    model = "sentence-transformers/all-MiniLM-L6-v2"
    texts = ["At our lunar experiment checklist rehearsal, we packed a spare blue binder.",
             "The packaging workshop changed the folding sequence.",
             "We calibrated two cameras before the mural workshop.",
             "The kitchen inventory was updated after breakfast."]
    matrix = SentenceTransformer(model, device="cpu", local_files_only=True).encode(
        texts, normalize_embeddings=True)
    index = faiss.IndexFlatIP(matrix.shape[1])
    index.add(matrix)
    faiss.write_index(index, str(path / "memory.index"))
    np.save(path / "memory_texts.npy", texts)
    with (path / "memory_metadata.pkl").open("wb") as out:
        pickle.dump([dict(source="document", document_id=f"fixture-{i}") for i in range(len(texts))], out)
    (path / "manifest.json").write_text(json.dumps({"model": model}))


async def client(round_no, expected):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    params = StdioServerParameters(command=sys.executable, args=[str(HERE / "visual.py"), "serve"],
                                   env=dict(os.environ))
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as session:
        await session.initialize()
        assert [t.name for t in (await session.list_tools()).tools] == ["visual_recall"]

        async def ask(**args):
            start = time.monotonic()
            result = await session.call_tool("visual_recall", args)
            assert not result.isError, result.content
            data = json.loads(result.content[0].text)
            assert len(data["visual"]) + len(data["memories"]) <= args["budget"]
            print(json.dumps(dict(round=round_no, query=args, seconds=round(time.monotonic()-start, 2),
                                  images=[h["relation"] for h in data["visual"]],
                                  texts=[m["uri"] for m in data["memories"]])) , flush=True)
            return data

        if round_no == 1:
            result = await ask(image="as11-40-5931.jpg", budget=2)
            assert result["bridge_via"] == expected and result["visual"][0]["relation"] == "candidate"
            assert "blue binder" in result["memories"][0]["snippet"]
            assert result["memories"][0]["memory_get_path"] == "rhizome://0"
            assert (await session.call_tool("visual_recall", {"image": "../escape.jpg"})).isError
        else:
            result = await ask(text="lunar experiment checklist", budget=2)
            assert result["visual"][0]["id"] == expected
            assert "blue binder" in result["memories"][0]["snippet"]


def run(root, temp, caption):
    fixtures(root, False)
    os.environ.update(RHIZOME_VISUAL_STATE=str(temp / "visual"), RHIZOME_VISUAL_ARCHIVE=str(temp),
                      RHIZOME_VISUAL_INBOX=str(root), HF_HUB_OFFLINE="1", OMP_NUM_THREADS="4")
    make_archive(temp)
    key = store().remember(encoder().encode(root / "as11-40-5927.jpg"), "NASA reference photo")
    store().correct(key, "lunar experiment checklist", "rhizome://0")
    # Independent plain-language caption; deliberately has no autobiographical cue.
    plain = archive_search(caption, 1, .35)
    print("Ordinary caption -> archive:", [m["uri"] for m in plain], flush=True)
    asyncio.run(client(1, key))
    asyncio.run(client(2, key))
    assert len(store().inspect()) == 1  # Neither query was retained.


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("fixtures", type=Path)
    parser.add_argument("--caption", default="An astronaut works beside the lunar module on the Moon.")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as private:
        run(args.fixtures.resolve(), Path(private), args.caption)
