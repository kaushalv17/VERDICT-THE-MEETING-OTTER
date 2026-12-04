# VERDICT consolidated acceptance checklist

This is a test plan, not a record that these tests have passed. Run it only with consenting participants and suitable resources. Keep a previously recorded real meeting available as a clearly labelled fallback; never present fixtures as live inference.

## Launch and sharing

From the project root:

```powershell
npm run build --prefix apps/frontend -- --configLoader runner
.\scripts\run.ps1
```

In a second PowerShell window, use `.\scripts\share.ps1` for same-device sharing. For explicit LAN sharing, first find the private IPv4 address assigned to the intended interface with `Get-NetIPAddress -AddressFamily IPv4`, then start only the restricted sharing service with:

```powershell
.\scripts\share.ps1 -LanAddress 192.168.1.42
```

Replace the example with the actual private IPv4 address; the script validates that it is assigned locally. The admin application stays on loopback. Enter the same address in the meeting share controls. HTTP shares are unencrypted on the selected network; anyone holding the link can read its snapshot until expiry or revocation. Do not use public networks or bind administrative APIs to LAN. No firewall rules are changed automatically. If necessary, an administrator can add a narrowly scoped rule on a Windows Private network only:

```powershell
New-NetFirewallRule -DisplayName 'VERDICT read-only sharing' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8765 -Profile Private -RemoteAddress LocalSubnet
```

Remove that rule after testing if it is no longer needed using `Remove-NetFirewallRule -DisplayName 'VERDICT read-only sharing'` in an elevated PowerShell. Do not disable the firewall. A URL with 127.0.0.1 cannot work from another device.

## Recording and processing

1. In Chrome, open the local application, create a meeting with a clear title, select microphone and shared browser tab, obtain participant consent, and enable tab audio in the picker. Speak a genuine two-person conversation with an explicit decision, a proposed alternative, an assignment without personal acceptance, and a later owner or deadline change. Repeat the capture in Edge.
2. Check audio levels and live transcript, confirm microphone and tab channel labels do not claim speaker identity, and record actual capture-to-browser display and stabilization timing using external synchronized measurement. Engineering Lab provides sampled audio-clock-to-paint-opportunity estimates, browser send-to-ack round trips, journal timing and Whisper decode/queue samples. Audio-clock estimates exclude device latency and depend on ASR timestamps and browser scheduling; they do not prove actual word stabilization latency. Do not infer latency from update interval. Verify target <2 seconds only if measured.
3. Stop and Save. Confirm navigation to the saved meeting, playable audio for each recorded channel, actual processing states, and a refined transcript revision. Check words, timestamps, tail speech and pauses against saved audio. Check a browser refresh interruption separately and verify only acknowledged audio is claimed preserved.
4. With optional models installed as in `docs/DIARIZATION.md`, select Analyze speakers offline on a stopped meeting of under ten minutes per channel. Inspect anonymous clusters against the saved two-person audio and correct misattributions. Verify overlap and unknown-speaker behavior; measure confusion and missed speech. No accuracy target is currently verified.
5. Inspect generated candidates and the draft summary. Compare each with the actual source, check that proposals and assignments do not claim acceptance, correct/reject errors, and explicitly approve only what is supported. Check that notes generation failures show actionable state and that audio remains available.

## Review, audit and history

6. Inspect source quotations and play from each source timestamp. Check revision history and the immutable source transcript. Review a commitment, link a genuine owner/deadline candidate, and confirm old values remain in history. Restore a prior state as a labelled manual correction and verify acceptance is unknown after an owner change.
7. Review two decisions from different meetings. Link a replacing decision only when its evidence supports the relationship, and verify both versions and their source meetings remain accessible. Change a source transcript and verify stale warnings.
8. Inspect closure states and missing owner/deadline, unresolved proposal and unreviewed-candidate issues. Empty extraction must not be represented as clean analysis. Use Ctrl+K to search for a title, transcript phrase, decision and commitment. Use Historical sources to submit a question and inspect the returned records and source evidence. The optional local model selects exact retrieved excerpts, and invalid quotations are rejected. It is an extractive selection rather than unrestricted synthesis; semantic correctness still requires review.

