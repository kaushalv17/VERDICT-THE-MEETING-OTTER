# Implementation and acceptance map



All entries are pending; original P0–P10 are mapped to the overriding G gates. Do not mark a gate complete without its tests.



| Gate / work | Acceptance evidence required |

|---|---|

| G0 / P0: hardware, persistent rules, PRD, architecture, protocol, threats, doctor, dependencies and requirements map | reproducible hardware report, runnable doctor and check script, recorded VERIFY results |

| G1 / P1–P2: benchmark one compatible small ASR; mic AudioWorklet, secure WebSocket, durable spool, partial/final UI, persisted audio and transcript | real 1x replay, measured lag and memory; real microphone test; final ACK and durability tests |

| G2 / P3–P4: tab and combined capture, common sample clock, diarization, correction and playback | Chrome/Edge track and timing tests; real two-person clip and speaker accuracy; correction persists |

| G3 / P5–P7: real local LLM, summary and actions, read-only published notes, export | constrained JSON and held-out quality; snapshot authorization, expiry/revocation, XSS, offline export; original brief checklist |

| G4 / P5–P6: evidence engine, ledger, commitment lifecycle, closure audit, revisions and review | exact quote/offset tests, invalidation, negation and conditional tests; Friday→Monday, reassignment and scoped decision history; audio seek |

| G5 / P8–P9: supervised recovery, reconnect, durable queues, security, real metrics, polished studio and demo | crash/spool hash and sequence tests, origin/host/token checks, offline guard, actual benchmarks and manual demo |

| G6 / P10: cross-meeting FTS, decision memory, highlights, optional graph/vector, refine, languages, integrations and redaction | current/history scope and abstention tests, real sources, explicit integration consent; optional work only after priority gates |



VERIFY plan: browser audio clocks, sharing tracks, preprocessing and fake-media flags (1–4) in G1–G2; sherpa model/wheels and fallback compatibility, CPU/CUDA, SAPI, Python wheels and licenses (5–7, 9, 13–15) at first use in G1–G2; Ollama options (8) in G3; export bundling/ffmpeg (10) in G3; optional tunnel/API details (11–12) only if authorized and needed. If a candidate fails, record the failure and try the smaller specified fallback; do not assume an available model or fabricate a benchmark.



Additional acceptance: durable ACK only after documented sync; separate preserved audio from transcript coverage; no identity inferred from name mentions; unknown speakers allowed; redaction, consent and no transcript in logs; share snapshots restrict transcript/audio separately; semantic validity is separately reviewed; every UI action is functional. Real-persona interview, real clips and real browser permissions require human participation. Targets and measurements must remain distinct.





Checkpoint 2026-12-01: standalone CPU ASR and user-executed GPU Qwen inference are verified in the result files. Integrated replay is still blocked by memory admission, and browser capture remains unverified. Preliminary transcript-to-notes processing now persists citation-validated, unreviewed candidates from finished-coverage sessions; its real schema-constrained model call, durable recovery, summary and sharing remain unverified or absent. See PROGRESS.md for exact evidence and next steps.


## Transcription quality checkpoint (2026-12-01)

- [x] Inspect PCM encoding, frame continuity and playback reconstruction for three stored sessions; limitations recorded in PROGRESS.
- [x] Add local-only post-stop Whisper provider and serial CPU refinement/notes path, with provisional memory guard and retry.
- [x] Preserve immutable transcript versions, select a version, correct text/speaker and invalidate old notes.
- [x] Poll notes/refinement jobs and mark interrupted work retryable.
- [x] Add a human-reference WER/CER and lexical term scorer.
- [ ] Obtain and hash the first official Small model; verify license and real CPU inference.
- [ ] Manually label actual meeting speech; evaluate identical audio and measure resource peaks/latencies and real integration stability.
- [ ] Verify CUDA/cuDNN through actual compatible inference; compare other candidates sequentially only as justified.
- [ ] Verify browser changes, independently compare input preprocessing, log ASR frame delivery, implement precise alignment and supervised recovery.
- [ ] Complete glossary/hotwords, diarization, React frontend, evidence review, ledger, audit, sharing, search/memory, Lab, and all remaining gate acceptance tests.

# CUDA refinement update (2026-12-01)



