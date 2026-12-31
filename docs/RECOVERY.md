# Rebuild Rhizome after a machine or disk failure

GitHub is the off-box copy of the **rebuild recipe**, not a disk image. You can
use it to bring up a fresh stack without the original machine. Restoring the
old machine's identity and data is a separate operation.

| In the public repository | Restore separately, in private |
| --- | --- |
| Installer, service templates, version pins, selective patches and smoke checks | Credentials, provider logins, bot tokens, populated configs and local overrides |
| Portable integration code, reference voice source and public model references | Chats, memory and indexes, databases, recordings, personal corrections, model weights and caches |
| Five Rules, portable skills and UCS source | Personal skills and instructions, UCS journals, policy checkpoints and private document collections |
| Lifeboat controller source and example configuration | Existing Lifeboat store, host-specific configuration, checkpoints and receipts |

## 1. Get chat working first

On a supported x86-64 Linux installation with systemd user services (or
[WSL2 with systemd](WSL.md)), clone the public source. If you have a record of
the last working commit, check it out before installing rather than assuming
the newest commit matches your old runtime.

```bash
git clone https://github.com/pinguy/rhizome-stack.git
cd rhizome-stack
./install-linux.sh --dry-run --with-skills
```

Inspect the plan and [known limitations](../KNOWN_LIMITATIONS.md). When ready,
run the same command without `--dry-run`; on WSL2 use `install-wsl.sh`.
Follow [first run](FIRST_RUN.md) to configure one available model locally,
start the core services, and get a real reply in Open WebUI. A responding
health endpoint or a model in the picker is not enough. You can reach this
point without restoring your old chats, downloading every model or installing
every optional profile.

## 2. Restore only what you need

1. **Private continuity:** Restore from your own verified backup, separately
   from Git. Match the runtime version to the database and checkpoint format;
   don't overwrite a running store with a mismatched snapshot. If you have no
   private backup, start with fresh credentials, chats and memory rather than
   trying to recover them from the public checkout.
2. **Reference chat routing:** The [portable Strata setup](INTEGRATIONS.md)
   is not the signed reference Qwen4 deployment. Restore that runtime and
   weights privately, or use an available backend while rebuilding. For the
   reference settings use [Qwen4 on Strata](STRATA_QWEN4_SSD_PREFIX.md) and the
   [routing policy](MAINTENANCE.md#reference-stack-backup). Check both an
   inherited default and an explicitly selected model, including after reopening
   the UI and restarting the gateway.
3. **Speech:** The portable voice profile uses TinyASR. To restore the
   reference CPU dictation path, stage the
   [Parakeet snapshot](../reference/voice/README.md), verify its model assets
   and confirm the backend that actually handled a test clip. Test Pause/Break,
   Scroll Lock and paragraph insertion in an isolated editor; no action should
   submit the draft. For reference read-aloud, see the
   [Scylla's Band integration](STACK_UPDATE_2026-12-10.md#open-webui-speech-scyllas-band-on-cpu).
4. **Skills and UCS:** Fresh workspaces seed the Five Rules without copying a
   personal profile. Add [optional skills](INTEGRATIONS.md#skills) and run
   [UCS](INTEGRATIONS.md#unified-cognition-system) separately if you need it.
   Existing workspace guidance and skill customisations are preserved.
5. **Other components:** Add only the [integrations](INTEGRATIONS.md) you use.
   [Lifeboat](../components/lifeboat/README.md) source does not restore or arm
   the old recovery installation. Don't copy disk mounts, GPU device indexes
   or boot customisations blindly to replacement hardware.

For an exact restore, keep a separate private copy of the files you can't
re-download, somewhere that survives losing the original machine. Keep its
access and recovery instructions available without depending on the machine
being restored. The public repository is enough to start a fresh stack, not
proof that a full restore of the reference machine has been rehearsed.

## Keep the rebuild recipe current

Mirror tested, public-safe changes to this repository: source, templates,
pinned public dependencies and the steps to install, verify and revert them.
Review each diff and run the repository checks and privacy audit before pushing.
Never copy the whole workspace or a live config to GitHub. Publication is not
deployment: it must not restart services, switch models or upgrade the live
stack. Keep model updates notify-only and take upstream OpenClaw security and
essential fixes as tested, reversible backports.
