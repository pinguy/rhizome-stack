# First run

Run `~/.local/bin/rhizome-stack welcome` after installation. Native Linux and
WSL2 share this wizard.

## 1. Choose a backend

Choose OpenAI, Anthropic, NVIDIA NIM, Ollama, another OpenAI-compatible endpoint,
or the advanced GGUF-to-Ollama route. Enter the exact model ID listed by your
provider. Hosted API keys use a hidden prompt and are stored locally with mode
0600 after the catalogue check succeeds.

The wizard checks that the **selected model** is present. If the provider omits
an alias from its catalogue, use the listed ID or configure it manually through
`openclaw configure`. A successful catalogue check is recorded separately from
inference: it does not prove quota, chat permissions, tool calling or generation.

The Ollama backend offers **Ornith 1.5 9B** (`ornith-1.5:9b`, about 6.6 GB)
and **Ornith 1.5 35B-A3B** (`ornith-1.5:35b`, about 23 GB),
plus any already-installed or custom Ollama model ID. Both tags come from
[Ollama's Ornith library](https://ollama.com/library/ornith-1.5).
If the chosen Ornith tag is missing, the wizard asks before any download
(default **No**), runs `ollama pull <tag>` only after permission, and verifies
that the selected tag appears in the catalogue. A successful catalogue check
does not prove inference or available RAM/VRAM. Tags are upstream-managed,
not content hash-pinned; keep that in mind for reproducible installations.

The wizard detects a missing local Ollama CLI when Ollama or GGUF is selected
and offers to install it and start the system service with your approval.
You can install in advance with `./install-linux.sh --with-ollama`. Existing
Ollama installations and services are not changed. On Arch/CachyOS, pacman
installs Ollama and the separate CUDA package when NVIDIA is detected; on
Debian/Ubuntu, the opt-in installer downloads and executes Ollama's official
HTTPS installation script. Review that upstream script if required by your
security policy. The wizard does not automatically download model weights:
use `ollama pull <model>` or import a local GGUF. A custom Ollama API endpoint
is preserved in OpenClaw and the stack environment. GGUF files stay where
you put them. A real model response must still be tested after setup.

Existing provider logins and customised configurations are best handled with
`openclaw configure`; the wizard is intended for initial setup.
Selecting a model adds it to the adapter's visibility list and keeps existing
model aliases, parameters and fallback settings. The first OpenClaw configuration
is retained as `openclaw.json.before-welcome`. Configuration replacements use
exclusive mode-0600 temporary files, so a failed write leaves the previous file
intact.

## 2. Choose optional components

The wizard offers voice, private semantic memory, Jupyter and the core Skills
profile. It can re-run the installed installer for these choices. Voice weights
remain a separate download:

```bash
# Voice builds TinyASR; a current stable Rust toolchain is required.
./install-linux.sh --with-voice --download-models
```

The voice profile also installs the loopback-only Chatterbox Voice Lab. Start it
only after the voice environment exists:

```bash
rhizome-stack voice-lab
```

It prepares a reference from a local audio/video file, generates a preview and
can make that reference the Chatterbox default. Default changes back up the
service drop-in, restart only configured Chatterbox backends, verify the loaded
reference and roll back if verification fails. Voice media stays on the target.

The Skills profile installs into the workspace configured by OpenClaw, preserving
differing existing skill directories. See [integrations](INTEGRATIONS.md).

The reference-machine integrations are also explicit profiles:

```bash
./install-linux.sh --with-strata --download-strata-models
./install-linux.sh --with-comet --download-comet-model
comet-atomic doctor --checksum --deep --device cpu
```

`--reference-profile` selects the portable optional stack, Strata and COMET but
does not imply any large model download. gpu-unlock is never selected by that
profile; see [integrations](INTEGRATIONS.md) and run its dry-run separately.

## 3. Start and test

```bash
rhizome-stack doctor
rhizome-stack start
rhizome-stack smoke
```

Open **http://localhost:8080**, create the first administrator and send a message
to the selected model. Check that an actual response appears. Then try the
specific capabilities you enabled: memory lookup, speech or code execution.
See [maintenance](MAINTENANCE.md) for service logs and common failures.

`start`, `stop` and `status` manage the three core services. Optional services
and timers are enabled separately after their dependencies are configured.

## 4. Register packaged Open WebUI tools

Create an Open WebUI API token and save only the token in a mode-0600 file:

```bash
install -m 600 /dev/null ~/.config/rhizome-stack/openwebui-admin.token
${EDITOR:-vi} ~/.config/rhizome-stack/openwebui-admin.token
python3 ~/.local/share/rhizome-stack/tools/register_openwebui_tools.py \
  --token-file ~/.config/rhizome-stack/openwebui-admin.token
```

Use the matching configuration directory if you set `XDG_CONFIG_HOME`.
Registration preserves matching tool IDs. Compare deployed and shipped hashes
without changing anything, or explicitly update drift after private backups:

```bash
python3 ~/.local/share/rhizome-stack/tools/register_openwebui_tools.py \
  --token-file ~/.config/rhizome-stack/openwebui-admin.token --mode diff
python3 ~/.local/share/rhizome-stack/tools/register_openwebui_tools.py \
  --token-file ~/.config/rhizome-stack/openwebui-admin.token --mode update
```

`rhizome-stack doctor` performs the hash comparison when that default token
file exists (or `OPENWEBUI_ADMIN_TOKEN_FILE` points to another mode-0600 file).
Select the tools in Open WebUI as
needed; the token is read from disk rather than supplied in process arguments.
The registered IDs are `rhizome_memory`, `rhizome_web_search`, `openclaw_agent`,
`minimax_music_3`, `qwen_image` and `wan_video`.

## 5. Import your own knowledge

```bash
rhizome-stack import ~/Documents/manual.pdf --dry-run
rhizome-stack import ~/Documents/manual.pdf
```

PDF and DOCX reading needs the optional memory environment. If invoking the
import command from the system Python, the launcher selects that environment
when it is installed. [Memory guide](MEMORY.md) covers all formats and reindexing.

For Open WebUI memory synchronisation, set `OPENWEBUI_USER_ID` in `stack.env`,
then enable the timer:

```bash
systemctl --user enable --now openwebui-memory-sync.timer
```

Enable the Ollama catalogue timer only when its endpoint is available:

```bash
systemctl --user enable --now openclaw-ollama-model-sync.timer
```

## Clean-target acceptance receipt

Use a disposable native Linux VM or fresh WSL2 distribution with systemd.
Record the source commit, distro/version, native/WSL2, GPU/driver and selected
profile/provider. Start with the base profile before adding optional modules:

```bash
./install-linux.sh --dry-run
./install-linux.sh
~/.local/bin/rhizome-stack doctor
~/.local/bin/rhizome-stack welcome
~/.local/bin/rhizome-stack start
~/.local/bin/rhizome-stack smoke
```

Use `install-wsl.sh` for both installer commands on WSL2. Then open Open WebUI,
select the configured model and send a real message; record whether it replied.
Include `doctor` output and the exit/result of each step. For a failed service:

```bash
journalctl --user -u openclaw-gateway -u openclaw-openwebui-adapter -u open-webui -n 30 --no-pager
```

Review and redact logs before sharing them. A dry run or HTTP smoke test alone
is not a completed installation or browser acceptance receipt. An independent
tester should provide the same receipt; no outside acceptance is recorded yet.