The post-stop refinement subprocess defaults to CUDA INT8_FLOAT16, English, beam size 3 and local-only model access. Startup and the subprocess resolve `runtime/cuda12` relative to the project, prepend it to their process PATH, and the worker validates and registers the DLL directory before importing Faster-Whisper, retaining the returned handle. CPU INT8 requires explicitly setting `VERDICT_WHISPER_DEVICE=cpu` before startup. GPU startup requires provisional 1024 MiB RAM plus 512 MiB OS reserve, corresponding commit headroom, and 2048 MiB free VRAM measured by `nvidia-smi`; CPU uses 1800 MiB plus reserve. These are admission estimates, not measured peaks; failure to measure resources denies inference. Values can be overridden through the documented environment variables in the source but should not be lowered without measurements.



The subprocess is awaited before notes extraction, and killed and waited on on timeout or task cancellation. A failed refinement now stops the automatic notes chain; saved audio and the selected transcript survive. The existing manual notes button still permits explicitly requesting notes from an eligible selected version. Tests use mocked workers and do not prove GPU release, actual GPU inference, cancellation recovery, or browser behavior. A server crash can still orphan a subprocess; job-object supervision remains outstanding.




## Extraction checkpoint (2026-12-01)

- [x] Locate the saved meeting by transcript content and inspect its stored notes and audio-frame count.
- [x] Preserve distinct actual-ASR and manually supplied intended-content fixtures.
- [x] Add bounded overlapping context windows, multi-span exact citations, sequential specialized passes and visible rejection diagnostics.
- [x] Fail and report repeated invalid or output-limited model responses; retain human review requirements.
- [ ] Run both fixtures against the real Qwen model and measure expected semantic recall and false positives.
- [ ] Implement conservative task and decision lifecycle reconciliation, closure audit and remaining milestones in the latest progress entry.



### Follow-up - explicit transfer and deadline links

Added `POST /api/sessions/{session_id}/events/{event_id}/link` and a review control allowing a person to choose the existing commitment, confirm identity, and record a reason. New owner/deadline text must appear in the cited quotation. The update, review action and entity revision are transactional; the revision retains the source event and its meeting/revision, and ownership changes reset personal acceptance to unknown. Stale event/entity and repeated submissions fail. If any linked source revision becomes stale, the entity is flagged stale and omitted from search. Share snapshots exclude entities containing revisions from a different meeting or transcript version so that a scoped link does not leak another meeting. Reopening a linked review is not implemented; a new corrective revision is required. The UI links to the originating meeting but does not yet open each revision source directly. No semantic identity is inferred from keywords.

Next: implement reviewed decision supersession and evidence navigation for each revision, and complete reliable extraction, processing recovery, device acceptance, diarization and remaining milestones listed above.


## 2026-12-03 - lifecycle, summaries, sharing and diarization continuation

Implemented explicitly reviewed decision supersession between two current confirmed decisions, preserving predecessor/successor and linking the revision to valid successor transcript citations; no keyword-based relationship is created. Added an auditable manual commitment correction to restore a historical state, transaction guards for review and lifecycle writes, and reset participant acceptance to unknown whenever owner changes. A linked review still cannot itself be reopened; a corrective commitment revision is available. Supersession relationship reversal is not yet implemented. Added immutable event evidence and transcript-revision APIs; the revision drawer displays validated quotations, neighboring lines, source timestamps, anonymous/uncertain speaker labels, audio playback and read-only transcript navigation without changing the selected transcript. Manual revisions are labelled as manual rather than claiming their linked original quotation proves the correction.

Added additive schema: `decision_relationships`, `summary_revisions`, `diarization_jobs`, `processing_attempts`, processing-state triggers and `domain_revisions.source_kind`; existing recordings and revisions are preserved. Existing job tables remain the orchestrator. New durable attempt records track actual queued/processing/ready/failed/unavailable state and input/output revisions where known, and startup marks interrupted active work failed/unavailable. They are not a complete durable queue with automatic replay, measured timing or a guarantee of duplicate prevention across multiple server processes. Existing single-process scheduling and resource admission remain in place.