## Sharing, export and diagnostics

9. Approve a summary, create a scoped share, optionally authorize evidence quotations, and open its one-time-displayed link in another browser window. Check scope, no audio or other meeting access, expiry and revocation. For LAN testing, open the configured private-address link on a second device on the same network and record the observed result; this has not yet been verified.
10. Download Markdown and JSON, inspect review labels and source scope, and use the browser print function if required. Verify an old or modified transcript does not silently reuse a newer summary. Open Engineering Lab and verify stored frames and persisted job states; unknown metrics must remain unavailable.
11. Disconnect the internet while leaving local services and installed models available; verify recording, local processing and same-device share as hardware permits. Run `./scripts/check.ps1` and `npm run build --prefix apps/frontend -- --configLoader runner`. Independently run the existing semantic benchmark with the installed model and manually adjudicate the report; tests using mock model responses are not genuine model acceptance.

The current application does not yet provide a complete historical-question synthesis, reliable measured latency, fully supervised journal replay, a complete organizational memory graph, or proven semantic extraction accuracy. Keep these omissions visible in any demonstration.


## Automated readiness entry point

Run `.\scripts\acceptance.ps1` for installed-file checks, local Ollama availability, automated tests and a production frontend build. Add `-RunInference` only when explicitly choosing to run the real semantic fixture benchmark; it uses the existing admission safeguard and writes sensitive results under ignored `data/`. PASS and FAIL report actual checks, BLOCKED reports missing requirements, and UNTESTED remains unverified. The script does not download models or change services/firewall settings. See `docs/MODEL_COMPARISON.md` for an optional controlled Qwen comparison and `docs/DEMONSTRATION.md` for a real-meeting script.

For saved-audio transcript scoring, prepare a JSON manifest containing `samples`, each with `id`, manually authored `reference`, saved `hypothesis`, and optional `terms` categories. Run `.\.venv311\Scripts\python.exe bench\score_meetings.py <manifest.json> --output data\asr_score.json`. This measures WER/CER, one optimal word edit alignment, repeated adjacent words and lexical terms. Boundary, silence and actual browser timing require independently labelled evidence and are explicitly unavailable in this score.


## Current acceptance matrix (2026-12-03)

Implemented and automated-tested describe code paths exercised in controlled tests. They are not real-device passes. Replay-tested refers to retained responses, not new inference. Follow the numbered procedure above and record an observed result for each real-device item.

| Acceptance item | Current evidence | Real-device status |
|---|---|---|
| Chrome microphone capture | Implemented; client protocol automated-tested | Untested |
| Edge microphone capture | Implemented; client protocol automated-tested | Untested |
| Browser-tab audio | Implemented; client protocol automated-tested | Untested |
| Live transcription | Implemented; worker and client controlled tests | Untested end to end |
| Live latency under two seconds | Instrumentation implemented | Untested; target not established |
| Two-person speaker diarization | Optional provider implemented; controlled tests | Blocked/unverified on real two-person audio |
| Stop and Save | Implemented; client and journal automated-tested | Untested end to end |
| Automatic refinement | Implemented; pipeline controlled tests | Untested end to end |
| Automatic intelligence | Implemented; saved-response replay tested | Fresh run blocked by admission; end to end untested |
| Summary | Implemented; revision and replay tested | Human semantic acceptance untested |
| Decisions | Implemented; replay and review tested | Fresh quality acceptance untested |
| Commitments | Implemented; replay and review tested | Fresh quality acceptance untested |
| Ownership history | Implemented; automated and replay tested | Untested end to end |
| Deadline history | Implemented; automated and replay tested | Untested end to end |
| Human review | Implemented; transaction and stale-write tests | Browser workflow untested |
| Evidence playback | Implemented; source and playback tests | Real-device seeking untested |
| Decision supersession | Implemented; automated-tested | Browser workflow untested |
| Closure Audit | Implemented; automated-tested | Human operational acceptance untested |
| Historical questions | Retrieval and exact excerpt selection implemented; automated-tested | Real-model evaluation untested |
| Restricted read-only sharing | Implemented; authorization tests | Browser and LAN untested |
| Cross-device LAN | Explicit opt-in supported | Untested |
| Share revocation | Implemented; automated-tested | Real-device workflow untested |
| Markdown and JSON export | Implemented; automated-tested | Manual content review untested |
| Interrupted recording recovery | Implemented; journal tests | Browser interruption untested |
| Processing restart recovery | Interrupted jobs marked failed for explicit retry; automated-tested | Automatic supervised replay not implemented |
| Offline operation | Local-first design and local assets | End-to-end offline test untested |
| Reference-driven interface | Implemented from supplied references | Visual comparison in a functioning browser untested |

