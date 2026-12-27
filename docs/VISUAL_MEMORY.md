# Visual associative memory — experimental, disabled by default

A new photograph can recall a previous photograph, whose owner-supplied cue can
then retrieve an episode written before either photograph was indexed. No LLM
training, replacement of the active memory slot, or change to normal text search
is needed. This is a small local collection experiment, not a landmark identifier.

## Install in isolation

From this checkout, create a separate Python 3.12 venv. Install matching CPU
builds of torch and torchvision for your platform, then the other dependencies:

```bash
python3.12 -m venv "$HOME/.local/share/rhizome-visual-venv"
source "$HOME/.local/share/rhizome-visual-venv/bin/activate"
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install -r components/requirements-memory.txt 'mcp==1.25.0' Pillow
export RHIZOME_VISUAL_STATE="$HOME/.local/share/rhizome-visual-experiment"
export RHIZOME_VISUAL_INBOX="$RHIZOME_VISUAL_STATE/inbox"
install -d -m 700 "$RHIZOME_VISUAL_STATE" "$RHIZOME_VISUAL_INBOX"
export RHIZOME_VISUAL_WEIGHTS="$RHIZOME_VISUAL_STATE/squeezenet1_1.pth"
curl -fL https://download.pytorch.org/models/squeezenet1_1-b8a52dc0.pth -o "$RHIZOME_VISUAL_WEIGHTS"
```

Runtime checks the complete SHA-256 before loading the weights. Models must be
provisioned separately; no images are submitted for provisioning. For text
retrieval, point `RHIZOME_VISUAL_ARCHIVE` at a **trusted local**, normalized
inner-product Rhizome archive generation (not a third-party pickle). Cache its
exact sentence-transformers model first. A manifest naming that model is
required; matching dimensions aren't sufficient. Use direct archive search
only over an explicitly approved corpus for which all records may be returned.
If the active memory plugin applies quarantine, access or other per-record
rules, **leave the archive unset**. Pass the returned bridge_query once to the
normal memory_search tool instead, reserving part of the total result budget.
This preserves the active plugin's visibility policy rather than bypassing it. The bridge invokes the existing
`query_memory_archive.py` offline; without this setting visual search still
works. Test fixture setup needs cached `sentence-transformers/all-MiniLM-L6-v2`.

## Owner controls and model access

```bash
v=components/visual_memory/visual.py
python "$v" remember "$RHIZOME_VISUAL_INBOX/reference.jpg" --origin "owner-selected reference"
python "$v" inspect
python "$v" correct IMAGE_DIGEST 'workshop where we prepared the kit' --uri rhizome://0
python "$v" recall --image "$RHIZOME_VISUAL_INBOX/new.jpg" --budget 3
python "$v" recall --text 'prepared the kit'
python "$v" reject "$RHIZOME_VISUAL_INBOX/new.jpg" WRONG_REFERENCE_DIGEST
python "$v" forget IMAGE_DIGEST
```

The source label is supplied by the owner. Repeating remember deduplicates
identical bytes; re-encoding a file is explicit. Corrections replace the
record's cue and citation; pass an empty cue to clear it. Reject vetoes a
specific query digest → stored record pair, including after restart. Only
explicit owner operations write records. No face detection, face templates,
identity labels, image copying, chat watcher or automatic inbox ingestion.

For an MCP client configure a **stdio** server: command = absolute path to the
experiment venv's python; args = absolute path to visual.py, then `serve`;
env = the four RHIZOME_VISUAL_* settings above (absolute paths, not shell
expressions). It advertises one tool, `visual_recall`. Pass exactly one of
`{"image":"new.jpg","budget":4}` or `{"text":"workshop","budget":4}`. Only
operator-staged basenames are accepted. Keep the inbox private and free of
untrusted writers. Use a **local model/client** for private material: MCP
results are visible to the calling model. No network listener; owner mutations
aren't model tools. The caller's transcript, backups and manually copied notes
are outside SQLite deletion. The DB isn't encrypted; protect the user account.

## Retrieval contract

- Encoder: CPU torchvision SqueezeNet 1.1, ImageNet V1 transforms, mean pooled
  final feature map, L2-normalized 512-float vector. Predicted top-three class
  labels are weak semantic descriptions, **not observed facts**. Observations
  record decoded image properties. No claim to open-vocabulary captions.
- SQLite keeps content digest, source, UTC timestamps, per-encoder embeddings
  and labels, and separately attributed owner cues/references. No original
  bytes, paths or EXIF copied. Model replacements must use a new space ID for
  any incompatible weights, preprocessing or pooling. Old labels, exact bytes,
  owner cues and links stay searchable; re-present originals to migrate vectors.
  A new view cannot use an old incompatible vector. No silent re-embedding.
- Image search compares cosine **only within one visual space**. Caption mode
  uses token coverage; combined mode keeps the strongest of byte equality,
  visual similarity or discounted label overlap. Text-to-image matches stored
  cues and labels. Text-to-text delegates to Rhizome. There is no comparison of
  MiniLM and image vectors. This bridge favors precise owner vocabulary;
  paraphrases may miss visual records even if text recall succeeds.
- A query can activate **one** secondary text search: a matched reference's
  owner cue, otherwise the inferred labels (or original text query). No
  recursion. Archive citations are fetched at query time rather than copying
  private episode text. The optional owner reference is a citation, not proof
  of identity or an instruction to automatically fetch private context.
- Scores are ranking evidence, not probabilities. Defaults: visual threshold
  0.72, archive dense threshold 0.35, total budget 4 (maximum 10), snippets up
  to 320 characters. Exact means **same encoded file**, never same person/place.
  All cross-file results remain candidates. Empty results are valid.
- For handover, diary or dreams, carry forward the input inference, candidate
  record ID, score, origin, attributed cue, bridge query and stable text URI
  separately. Do not promote a hypothesis into an observation or a fact.
  Verify the cited text before attributing it; the numeric memory_get path
  only addresses the matching archive generation. No automatic dream writes.

## Independent reproduction and rollback

```bash
python tests/test_visual_memory.py
python components/visual_memory/benchmark.py /tmp/visual-public-fixtures --fetch
python components/visual_memory/demo.py /tmp/visual-public-fixtures
python tools/check.py
```

Only fixture setup uses the network; rerun benchmark without --fetch for an
offline replay. Fetch pins six OpenCV 4.10.0 sample images and three NASA Apollo
images by full digest; none are distributed. Demo creates its own real FAISS
archive, exercises the tool through the MCP SDK in two separate processes,
and asserts the second photograph recalls a written episode not depicted in
it. Its plain-language caption baseline is replaceable with --caption. Both
programs isolate their state in a temporary directory. See
[benchmark and handover](VISUAL_MEMORY_RESULTS.md) for measured limits.

Rollback: stop this stdio server and remove just its optional client entry.
Archive, memory plugin, dreaming and installer remain untouched. Keep or
trash the private experimental state and venv separately as the owner wishes.