Added revision-scoped draft summaries generated deterministically from citation-bearing canonical candidates following notes extraction, explicitly marked unreviewed. A user can edit and approve a summary with an expected-revision guard; only the latest non-stale approved summary is included in share/export. This is not model-synthesized narrative, and no semantic accuracy claim is made. Focused empty-response retry now includes adjacent conversational context; no model was run and the earlier extraction benchmark failures remain unresolved. `VERDICT_NOTES_MODEL` remains unchanged.

Sharing remains a separate read-only service. `scripts/share.ps1 -LanAddress <private IPv4>` explicitly binds only that service to a selected assigned RFC1918 interface, with access logging disabled; the admin service remains loopback. A share UI can form a link using the configured address and can explicitly opt in to valid source quotations. Snapshots are immutable and revision-scoped; records with cross-meeting revision sources are excluded. Local-network HTTP is unencrypted. No firewall or tunnel is configured. LAN reachability and firewall behavior have not been tested from a second device. Same-device mode remains the default. See `docs/FINAL_ACCEPTANCE.md` for launch, narrowly scoped optional private-network firewall instructions, export and end-to-end checks.

Implemented an opt-in, process-isolated offline Sherpa-ONNX diarization provider over acknowledged PCM. It clusters each channel independently, leaves ambiguous overlaps unassigned, preserves manual speaker labels and creates an immutable transcript revision only when at least one assignment changes. Admission checks and existing single-process inference scheduling apply; input is limited to ten minutes per channel. `models/speaker-diarization/model.int8.onnx` and `models/speaker-diarization/3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx` are absent. Exact optional install commands, sources, sizes, terms and qualifications are in `docs/DIARIZATION.md`. No models were downloaded, and the provider and diarization thresholds have not been validated with actual models or two speakers. The controlled unit test uses a mocked Sherpa engine; live labels remain channels, not speakers. Cluster-wide naming and persistence of identity mappings across future refinement remain open.

Added an Engineering Lab with actual configured model, active speech worker, stored PCM frame counts and persisted processing-attempt records; unavailable metrics are labelled unavailable. Dashboard uses current reviewed-entity and issue counts. Historical sources accepts questions and returns extractive FTS matches and reviewed records with revision evidence; it does not synthesize an answer. Transcript search results can navigate to the matching selected-revision line. FTS is still rebuilt on each search and is not an incremental index.

New APIs: `GET /api/events/{id}/evidence`, `GET /api/sessions/{id}/transcripts/{version}`, `POST /api/entities/{id}/supersede`, `POST /api/entities/{id}/corrections`, `POST /api/sessions/{id}/summary`, `POST /api/sessions/{id}/diarize`, `GET /api/lab`, `GET /api/dashboard`, and `GET /api/history`; session detail includes summary, speaker job and processing attempts. Share creation accepts explicit `include_evidence`. New files include `server/receipts/summaries.py`, `jobs.py`, `history.py`, `speaker_diarization.py`, `apps/frontend/src/RevisionEvidence.tsx`, `MeetingSummary.tsx`, `Lab.tsx`, `History.tsx`, tests for those features, `docs/DIARIZATION.md`, and `docs/FINAL_ACCEPTANCE.md`. Other modified files include `domain.py`, `store.py`, `app.py`, `search.py`, `sharing.py`, `ollama_notes.py`, `main.tsx`, `Sharing.tsx`, `scripts/share.ps1`, and existing domain/search tests.

Validation: `scripts/check.ps1` passed 49 Python and 9 JavaScript tests (18 existing FastAPI lifecycle deprecation warnings). `npm run build --prefix apps/frontend -- --configLoader runner` passed TypeScript and Vite (40 modules, JS 284.48 kB and 86.00 kB gzip). Tests use isolated databases and mocked/in-process providers, not real model inference or browser capture. There was no real microphone, shared-tab, Chrome/Edge, two-speaker, cross-device LAN, offline end-to-end, model-accuracy or latency test. The under-two-second target is unmeasured. No recordings were deleted, no model weights downloaded, no firewall changed and no push performed. The working tree remains untracked as before.