The initial public checkpoint tracks `server/tests/fixtures/verdict_3_actual.json`, documented as derived from a selected real transcript revision, and its expected adjudication. Review consent and publication scope before any deliberate removal or history remediation. No published history was rewritten in this session.

## Reference and media checkpoint (2026-12-03)

The final showcase was inspected at `C:\Users\DELL\Downloads\VERDICT Glassmorphism Product Showcase.png`. The overview and meeting interface have not been visually compared to browser screenshots. The streaming header player and scoped media-cookie authorization are implemented and the latter has isolated gateway coverage; interactive playback, evidence seeking, media controls and cross-browser behavior remain untested. The actual two-person diarization, model accuracy, latency, capture, LAN, offline and full recovery checks in the matrix above remain open. Tests and a retained-response replay are not production acceptance. See the latest entry in `PROGRESS.md` for exact results and remaining work.

## Audio streaming follow-up (2026-12-03)

Read-only frame queries now close SQLite cursors and connections within each worker operation; no database resource survives a generator yield. Isolated cross-thread, cancellation/closure, connection-failure, concurrent range, authorization and real Uvicorn disconnect tests pass. Suffix ranges are supported. This is not real Edge playback acceptance: test player controls, rapid seeking/channel changes, navigation and server logs on the user's device. A Windows transport reset after cancellation has not been independently reproduced after the fix; do not classify any remaining reset as benign without inspecting its context. Full combined operational review, independent semantic accuracy, measured speech latency, two-person diarization, cross-device LAN and fresh admitted inference remain outstanding. See the latest `PROGRESS.md` entry for exact checks and counts.

## Product continuation (2026-12-03)

User-provided screenshots demonstrate the earlier saved-meeting review, audit, audio player and private-window share. They do not verify the new modal or structured viewer added in this checkpoint. New isolated tests cover share eligibility, escaping, immutable snapshot behavior, restricted routes and review fingerprints. Run a real keyboard and screen-reader pass on the dialog (focus, Escape and restoration), compare viewer/print on desktop and mobile, and test private-LAN sharing from a second device. Review historical source labels and citations with multiple real reviewed meetings. Fresh-model independent semantic evaluation, automatic reopening extraction, real two-person diarization, final stabilization latency, clean installation and full recovery acceptance remain open. See `PROGRESS.md` and `REPOSITORY_PRIVACY.md`; do not claim production readiness.

## Core engineering continuation (2026-12-03)

Versioned reopening suggestions, discontinuity handling, separated partial/final audio-position samples, speaker interval-union correction, an independent-annotation scoring tool, and fixture-backed two-meeting review/share coverage were added. Strict old-request replay remains intact. Speaker CPU admission was denied (732 MiB available; 2312 MiB required) and no real model benchmark was run. The new recognition and model-contract behavior still needs genuine audio and fresh model acceptance. Browser capture, true word stabilization timing, cross-device sharing, independent multi-domain accuracy and restart recovery remain unverified. Existing tracked transcript-derived fixtures remain a public-history risk. See the latest `PROGRESS.md` entry for commands, scope and exact validation.

