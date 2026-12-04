# VERDICT

VERDICT is a local-first meeting intelligence prototype for recording a consenting conversation, inspecting its transcript, and reviewing evidence-backed decisions and commitments. Automated output is a suggestion until a person checks and approves it. It is not production-ready or a substitute for human verification.

## Workflow

1. Start a meeting, select microphone, browser-tab audio, or both, and confirm consent. Browser capture permissions and shared-tab audio availability depend on the browser and device.
2. Audio is journaled locally; Whisper Small GPU or Zipformer CPU provides live partials when resource admission permits. Stop and save to finalize the recording. Full-recording refinement and optional offline anonymous speaker clustering run separately; channels do not verify identities.
3. The local intelligence pipeline extracts typed candidate events and validates source quotations against transcript revisions. It proposes task relationships, summary and audit findings. Inspect the audio and exact evidence, correct or reject mistakes, then explicitly approve supported records.
4. The Decision Ledger and Commitment Center retain reviewed records and revision histories. Closure Audit identifies issues such as missing deadlines and unknown personal acceptance. Historical sources retrieve reviewed records and evidence; the fallback is extractive, not an unrestricted answer generator.
5. Create an immutable scoped read-only share of eligible reviewed content. Approved summaries are optional; an unreviewed summary is never silently approved. Links can expire or be revoked. Markdown and JSON export are available.

```mermaid
flowchart LR
 B[Browser capture] --> W[Local audio journal]
 W --> A[Speech recognition and refinement]
 A --> T[Immutable transcript revisions]
 T --> I[Local model and evidence validation]
 I --> R[Human review]
 R --> L[Decision and commitment records]
 L --> C[Closure audit and historical sources]
 R --> S[Restricted read-only share snapshots]
```

React/TypeScript and Vite provide the browser interface. FastAPI, SQLite, AudioWorklet/WebSocket capture, local Whisper/Zipformer, optional Sherpa-ONNX diarization, and Ollama form the local processing stack. SQLite and recordings stay under the configured local data directory. Model inference is resource-admitted and normally scheduled sequentially.

An operator can also configure a supported Google Meet, Teams or Zoom URL and attend through the official client. The operator confirms admission and notice and authorizes browser tab audio; VERDICT does not autonomously join, verify the meeting roster or leave the external call. During recording, a separate restricted companion service can issue individual expiring invitations for private, extractive questions and host-authorized catch-up. Live answers are provisional transcript excerpts, not reviewed records or Qwen-generated answers. The host can access locally stored questions. See [architecture](docs/ARCHITECTURE.md), [security](docs/SECURITY.md), and the [demo runbook](docs/DEMO_RUNBOOK.md).

## Windows setup and launch

Use Windows PowerShell 5.1 or later. The existing installation uses Python 3.11 in `.venv311`, Node/npm and the project-local frontend dependencies. `requirements-bootstrap.txt` is an installed-version snapshot, not a verified clean-install lockfile; review dependency and model licenses before redistribution. Provision the environment and models deliberately; startup does not install or download anything. Models and CUDA files are not included in Git. See [model inventory](models/MODELS.md), [hardware notes](docs/HARDWARE.md), and [model comparison](docs/MODEL_COMPARISON.md). A clean setup on a second machine remains unverified.

From the `verdict` directory:

```powershell
npm run build --prefix apps/frontend -- --configLoader runner
.\scripts\run.ps1
```

Open `http://127.0.0.1:8000/`. The startup script reports missing project Python and a missing frontend build; Uvicorn reports a port binding failure if 8000 is occupied. Stop the server with Ctrl+C. The legacy studio is at `/studio`.

The configured intelligence model defaults to `qwen3:1.7b`; `VERDICT_NOTES_MODEL` can select an already installed compatible Ollama model before launch. Model availability is not proof of inference quality. Whisper Small GPU, Zipformer CPU, and the optional speaker models have distinct hardware needs and admission checks. Do not lower the guards to force a run. An appropriate higher-memory machine can use the same project architecture; actual resource requirements and latency must be measured on that machine.

For a live participant companion, start `.\scripts\companion.ps1` in another window, or `.\scripts\companion.ps1 -LanAddress 192.168.1.42` using the host's actual assigned private address. The host creates each invitation in the recording workspace. LAN HTTP is unencrypted; use non-sensitive rehearsal content or configured, trusted HTTPS. The companion and snapshot listeners are separate; neither exposes admin APIs. Exact setup, fresh-environment migration and model provisioning instructions are in [final acceptance](docs/FINAL_ACCEPTANCE.md) and [model inventory](models/MODELS.md).

## Sharing

Start the separate service in another PowerShell window:

```powershell
.\scripts\share.ps1
```

It defaults to `127.0.0.1:8765`; admin routes remain on loopback port 8000. For an explicitly selected private LAN interface, use the actual assigned RFC1918 address:

```powershell
.\scripts\share.ps1 -LanAddress 192.168.1.42
```

Replace the example address. LAN HTTP is unencrypted: anyone holding the link can read the snapshot until expiry or revocation. Do not use a public network or publish a tunnel. Source quotations require explicit opt-in; audio and admin APIs are not shared. Cross-device access remains unverified. Stop the sharing process with Ctrl+C.

## Validation and demonstration

```powershell
.\scripts\check.ps1
npm run build --prefix apps/frontend -- --configLoader runner
.\.venv311\Scripts\python.exe bench\replay_semantic_response.py
.\scripts\acceptance.ps1
```

The replay uses a retained genuine model response, not fresh inference. Automated fixtures and heuristic scores are not independent semantic acceptance. The most recent exact counts and results are recorded in [progress](docs/PROGRESS.md); real inference is optional and must pass the existing admission checks. No verified sub-two-second end-to-end latency or real two-person diarization accuracy is claimed. Consult [final acceptance](docs/FINAL_ACCEPTANCE.md) and the [demonstration guide](docs/DEMONSTRATION.md) for real capture, review, sharing and LAN steps. If live inference is unavailable, clearly identify any saved meeting used as a backup.

## Security and limitations

The admin service is local, token-protected and separate from the scoped sharing listener. Shares contain immutable snapshots, use token-bearing links, and are read-only. Treat links and local databases as sensitive. Source citations establish provenance, not semantic truth or verified speaker identity. A manual operational correction is not participant acceptance. Processing recovery, fresh model generalization, measured latency, full browser/device acceptance and cross-device sharing remain incomplete. Consult [progress](docs/PROGRESS.md) before relying on a feature.

The tracked Git history contains transcript-derived fixtures; review [repository privacy](docs/REPOSITORY_PRIVACY.md) before publishing further changes or distributing the repository. Do not assume `.gitignore` removes files already tracked or historical commits.

### Low-memory Whisper profile

From the repository directory in PowerShell, start the admin service with:

```powershell
$env:VERDICT_MEMORY_PROFILE = 'low-memory'; .\scripts\run.ps1
```

This opts CUDA Whisper into a 1000 MiB available system RAM admission threshold. The standard default is 1536 MiB. Commit headroom and GPU checks are unchanged. Explicit Whisper budget or OS reserve overrides take precedence. Lower admission can still lead to allocation failures or slower execution; saved audio remains available. Restart the service to apply a change. To restore the default, remove the environment variable with `Remove-Item Env:VERDICT_MEMORY_PROFILE` before starting the service. The environment vocabulary `VERDICT_ASR_VOCABULARY` is also passed to refinement; per-recording vocabulary is currently only sent to live recognition.

## Optional Deepgram cloud transcription

VERDICT is hybrid local-first: recording journals, transcript revisions and intelligence remain local; selecting Deepgram sends meeting audio and the entered vocabulary to Deepgram. Internet access, explicit cloud consent and a Deepgram API key are required. In a private PowerShell session, set the key without placing it in source files, then start VERDICT:

```powershell
$env:DEEPGRAM_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'Deepgram API key' -AsSecureString)).Password
.\scripts\run.ps1
```

Select Deepgram Nova-3 and approve cloud processing in the recording workspace. The key stays on the server. The provider receives one stream per enabled source, so microphone and tab streams can incur separate usage charges. `mip_opt_out=true` is sent; Deepgram states that opted-out speech data is retained only for processing and that request metadata and usage logs remain. See [Deepgram data policy](https://developers.deepgram.com/trust-security/your-data) and [pricing](https://deepgram.com/pricing). Charges and account balance are determined by Deepgram, not this app.

English uses `en-IN`; multilingual uses `multi`. Cloud diarization labels are anonymous and scoped per channel. A disconnect or timestamp discontinuity stops cloud recognition and preserves the local journal; retry is not automatic. Local fallback to Zipformer is opt-in and English-only. Deepgram refinement of historical audio requires the separate Cloud refine confirmation, incurs a new paid request per channel, and selects a new immutable revision. Uploads are limited to 32 MiB per channel; absent stored vocabulary is sent as empty. A complete cloud live transcript is not automatically retranscribed.

No real Deepgram inference has been verified in this workspace. Local Whisper, Zipformer and audio-only modes remain available. Private companion Q&A remains extractive; this change does not enable concurrent Qwen inference. Deepgram does not establish the correctness of downstream Qwen extraction.