Remaining: improve and genuinely evaluate extraction and summary quality; measured capture-to-browser partial and stabilization latency; stable rolling speech and boundary handling; complete durable job scheduling and supervised worker replay; model-grounded, evidence-cited historical answers and incremental indexing; LAN and real-device acceptance; automatic diarization validation and manual speaker mappings; direct navigation for all meeting-level entities; decision relationship reversal; complete audit, privacy review and polished meeting workspace. Next concrete step: instrument capture/server/decode/browser timestamps without mixing clocks, validate on identical saved audio, and expand real-model fixture evaluation while retaining the admission guards; then complete durable job recovery and evidence-backed semantic synthesis. See `docs/FINAL_ACCEPTANCE.md` for the consolidated manual workflow and demonstration limitations.


## 2026-12-03 - orchestration, bounded intelligence and timing continuation

Implemented a persistent post-stop pipeline with `processing_pipelines` and `processing_pipeline_steps`, a single-active-pipeline index, stable IDs, input/output revision references, timestamps, stage outcomes and explicit retry. Stop commits recording state, coverage, refinement queue and pipeline together. The pipeline records audio availability and live coverage, refines, optionally runs post-recording diarization, generates intelligence/summary, and marks review required. Missing/failed optional speaker analysis is explicitly skipped and does not prevent notes. Restart marks abandoned runs failed with explicit retry rather than silently resuming. `POST /api/sessions/{id}/pipeline/retry` retries the chain from saved audio; manual controls remain. The existing single local server scheduling and resource checks remain. This is not automatic crash replay or an independently supervised persistent multi-process queue. Processing attempts and pipeline stages do not yet capture every requested per-job start/end/error classification field.

Refinement and speaker output use a transactional selected-revision guard; intelligence checks the selected revision in the same write transaction before saving candidates and summary. Added `transcript_lineage` to preserve revision ancestry, including manual speaker renames, and recognize a speaker-labelled revision descended from Whisper refinement. Existing historical transcript versions without a lineage row are preserved; old diarization-job metadata is used as a fallback. `speaker_label_mappings` records user renames across a selected transcript revision; the new transcript preserves old evidence, but identity is not automatically projected onto later independent clustering/refinement runs. Recording setup offers explicit optional automatic offline speaker analysis and reports file availability. Missing weights remain `models/speaker-diarization/model.int8.onnx` and `models/speaker-diarization/3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx`; commands and terms in `docs/DIARIZATION.md`. Live labels remain audio channels, not speakers. No model or two-person diarization run was performed.

Whisper rolling finalization now requires word-prefix agreement across consecutive hypotheses with a provisional 600 ms timestamp tolerance before finalizing a rollover. Context is retained up to 12 seconds; if no agreement can be established within the bound, coverage is marked degraded and acknowledged audio remains in the journal. A no-speech result explicitly reported by the installed Faster-Whisper VAD rolls silence without marking a gap. This is a new unmeasured heuristic; word accuracy, overlap, silence behavior and real-time performance require genuine saved-audio/model evaluation. Final flush remains a final hypothesis, not proof of stability. CPU Zipformer remains unchanged.

Added bounded `telemetry_samples` (most recent 5000 values) and Engineering Lab aggregates with count, median, maximum and P95 only for at least 20 samples. Measured categories are sampled browser send-to-durable-ack round trip, server journal duration, Whisper queue and decode duration/RTF, and an audio-context sample-position-to-next-paint-opportunity estimate. The latter uses one browser audio clock, not unrelated server/browser clock subtraction; it excludes microphone hardware delay and depends on ASR end timestamps and browser scheduling. It is not a verified display or word-stabilization latency. Decode/queue samples occur only when events are emitted. No real latency sample was gathered in this session and the sub-two-second target remains unverified.

Added one bounded schema-constrained field repair call when a routed assignment omits an owner or deadline and the source contains a supporting signal. It cannot create new events; owner/deadline text must occur in the cited source, and participant acceptance remains unknown. Tests use mocked responses. Real Qwen fixture results remain at the earlier failed baseline and no accuracy claim is made. `bench/semantic_acceptance.py` now respects `VERDICT_NOTES_MODEL` for reporting and unloading. The admission threshold may be increased through `VERDICT_NOTES_MIN_FREE_MIB` but cannot fall below the existing 1200 MiB safeguard. `docs/MODEL_COMPARISON.md` documents optional `qwen3:4b-q4_K_M` comparison, exact command and limitations; no model was downloaded and no inference was run. Ollama did not respond to the local readiness check during this session.