## Release acceptance matrix (2026-12-03 continuation)

Status legend: **A** implemented and automated-tested; **U** real-device acceptance unverified; **B** hardware admission blocked; **P** partially implemented; **M** missing. The user's earlier screenshots demonstrate the prior saved-meeting review and private-window sharing workflow; they do not establish all current device checks.

| Requirement | Status and evidence |
|---|---|
| Microphone, shared tab, combined capture | A: client protocol/cleanup fixtures, including combined and stopped share. U: Chrome/Edge device tests. |
| Recognition accuracy and live latency | P: rolling context and sampled timing; B/U: no fresh recognition benchmark or measured stabilization target. |
| Speaker separation | A: anonymous offline provider and controlled attribution tests. B: previous 732 MiB/2312 MiB admission denial; no genuine two-speaker score. |
| Intelligence quality | P: versioned extraction, 12 synthetic dev/held-out scenarios and heuristic scorer. U: no fresh model evaluation or human adjudication. |
| Evidence and lifecycle | A: exact quote validation, revision guards and isolated review/lifecycle tests. U: full independent human acceptance. |
| Cross-meeting memory | A: reviewed supersession and archived-source retrieval tests; extractive fallback. P: broad natural-language answer completeness. |
| Human review and Closure Audit | A: transactional and fixture-backed tests; user reported earlier saved-meeting demonstration. |
| Snapshot sharing and revocation | A: scoped, escaped immutable snapshot tests; user reported earlier private-window share. U: current dialog keyboard/print and cross-device LAN. |
| Restart recovery | A: interrupted jobs, orphan-attempt cleanup and journal tests. P: automatic supervised processing replay and real restart acceptance. |
| Public repository privacy | P: four private fixture copies preserved locally and public working-tree copies removed. B: previous Git history and index remain until authorized release actions. |
| Reproducible installation | P: startup scripts and dependency snapshot; U: clean installation on another machine. |

For a later admitted model test, select one installed model in PowerShell, then run the held-out suite; use a different output filename for the second model and never load both concurrently:

```powershell
$env:VERDICT_NOTES_MODEL = 'qwen3:1.7b'
.\.venv311\Scripts\python.exe bench\evaluate_synthetic.py --split heldout --run --output .\data\synthetic-1.7b.json
$env:VERDICT_NOTES_MODEL = 'qwen3:4b-q4_K_M'
.\.venv311\Scripts\python.exe bench\evaluate_synthetic.py --split heldout --run --output .\data\synthetic-4b.json
```

Run only if the existing admission policy permits; stop on a denied admission. The scorer is heuristic and cannot certify target quality without human adjudication. See `docs/DIARIZATION.md` for annotation and scorer commands and `docs/PROGRESS.md` for validation and limitations.

## Workspace continuation and migration (2026-12-04)

Implemented a shared editorial workspace palette and a matching read-only share template, session-scoped telemetry reporting, truthful worker confirmation in the live UI, and durable audio-timeline highlights. Evidence and source review remain subject to human review. Headless Edge captures `workspace-overview.png` and `landing-mobile-verified.png` show the API-unavailable overview and 390 CSS-pixel landing layout; no end-to-end live capture or full page-by-page acceptance is claimed. Independent scope and unresolved work are listed in the latest PROGRESS.md entry. Existing models and private fixtures were preserved; automatic fallback, language selection, model-quality evaluation, and complete restart supervision remain unfinished.

The following is a migration procedure to attempt on another Windows laptop, not a verified clean-install guarantee. Transfer a private copy of the project, needed licensed models and any desired data separately; do not overwrite an existing data directory. `requirements-bootstrap.txt` is a snapshot rather than a verified lockfile. Install Python 3.11 and Node using approved local installation procedures, then in the project root:

```powershell
py -3.11 -m venv .venv311
.\.venv311\Scripts\python.exe -m pip install -r requirements-bootstrap.txt
npm ci --prefix apps/frontend
npm run build --prefix apps/frontend -- --configLoader runner
.\scripts\check.ps1
.\scripts\run.ps1
```

Provision the existing local model files under the paths documented in `models/MODELS.md`, install/configure Ollama and its local model separately, and preserve the configured private data directory before migration. The database initializes missing tables when opened, but backup and restore on a second machine has not been validated. Review model/dependency licenses and the repository history and private-fixture limitations in `REPOSITORY_PRIVACY.md` before distribution. Use `scripts/acceptance.ps1` on the target machine and perform the documented real capture, speaker, offline, recovery and sharing checks; do not infer them from this machine's automated results.

Final automated validation for this continuation: `scripts/check.ps1` and `scripts/acceptance.ps1` passed 145 Python and 16 JavaScript tests; acceptance also passed the frontend production build. The standalone production build passed, and the strict retained-response replay completed with semantic adjudication still required. Acceptance explicitly left real inference, device capture, LAN, genuine two-speaker accuracy, real latency and offline end-to-end untested. The build retains a warning about the public image URL; the built asset was verified served in the local preview.

## Functional continuation acceptance (2026-12-04)

Implemented and automated-tested: opt-in sequential Whisper-to-Zipformer startup fallback with admission delegated to the existing workers, audio-only degradation, persisted requested/actual engine and failure reasons; selected or automatic Whisper language configuration and matching refinement configuration; literal multiword deadline history and field citation offsets; generic multi-meeting outstanding commitment/audit retrieval; revision-safe intelligence failure handling; and protection of selected speaker labels during refinement. Tests use isolated databases, scripted workers, or mocked models. They do not establish real model accuracy or browser/device acceptance. See the latest PROGRESS.md for changed files and precise limitations.

Not implemented: fallback after an engine has already started and subsequently fails; comprehensive semantic entailment, task identity, multi-event recovery and independent entity/deadline scoring; complete natural-language coverage across meetings; supervised automatic reconnect and worker replay; confirmed-speaker label transfer through refinement; optional Jira/Azure webhook delivery. Current execution does not constitute product readiness.

Final checks: `scripts/check.ps1` passed 163 Python and 17 JavaScript tests (38 FastAPI deprecation warnings), standalone frontend production build passed, and `scripts/acceptance.ps1` passed the same test counts and production build. `bench/replay_semantic_response.py` completed with strict retained-response provenance; its semantic `passed` field is false pending human adjudication. No new browser screenshots, fresh inference, real fallback, speaker benchmark, or live-device tests were performed.

### Migration and later hardware acceptance

The earlier setup commands in this file remain an unverified migration recipe; create a fresh `.venv311` on the destination rather than copying a virtual environment. Transfer the source privately, excluding ignored local data and respecting repository privacy history. Provision compatible, licensed copies of `models/faster-whisper-small/`, `models/sherpa-onnx-streaming-zipformer-en-2023-06-26/`, and optionally `models/speaker-diarization/`; provision compatible project-local CUDA DLLs in `runtime/cuda12/`. Configure local Ollama and provision the selected model separately. The dependency snapshot is not a reproducible lock and exact source/license provenance remains to be verified; see `models/MODELS.md`. After provisioning, from the project root on the destination:

```powershell
py -3.11 -m venv .venv311
.\.venv311\Scripts\python.exe -m pip install -r requirements-bootstrap.txt
npm ci --prefix apps/frontend
ollama list
npm run build --prefix apps/frontend -- --configLoader runner
.\scripts\check.ps1
.\scripts\run.ps1
```

