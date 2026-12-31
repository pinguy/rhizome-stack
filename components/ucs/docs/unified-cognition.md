# Unified Cognition System

[`UnifiedCognitionSystem.py`](../UnifiedCognitionSystem.py) is the framework-integrated v0.7.16 runtime. [The CLI](../scripts/run_ucs.py) calls its Python API directly; the same path serves embedded callers. [ucs_runtime.py](../ucs_runtime.py) owns the skill registry, execution journal and typed-board adapter.

Rhizome Stack pins the [public Skills source](https://github.com/pinguy/Skills)
as `ucs_git` in its [version manifest](../../../manifests/versions.json). This
distribution resolves the bundled skills and blackboard from the adjacent
`components/skills/` directory. The runtime entry point, sandbox and pinned
operational core are otherwise unchanged. For setup, see the
[stack integration guide](../../../docs/INTEGRATIONS.md#unified-cognition-system).

## Architecture and current boundaries

| Component | Current behaviour | Boundary |
| --- | --- | --- |
| Operational framework | Loads the approved [`framework/CORE.md`](../framework/CORE.md), verifies its pinned SHA-256 and records the contract in every run receipt | Baseline policy context only; enforcement and tool permission remain host/runtime responsibilities |
| Operational skills | Procedures, invariants, helpers and acceptance checks under the stack’s `components/skills/` | UCS selects and loads entrypoints; the host executes tools and scripts |
| `ABM_Orchestrator` | Starts with the predicted expert plus a critic, then escalates to the remaining council when requested outcome checks do not pass | Built-in drafts unless a model callback is supplied; `expert_mode="full"` restores all-four execution |
| `VerifiableRewardEngine` | Scores process, constraint and outcome checks; retains an exportable audit trace | A pass establishes only what the configured verifier checked |
| Expert policy | A PyTorch replay learner with `gamma=0` learns from outcome-checked contributions, routes experts and saves inert JSON checkpoints after verified updates | Does not train the injected language model; checkpoint schema/hash/shape checks fail safely to an older compatible checkpoint |
| `EnhancedMemorySystem` | Keeps complete durable records in SQLite and supports a replaceable retrieval backend | Local fallback ranks all rows with lexical plus hashing-vector similarity; historical content remains labelled as fallible |
| `RSCI_Enhanced` | Maintains a concept graph with embedding-based operations | Defaults to hash vectors; supply a trained Word2Vec-compatible model for semantic embeddings |
| `SingularityMind` and trust-flow | Update concept dynamics and calculate flow state | Fractal training/validation metrics are simulated; the flow model is not a benchmark of agent reliability |
| PDF processor | Extracts text and detects possible book/section boundaries | Explicit `process_pdfs()` call; extracted documents are not automatically ingested into memory or model context |
| PauseLang bridge | Compiles proposals into temporal VM frames, validates CRCs, reassembles UTF-8 messages | Local queue or injected streams; no automatic network/audio receiver |
| `LiveRealityChecker` | Calls a supplied fact-checking adapter | Returns `unavailable` when none is configured; no built-in web search |

There are three separate blackboard uses here:

- `ucs.abm_orchestrator.blackboard` holds scored expert contributions and synthesis in memory.
- `ucs.blackboard` receives PauseLang proposals in memory.
- [`skills/blackboard`](../../skills/blackboard/SKILL.md) provides the durable typed board with provenance, ownership, protected-target checks and completion gates.

Pass an existing typed board as `blackboard_path` to import current constraints and bounded recent context, then append the final synthesis and receipts through the board helper. Internal working boards stay in memory. PauseLang proposals remain transport data and are not promoted into user decisions or automatically acted on. A council host can pass its board through the same adapter; route ownership and the visible room transcript remain host responsibilities.

## Embed the runtime

Run this from `components/ucs/` in the UCS environment. It exercises the real callback path using a deliberately trivial fixture; replace `answer_fixture` with your model client when integrating.

```python
import tempfile
from pathlib import Path

from UnifiedCognitionSystem import UnifiedCognitionSystem


def answer_fixture(prompt: str) -> str:
    # Test fixture only: no language model is called here.
    return "42"


with tempfile.TemporaryDirectory(prefix="ucs_example_") as directory:
    ucs = UnifiedCognitionSystem(
        memory_db_path=str(Path(directory) / "memory.db"),
        pdf_dir=directory,
        agent_callable=answer_fixture,
        random_seed=7,
    )
    try:
        report = ucs.solve_with_abm(
            "What is 6 multiplied by 7? Return only the number.",
            context={"rlvr": {"expected_numeric": 42}},
            return_report=True,
        )
        print(report.answer)
        print(report.verification_scope, report.outcome_verifiers_passed)
        assert report.answer == "42"
        assert report.outcome_verifiers_passed
    finally:
        ucs.shutdown()
```

The callback contract is synchronous `prompt: str -> str`. UCS supplies role, task, context, prior answer and a local draft. Configure endpoint, credentials, token limits and request timeout in your model client. The default round limit is four; it does not impose a timeout on a blocking callback. A callback exception or empty response falls back to the local draft and records a risk, `generation_source="fallback"`, and a report warning. The CLI exits nonzero on fallback. Inspect `report.contributions` when diagnosing a model connection.

Use `ucs.set_agent_callable(your_callable)` to replace the callback after construction. A `live_query_function(topic)` can separately return a dictionary containing `status`, `summary`, `source` and `timestamp`; source quality remains the adapter's responsibility.

The CLI accepts `--context /path/to/context.json` for the same task context. For example, `{"rlvr": {"expected_numeric": 42}}` checks a numerical fixture. Executable verifiers require a trusted context file and explicit `--allow-executable-verifiers` on the CLI; a flag inside task data cannot enable them. The client accepts `--timeout` and `--max-tokens`; without explicit outcome checks the report correctly remains process-only.

## Skills, memory and the durable board

`solve_with_abm()` prepares context before any model call:

1. Load the bounded operational core. It is a separate baseline layer, not a selectable skill.
2. Read and validate the attached typed board. `needs_user`, `blocked` and `completed` prevent new work; protected board targets are rejected.
3. Select up to two skills by lexical overlap with their names/descriptions and load their full `SKILL.md` bodies. Scripts/references are not automatically executed or loaded.
4. Retrieve up to three relevant memories, with source IDs, dates, run IDs and evidence labels.
5. Pass this context to the selected experts (and any verification-triggered escalation), then save the final report and append inference/evidence to the attached board.

Use `skill_names=["check-notes-first", "invariant-guarded-debugging"]` on a solve to choose exact procedures. `skill_names=[]` disables selection for that call. `enable_skill_context=False` and `enable_memory_recall=False` disable the respective features at construction. The default registry is the stack’s `components/skills/`; `skills_dir` can select another compatible registry.

The framework has its own 12,000-character budget and defaults to the pinned `framework/CORE.md`. A custom `framework_path=/path/to/core.md` also requires its deliberately approved digest through `framework_sha256=...`. The loader then requires the ordered five-rule pipeline plus the precedence, human-agency, source-trust, mutation and response-closure boundaries. A changed hash, missing boundary or reordered invariant fails before model invocation. `enable_framework_context=False` is an explicit opt-out for hosts that supply an equivalent baseline elsewhere.

Skill bodies share a 24,000-character budget. Automatic selections that do not fit are named in `context_sources.omitted_skills` and report warnings; an explicit selection that cannot fit raises before model invocation. Memory recall has a 6,000-character budget, with 2,000 characters per content excerpt. Read a truncated prior through `retrieve_memory()` and its originating run receipt before reusing a procedure. Pass `memory_retrieval_backend` to integrate a stronger host index while retaining SQLite as the source of record; backend failure is visible and falls back locally.

Board context has a 16,000-character budget. User decisions, policy and active route ownership are preserved together; if they cannot fit, the solve fails rather than silently dropping constraints. Up to three recent entries from each relevant typed collection are included when they fit. Prompt instructions are not a replacement for a tool executor's permission checks.

The runtime adds `_ucs` to a copy of the caller's context, leaving the supplied dictionary unchanged. `report.context_sources` records selected skill paths/hashes, memory IDs/timestamps and the input board revision. Model-generated text is never promoted into authenticated user decisions.

### Board publication and recovery

From `components/ucs/`, create a board using the existing helper, then supply its path to UCS:

```bash
python ../skills/blackboard/scripts/blackboard.py init /path/to/board.json \
  --goal "Investigate service restart failures" --model host/router
python scripts/run_ucs.py --memory /path/to/memory.db --board /path/to/board.json \
  --task "Investigate service restart failures"
```

Publication atomically appends a proposal to `inferences` and a receipt to `evidence`; hard verification failures also enter `failed_attempts`. It does not create an independent `PASS:`, change the task's status, claim a route, or bypass existing ownership/approval rules. The same mechanism works on council boards without posting to the visible room.

The run is saved before publication. If the board revision changes during generation, UCS raises with the saved run ID. Inspect the changed board and reconcile whether the answer still applies, then call `ucs.publish_run(run_id, expected_revision=current_revision)`. This does not call the model or re-execute tests. An identical report/run ID is deduplicated; a conflicting report under that ID is rejected.

`ucs.get_handover()` returns recent run summaries, evidence and current board context. A `finished` run means the report was saved, not that acceptance tests passed. A `failed` run records its error; a `running` run after interruption requires checking actual worker/side-effect state before retry. There is no automatic resumption or claim that an interrupted worker is still alive.

### Learning and verification

With RLVR enabled, expert confidence and policy replay update only when an outcome verifier ran. Process structure and substring constraints alone cannot earn a reliability update. A hard-check failure supplies zero policy reward even when another outcome check passes. The verifier's scope still matters: parsing code is a narrower outcome than executing meaningful task tests.

## Read the evidence correctly

`return_report=True` returns a `SolveReport`; `report.as_dict()` includes contributions, critiques, scores, verifier results and policy-training counters.

| Field or check | What it establishes |
| --- | --- |
| `converged` | Successive syntheses met the text-similarity/improvement stopping rule and applicable hard checks |
| `process_reward` | Basic response structure, such as non-empty text and declared tests/risks/assumptions |
| `constraint_reward` | Requested content constraints, such as required or forbidden text |
| `outcome_verifiers_run` / `outcome_verifiers_passed` | Whether configured outcome checks ran and all passed |
| `hard_verifiers_passed` | All checks marked hard passed; inspect which checks were configured |
| `rl_training_steps` | The expert-policy optimiser ran; does not demonstrate better task performance |

Convergence is a stopping condition, not proof of correctness. An outcome check can be narrow: Python syntax proves parsability and JSON-key checks prove shape. Numeric verification accepts only a numeric-only answer or a JSON object whose `answer` field is numeric; numbers buried in prose are rejected. Choose a verifier that matches the actual acceptance criteria.

For deterministic task checks, use `ucs.register_rlvr_verifier(name, callback, hard=True)`. Its callback receives `(AgentResponse, problem, context)` and can return `(passed, details)`. Tests and expected results should come from a trusted task specification, not be accepted uncritically from the candidate being tested.

`context["rlvr"]["executable_tests"]` supports command lists, temporary fixture files, timeouts, expected exit codes and output patterns. In Python, a trusted host must wrap that RLVR mapping with `trusted_verifier_config(...)`; JSON alone cannot authorise execution. Candidate material runs under Bubblewrap with a cleared environment, no host network, restricted read-only runtime mounts, a disposable writable work directory and resource ceilings. The verifier fails closed if Bubblewrap is unavailable. The command/test specification itself remains trusted host configuration; retrieved or model-produced instructions must never grant that authority.

Call `ucs.export_rlvr_audit(path)` to save the full verifier trace. Every solve also saves its complete report, including all contribution verifier results, under a unique `run_id` in SQLite's `ucs_runs` table. `ucs.run_journal.get(run_id)` retrieves it. Memory metadata retains the run ID and final evidence scope/results.

## Persistence and lifecycle

Pass an explicit `memory_db_path` to retain memory between instances, and create its parent directory first. With no path, UCS writes `LLM_Memory.db` in the working directory. The demonstration's temporary directory is intentionally discarded.

SQLite memories, complete memory archives, run reports and expert-policy checkpoints are persisted automatically; an attached typed board is durable too. Policy checkpoints contain model weights, optimiser state, counters and bounded replay as checksummed JSON rather than executable pickle. A corrupt or incompatible newest checkpoint is skipped in favour of an older compatible one. Concept graphs, internal blackboards, confidence counts and the in-memory audit log are still process-local. Saved reports preserve verifier evidence from each solve. Export standalone audits when needed, and keep runtime output outside the checkout.

Use `try/finally` and call `ucs.shutdown()` to stop the transport receiver and close the database. Constructors seed Python, NumPy and PyTorch's global random generators; creating an instance can therefore affect other randomised work in the same process.

PDF processing is explicit:

```python
# On an existing UCS instance with pdf_dir set to your input directory:
results = ucs.process_pdfs()
ucs.save_pdf_results(results, output_file="/your/output/pdf_texts.json")
```

Choose an existing output directory. This saves extraction results, not a search index or an automatically populated memory corpus.

## PauseLang transport

The embedded VM and bridge use frame protocol version `715` with VM build `v0.7.16-UCS` (updated 2026-12-16; previous frame protocol `714` / VM `v0.7.14-UCS`). This copy is maintained here; changes to the separate PauseLang repository do not automatically update it.

`compile_pauselang_message()` returns packets containing `pause_stream`, `data_stream`, labels and metadata. `inject_pauselang_stream()` executes and validates received frames, returning a proposal once the complete message has been assembled. Packets carry both duration and integer data streams; WAV export alone is not an implemented end-to-end audio decoder.

`send_pauselang_message()` delivers synchronously unless the receiver was started with `start_pauselang_bridge()`. In asynchronous mode a successful send means the frames were queued, not that the receiver accepted the complete message. CRC32 detects corruption; it does not authenticate senders or authorise their proposals.

The bridge supports gas limits, strict memory mode, frame/message CRCs and bounded frame counts. The checks exercise deterministic local frame delivery and rejection. They do not establish reliability over a real noisy network or audio link.

## Validation

From `components/ucs/`, with UCS requirements installed:

```bash
python scripts/check_repo.py
python -m compileall -q UnifiedCognitionSystem.py ucs_runtime.py ucs_security.py skills scripts tests
python UnifiedCognitionSystem.py
python -m unittest discover -s tests -v
python scripts/build_release.py --output Skills.zip
```

The test suite also checks full archive/restore round trips, old-memory retrieval beyond the former 500-row cutoff, strict numeric answers, sandbox refusal/isolation, preservation of passing executable candidates, adaptive expert-call counts, policy checkpoint restore/fallback, approved framework hashes, PauseLang reconstruction and corruption rejection. The release builder extracts the produced ZIP into a clean directory, repeats repository/compile/unit checks and executes the documented CLI before atomically replacing the artefact.

The demo prints diagnostic text around its JSON summary; its entire stdout is not one JSON document. CI runs it separately from the assertions. These checks cover runtime plumbing and selected failure paths, not model quality, autonomous task success or scientific claims about cognition.

The framework tests inspect actual HTTP prompts, SQLite rows, board contents and a fresh-process handover. Run the VM checks separately with `python UnifiedCognitionSystem.py --self-test` or an individual example with `python UnifiedCognitionSystem.py --demo area`.