Historical question answering optionally uses the configured local model only to select verbatim excerpts from bounded retrieved sources; IDs and exact quotations are validated and a failed/unavailable model falls back to extractive search. Sources, human-edited records and uncertainty remain visible. This is constrained extractive selection, not validated abstractive synthesis or proof of entailment. Added append-only decision supersession reversal with a reopened state, relation audit events, expected-revision conflict handling and no deletion of prior evidence. The dashboard shows real attention counts. The acceptance runner `scripts/acceptance.ps1` checks installed files, local Ollama availability, tests and build; genuine inference runs only with `-RunInference`. `docs/DEMONSTRATION.md` contains a genuine two-person script and `docs/FINAL_ACCEPTANCE.md` gives the consolidated real-device checklist. `bench/score_meetings.py` now reports one optimal word-edit breakdown and adjacent repeats, with boundary errors and silence hallucinations explicitly unavailable absent temporal ground truth.

New files: `server/receipts/answering.py`, `telemetry.py`, `apps/frontend/src/features/recording/timing.ts`, `scripts/acceptance.ps1`, `docs/MODEL_COMPARISON.md`, `docs/DEMONSTRATION.md`, and tests `test_answering.py`, `test_telemetry.py`, `test_speech_score.py`. Modified `app.py`, `store.py`, `jobs.py`, `domain.py`, `ollama_notes.py`, `live_whisper.py`, `bench/semantic_acceptance.py`, `bench/score_meetings.py`, frontend recording, history, lab and meeting views, and related tests/docs. Additive migrations include pipelines/steps, telemetry samples, transcript lineage, speaker label mappings, decision relationship status/reversal time and relationship audit events; the successor uniqueness index is replaced with an active-only unique index, preserving rows. New admin APIs: pipeline retry, meeting-scoped speaker rename, supersession reversal, and local historical answer selection. Existing recording and sharing interfaces are preserved.

Validation: `.\scripts\check.ps1` passed 65 Python and 10 JavaScript tests; 20 existing FastAPI lifecycle deprecation warnings. `npm run build --prefix apps/frontend -- --configLoader runner` passed TypeScript/Vite (41 modules, JS 289.95 kB, gzip 87.46 kB). `scripts/acceptance.ps1` reported PASS for core Python packages, npm, ASR files, tests and build; BLOCKED for missing optional speaker weights and unavailable local Ollama; real inference, Chrome/Edge capture, two-speaker accuracy, cross-device LAN, latency and offline end-to-end were UNTESTED. No production recordings were deleted, no model downloaded, no firewall changed and no external push performed. The working tree remains untracked.

Remaining: genuine model/real-device quality evaluation and sub-two-second measurement; full semantic event coverage and calibrated summaries; cross-revision speaker identity consistency; persisted worker supervision and journal replay; stronger stabilization/word alignment and clock uncertainty measurement; complete evidence-backed synthesis and incremental search; browser/device/LAN acceptance; final UX and security review. Next exact step: run the existing benchmark independently once the configured local model is available, inspect retained diagnostics, then address measured extraction failures and use real saved audio to validate the new stable-prefix and telemetry behavior. Continue implementation of supervised replay and explicit audio gap accounting without weakening resource guards. Do not treat fixture tests or model-selection labels as proof of semantic correctness.


## 2026-12-03: product shell and lifecycle continuation

The React frontend includes a compact expandable navigation rail, an Overview built from real API metrics, a filterable meeting library, a structured generated-summary view, contextual evidence, review details and shared-note styling. The library endpoint returns captured channel IDs and a conservative review state in addition to existing fields. The application remains local and uses existing endpoints and reviewed-data protections; no migration is introduced. The existing five meeting tabs and native recording workspace remain.

The temporal reducer retains conflicting ownership and deadline proposals and refuses to promote a conflicting accepted deadline. A single anaphoric acceptance can be suggested only for one matching pending deadline on the most recent anchored task; the relationship still requires review. If post-stop refinement fails but the live transcript has finished coverage and a selected revision with lines, the pipeline records a skipped refinement and proceeds using that transcript. It blocks when coverage is incomplete. This is not supervised worker replay.

Reference images were inspected; browser visual verification remains outstanding because the isolated headless browser could not start its GPU process. Captured data, earlier source revisions, model files and security boundaries remain unchanged.