Stop the admin and sharing processes before copying any desired private database; back it up first and keep any SQLite journal/WAL files with it. Restore to a new private directory, do not overwrite existing data, and set `$env:VERDICT_DATA_DIR` to that directory in each shell before launching the admin or sharing service. Default storage is the project `data` directory. In a second PowerShell window use `.\scripts\share.ps1` for loopback or `.\scripts\share.ps1 -LanAddress <assigned-private-IPv4>` for a deliberately selected private LAN; LAN HTTP is unencrypted. Stop each process with Ctrl+C. These migration and restoration steps have not been validated on a second machine.

After existing admission checks permit it, test real Whisper startup, opt-in CPU fallback on a controlled denial, audio-only capture on denial of both engines, and transcription/refinement for the selected language. Verify consent, acknowledgements, interrupted audio recovery, browser refresh and device disconnection. Use the independently annotated two-person workflow and exact commands in `docs/DIARIZATION.md`; keep recordings and annotations private. Execute `.\scripts\acceptance.ps1` and the held-out benchmark commands listed earlier only when resources permit, stop after admission denial, and obtain independent semantic adjudication. Separately check restricted LAN access, offline operation, browser controls and actual latency; no result is implied by the automated suite.

## Consolidated acceptance matrix — 2026-12-04

| Area | Implemented and automated-test evidence | Acceptance or implementation gap |
|---|---|---|
| Deadline semantics | Selected conflict checks clear optional dates while retaining events; literal field provenance retained. `test_ollama_notes.py` | General semantic entailment, relative-date normalization and independent deadline accuracy remain unverified. |
| Identity and lifecycle | Distinct-owner collisions remain separate; orphan relationships are shown and must be linked or rejected. `test_reconciliation.py` | General identity, anaphora and same-owner ambiguities still need review. |
| Multiple events | One bounded source-aware recovery call includes partially represented compound sentences. `test_ollama_notes.py` | Mocked model tests only; no guarantee every omission or negation is resolved. |
| Evaluation | Optional independent entity references, field coverage, literal provenance and recognized schema checks. `test_synthetic_evaluation.py` | Existing unannotated suites return unavailable values; no fresh model metrics or semantic adjudication. |
| Ask Verdict | Reviewed revisions, generic changes and audit retrieval, reason-not-inferred notice. `test_search.py` | Not a guaranteed previous-meeting diff or complete natural-language answer system. |
| Capture recovery | Journal extents and gaps shown during explicit interrupted-session recovery. `test_gateway.py` | Automatic authenticated reconnect/retransmission and real device/restart checks not implemented. |
| Speech-worker recovery | Runtime failure recorded; audio journal remains available. `test_gateway.py` | In-session supervised restart and replay not implemented; stop and use existing recovery/refinement. |
| Speaker labels | Same-channel conservative overlap transfer or no promotion when ambiguous. `test_speaker_diarization.py`, `test_processing.py` | Timestamp alignment is not identity verification; real two-person accuracy untested. |
| Jira/Azure | No outbound implementation. | Optional integrations not implemented. |

Automated validation: 175 Python and 17 JavaScript passed; production build and `scripts/acceptance.ps1` passed; 40 existing FastAPI deprecation warnings. Retained-response replay completed with semantic adjudication still required (`passed: false`). **Real browser verified:** only the prior landing and API-unavailable overview screenshots documented above; no new flows verified. **Fresh inference verified:** none in this continuation. **Blocked/deferred:** hardware admission and real-device acceptance were not attempted. **Not implemented:** authenticated automatic reconnect, in-session worker restart/replay and optional integrations.

On a suitable destination machine, follow the migration and launch commands in the preceding section. With real consenting audio and the existing admission checks intact, test microphone and tab capture, disconnect/refresh recovery, failure during recognition, timing-based label transfer, and the independent two-person diarization commands in `DIARIZATION.md`. Run the independently annotated evaluation suite only when admitted, stop on denial, and obtain human semantic adjudication. Verify restricted sharing, offline operation, browser keyboard controls and actual latency separately; automated tests do not establish these outcomes.
# Attended companion release checkpoint — 2026-12-04

| Area | Evidence and status | Remaining acceptance or limitation |
|---|---|---|
| Attended participation | IMPLEMENTED; automated provider validation and operator-confirmed admission/notice checks. | Real provider admission and tab audio need device testing. No autonomous provider bot or roster verification. |
| Restricted companion and private Q&A | IMPLEMENTED; isolated invitation, access-control, cross-participant/cross-meeting, expiry/revocation, host heartbeat, meeting-stop and snapshot tests. New-invitation session replacement has a Node regression test. | REAL BROWSER VERIFIED only with synthetic fixtures in headless Edge; LAN and separate devices need testing. Local admin can access stored questions. HTTP does not encrypt transport. |
| Catch-up and evidence | IMPLEMENTED; finalized eligible excerpts, timestamps, scope and journal coverage; fixture-backed multi-participant tests. | Assistant entry time is not external join time. Extractive excerpts are not semantic verification or reviewed records. |
| Recording and processing | Existing recording, fallback, recovery, refinement and review remain covered by automated regression tests. | Real device capture, interruptions, finalization and model admission need testing. Automatic audio reconnect and live worker restart are unavailable. |
| Model-assisted live Q&A | NOT IMPLEMENTED. | Extractive fallback is used; safe concurrent Qwen admission during recording has not been established. No fresh inference in this checkpoint. |
| Operational records and historical retrieval | Existing evidence, reconciliation, reviewed records and historical retrieval remain covered by automated tests. | Human semantic review remains necessary; retained-response replay is not a new model benchmark. |
| Network and sharing | Restricted companion and read-only snapshot services bind localhost by default and require explicit private IPv4 LAN selection. | Cross-device connectivity, HTTPS configuration and snapshot LAN acceptance are unverified. LAN HTTP exposes content on the network. |
| Privacy | Private evaluation files remain locally ignored; tracked working-tree deletions and history status documented in REPOSITORY_PRIVACY.md. | History/remote privacy and third-party copies are not remediated or independently verified. |

Final automated acceptance: **198 Python and 18 JavaScript passing**, production build passing (53 modules; existing asset URL warning), and `scripts/acceptance.ps1` passed without `-RunInference`. Strict `bench/replay_semantic_response.py` exited successfully but reports `passed: false` because human semantic adjudication is required. Headless fixture screenshots are `companion-fixture-browser.png` and `companion-fixture-mobile.png`; no real-device or fresh-inference verification is claimed. See `DEMO_RUNBOOK.md` for exact startup commands, network conditions, invitation flow, synthetic rehearsal and fallbacks.

# Phase 2 integration checkpoint — 2026-12-04

| Priority | Area | Status and remaining limitation |
|---|---|---|
| P0 | Capture, attended participation and restricted companion | Existing functionality and isolated authorization tests pass. Genuine external admission, audio capture, stop/recovery and cross-device LAN behavior remain unverified; provider joining is manual. |
| P0 | Live Q&A and catch-up | Extractive, scoped, timestamped sources; cross-channel chronological ordering regression added. Live model answering is unavailable; transcript coverage can be incomplete. |
| P0 | Review, ledger, audit and snapshot | A synthetic fixture-backed test covers three participants, private isolation, stop, manual event review, deadline correction, audit, approved summary, snapshot and revocation. This is not an ASR or inference test. |
| P1 | Historical retrieval | Subject-specific results now filter closed records from current queries and label completed records. General semantic matching and automatic previous-meeting comparison remain limited. |
| P1 | Responsiveness and limits | Companion database endpoints run in the thread pool; quota checks precede retrieval and are rechecked on write. Runtime contention and real-device latency have not been measured. |
| P1 | Speakers, recovery and telemetry | Existing immutable revisions and conservative speaker transfer, guarded fallback and supervised recovery remain. Genuine diarization, authenticated live resume, worker replay and question timing telemetry are not implemented or not verified as applicable. |
| P2 | Provider SDKs, voice, Jira/Azure | Not implemented; no fake adapters or outbound integration added. |

`scripts/check.ps1`: 201 Python and 18 JavaScript passed. Production build: passed, 53 modules, with the existing participant-image URL warning. The strict retained-response replay executed successfully but its semantic `passed` field remains false pending human review; no fresh accuracy measurement was made. The acceptance script passed the regression and build without real inference. Prior headless Edge companion screenshots use synthetic fixtures; no new real browser or real-device acceptance is claimed. See `DEMO_RUNBOOK.md` for exact service commands and rehearsal instructions and `DIARIZATION.md` for the later consenting two-speaker evaluation. LAN HTTP is unencrypted, and the host administrator can inspect local data.

# Release gate — 2026-12-04

| Area | Actual result | Remaining gate |
|---|---|---|
| Admin, companion and snapshots | Their actual PowerShell scripts started on localhost. Admin `/` and companion health returned HTTP 200; an invalid snapshot link returned 404. The admin check used an isolated temporary data directory. | LAN, TLS, port-conflict and missing-dependency scenarios were not exercised as real deployments. |
| Capture and recovery | Frame acknowledgement, worker failure and guarded fallback are covered by automated tests. A new synthetic legacy database migration test reopened the database twice and preserved journal bytes. | Real microphone, tab, combined capture, disconnect and actual model admission remain untested. |
| Participant security and memory | Isolated companion, gateway and integrated-review tests passed for invitation lifecycle, scope, cross-participant and cross-meeting isolation, heartbeat, stop, private history, evidence and snapshot exclusion. | No independent penetration test or real two-device network test. LAN HTTP is unencrypted. |
| Intelligence and review | Isolated synthetic integration exercises manually supplied events, reviewed deadline correction, audit and revoked snapshot. Strict retained-response replay completed. | Replay reports `passed: false` pending human semantic adjudication; no fresh model accuracy result. |
| Browser and hardware | Earlier headless Edge fixture checks covered companion redemption, refresh, extractive answer and a 390px viewport; screenshots are retained. | No new browser flow was verified in this gate. Genuine provider admission, cross-device access, inference, diarization and offline operation remain untested. |

`scripts/check.ps1` and `scripts/acceptance.ps1` passed **202 Python and 18 JavaScript tests**; targeted companion/gateway/integration tests passed **46 tests** and the additional migration test passed. The production build passed 53 modules with an existing participant-image URL resolution warning. The replay exited successfully but did not pass semantic adjudication. Acceptance did not run inference.

The prior recorded Whisper measurements were median decode 343 ms, P95 decode 609 ms, maximum decode 1953 ms and median RTF 0.05; these are decoder observations from the earlier run, not current, end-to-end or browser latency. No improved intelligence accuracy or real two-speaker accuracy is claimed. Use the model-comparison commands and diarization instructions above only when admitted. Exact launch and fallback steps are in [DEMO_RUNBOOK.md](DEMO_RUNBOOK.md).

Private transcript-derived fixtures remain in earlier Git history and as pending tracked deletions; local copies are ignored. A filename scan found no tracked audio, databases, key files or model binaries, but is not a complete secret or historical scan. The local Edge inspection profile is ignored. Review history and any remote copies before distribution; no commit, push or history rewrite was performed.


## Cloud transcription acceptance status

Nova-3 streaming and opt-in prerecorded revision creation are implemented with mocked tests; actual provider connectivity, real audio accuracy, speaker labels, billing and multi-device use are unverified. Explicit consent is required for live and historical uploads. The local journal remains authoritative. Live Q&A remains extractive. No automatic cloud retries or batch retranscription are performed.
