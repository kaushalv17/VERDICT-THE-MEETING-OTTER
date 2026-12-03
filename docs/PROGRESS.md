# Progress





## 2026-11-30 — G0 in progress





The complete source specification was read in sections; Downloads and workspace copies have SHA-256 `85e13b78d505bac76c4f334434bf41c145dd5cf894c95817530518CC6890260F`. Workspace initially contained only that file and was not a Git repository. Project isolated in `verdict/`.





Observed Windows 11 Home Single Language, build 26300, i5-12500H, 16 logical CPUs, 8,259,358,720 bytes usable RAM and 912,490,496 bytes free at snapshot; RTX 3050 laptop GPU 4096 MiB total / 3831 MiB free, driver 581.95. Disk snapshot: 33,700,802 free blocks of 4096 bytes. Node v26.13.0, npm 11.12.1, Git 2.49.0.windows.1, Chrome 158.0.8127.37, Edge 158.0.4370.45. `Get-CimInstance` was denied. Python command is an inaccessible Windows app alias; `py`, ffmpeg, Ollama and uv were not found on PATH. Hardware readings are snapshots, not benchmarks.





No inference or model downloads performed. RAM is near the specified 800 MB pause threshold and fluctuates; recheck before attempting inference. Ask the user to close unneeded applications if free RAM remains low; never terminate unrelated processes. Python 3.11/3.12 availability must be checked beyond PATH; user authorization is required for a system-wide install. A project-local runtime may be acquired only from a verified source if network permissions allow.





Completed: initial read-only Node doctor, PRD, persistent rules, preliminary ADRs and gate mapping. No product gate has passed. No model, speech, latency, quality, offline or browser test has been run. **No real-speech results yet.** TODO(HUMAN): interview and select actual persona.





Verification: `cd verdict; node tools/doctor.cjs` exited 0 on 2026-11-30 at 14:08:38 UTC. It reported 801,017,856 bytes free RAM, 137,620,205,568 bytes free disk and 3840 MiB free VRAM at that later instant. This checks only the initial doctor, not application functionality. The doctor does not yet implement all specified G0 checks.





Resume: run `cd verdict; node tools/doctor.cjs`; check free RAM, inspect Python/runtime availability, complete G0 documents and requirement-level acceptance matrix, lock minimum dependencies, implement and test the first real G1 replay and capture path. Record exact commands and results. G0 still needs complete doctor checks, protocol, architecture, threat model, quality checks and reproducible setup. Do not assert the app exists.





## 2026-11-30 — G0 and G1 still incomplete





Initialized Git and added `.gitignore`. Discovered pgAdmin's embedded Python 3.13.6 at `C:\Program Files\PostgreSQL\17\pgAdmin 4\python\python.exe`; its standard `venv` module is absent. Its bundled `virtualenv` created a local `.venv` using `python.exe -m virtualenv --no-download .venv`. This is a temporary test runtime, not the requested 3.11/3.12 compatibility decision; it depends on the pgAdmin installation. No FastAPI, uvicorn or sherpa-onnx was found there. Direct `Invoke-WebRequest` for the official Python 3.12.10 Windows installer failed with `Unable to connect to the remote server`; npm `--offline` for ws 8.20.0 also failed with `ENOTCACHED`. No dependencies or models were downloaded. Ollama and FFmpeg remain unavailable. No system-wide changes attempted.





Added protocol frame parsing, a SQLite frame journal with FULL synchronous commits, consent, per-channel contiguous sequence checks and idempotent replay checks. Added an AudioWorklet sample collector and PCM framing utility; these are not connected to a browser page or WebSocket server. The journal stores PCM in SQLite as an interim atomic recovery source; required filesystem spooling, ACK protocol, crash tests and WAV finalization remain unimplemented. The AudioWorklet needs capture setup and a real 16 kHz sample-rate/resampling solution. No transcription exists. Do not describe this as a working application or as G1 complete.





Tests: `.\.venv\Scripts\python.exe -m unittest discover -s server\tests -v` passed 2 tests; `node --test apps/web/framing.test.mjs` passed 2 tests. An earlier Python test run failed because the embedded Python ignored `PYTHONPATH`; test discovery was corrected and rerun successfully. No real browser, microphone, model, replay, latency, offline or crash test was performed. RAM before work was 732,528,640 bytes free and VRAM 3762 MiB free; no inference was run.





Next: obtain verified project-local Python 3.12 and required packages once restricted network permits, pin dependencies and obtain a verified small ASR model; implement same-origin authenticated WebSocket gateway and connect browser capture to it with durable ACK and bounded stop, audio export and real ASR worker. Finish G0 doctor/protocol/threat docs and full acceptance mapping. Do not replace missing ASR with fabricated text. Close unnecessary applications and recheck RAM before inference.





## 2026-11-30 — user-provided Python 3.11 environment; initial recording service





Rechecked `.venv311`: Python 3.11.9, pip 26.3; FastAPI, Uvicorn, sherpa-onnx, NumPy and psutil import successfully. `requirements-bootstrap.txt` records installed versions, but is not a hash-locked clean-install test. Both `.venv` and `.venv311` are Git-ignored. Ollama 0.40.19 and qwen3:1.7b ID 8f68893c685c were verified using `C:\Users\DELL\AppData\Local\Programs\Ollama\ollama.exe`; process PATH does not include it. FFmpeg 9.1 is user-reported, not independently executable here. Most recent doctor snapshot: 748,564,480 bytes free RAM, 3796 MiB free VRAM, 128,616,681,472 bytes free disk. No model inference attempted.





Implemented FastAPI loopback gateway, per-launch WebSocket subprotocol token and Host/Origin checks, consent and protocol checks, audio frame validation and durable SQLite frame ACK, explicit stop, and a preliminary browser recording interface with real level calculation, mic/tab track acquisition and final-ACK wait. Transcription is explicitly unavailable. No reconnect, worker, ASR, transcript persistence, WAV export/playback, durable browser outbox, full resource scheduler, or session recovery yet. Disconnected recordings remain in `recording` state; no recovery UI exists. The preliminary frontend is vanilla JavaScript, not the required Vite/React/TypeScript production frontend. Browser permissions, microphone, tab capture, sample-rate behavior and UI have not been manually tested. No offline proof or performance measurement. SQLite FULL synchronous ACK is tested for visibility after commit, not power-loss/crash durability. Do not claim G0 or G1 complete.





Verification: `.\scripts\check.ps1` passed 4 Python tests (including authenticated in-process WebSocket and committed frame check) and 2 Node framing tests. One initial WebSocket test failed because Starlette's test client defaulted to `testserver`; using the actual allowed localhost URL fixed it. `.\scripts\run.ps1` launched Uvicorn on 127.0.0.1:8000 and an HTTP request to `/` returned 200 with the studio page; the server was stopped after the smoke test. This is not a microphone or browser test.





Network blocker: PowerShell `Invoke-WebRequest -Uri 'https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-streaming-zipformer-en-2023-06-26.tar.bz2' -OutFile 'models\sherpa-onnx-streaming-zipformer-en-2023-06-26.tar.bz2' -TimeoutSec 20` failed `Unable to connect to the remote server`. This sandbox does not offer network escalation. Obtain the candidate archive externally only from its official source; verify license, published checksum if any, computed SHA-256 and extracted filenames before use. Do not treat the installed sherpa import or Ollama tag as successful inference.





Next: inspect model archive and license, build a bounded supervised CPU streaming worker and 1x replay; recheck memory before inference; connect partial/final events and persist line revisions. Finish sequence-to-audio export, reconnect and crash recovery, React/TypeScript frontend, security tests, dependency lock and remaining G0 deliverables. G2–G6, including diarization, evidence, decision/action ledgers, closure audit, share, memory and LLM, remain unimplemented. No real-speech benchmark or human testing exists. TODO(HUMAN): replace the placeholder persona.





Additional checkpoint: added a CPU sherpa streaming adapter with explicit model-file checks and a conservative 1200 MiB available-RAM startup guard. Its API is based on the installed package signature but it has not loaded a model, been benchmarked, or been connected to the gateway; its output lacks the required session timestamps and durable transcript handling. The guard is a provisional operational limit, not a measured inference requirement. `.\scripts\check.ps1` now passes 5 Python tests and 2 Node tests, including the missing-model guard; no real inference was tested.





## 2026-11-30 — ASR gateway connection; real inference deferred





The manually downloaded sherpa archive and extracted model are present; `models/MODELS.md` now records local hashes, file sizes and the Apache-2.0 declaration in the model README. We selected the upstream example's INT8 encoder/joiner and float decoder as an initial, unverified configuration. INT8 decoder is also present; no inference comparison exists. Archive computed hash is not independent authenticity verification. Bundled `test_wavs/0.wav` is real 16 kHz mono sample speech with a supplied reference; it is not a team recording.





Gateway now feeds a bounded ASR background **thread** after durable audio ACKs. One engine may load at a time; mic and tab have separate streams sharing its model. Worker emits partial/final events, uses channel/sample-derived approximate utterance spans, persists final `lines`, and flushes at stop; UI replaces partials and renders final text as plain text. On queue overflow or model startup failure it reports incomplete coverage while retaining journaled audio. This is preliminary: the spec requires a supervised **process**, crash recovery, robust discontinuity and replay handling, immutable line revisions, timed word hypotheses, true lag measurement and further correctness checks. The thread is not crash-isolated; its output/event queue is not durable, and stop timeout does not prove all work completed. No multi-person diarization. Timestamp accuracy across discontinuities and actual input/browser behavior are unverified. `bench/replay.py` is a 1x real-WebSocket replay harness, but does not yet compute WER or latency and has not run to completion.





`.\scripts\check.ps1` passed 6 Python and 2 JS tests. Gateway integration uses a test-only scripted engine to check partial event, final persistence and ACK; it is not a model inference or transcript quality test. `py_compile` passed for the worker, adapter, app and replay. `node --check apps/web/studio.js` passed. A real replay attempt `\.venv311\Scripts\python.exe bench\replay.py models\sherpa-onnx-streaming-zipformer-en-2023-06-26\test_wavs\0.wav` exited before inference: 1,052,921,856 bytes free versus the provisional 1,258,291,200-byte guard. No model was loaded and no real transcript, WER, latency or memory peak was produced. Browser manual checklist is in `docs/MANUAL_TESTS.md`; Chrome and Edge tests remain unperformed.





Ollama full-path version is 0.40.19. FFmpeg WinGet link points to `C:\Users\DELL\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.1-full_build\bin\ffmpeg.exe`, but executing the link was denied by this sandbox. Startup script now adds Ollama and WinGet Links directories to its process PATH; no system PATH or installation was changed. No LLM was loaded.





Next: increase free RAM and rerun the replay while recording resource measurements; debug actual sherpa behavior and compare reference honestly. Promote worker to supervised process, persist sample alignment and revisions, test crashes/reconnects and drain, and manually verify browser capture. Build the required React/TS frontend and later evidence, state, diarization, sharing and memory gates. G0 and G1 remain incomplete; `requirements-bootstrap.txt` remains an unverified version snapshot, not a complete lockfile.





## 2026-12-01 — independent work under low memory





Added `bench/asr_standalone.py` and exact commands in `docs/ASR_BENCHMARK.md`. The standalone script uses the existing model and its standard 1,200 MiB free-RAM guard, plays a supplied WAV at 1x, samples process RSS and reports real decode RTF and optional normalized WER; word latency is explicitly not measured. Running `\.venv311\Scripts\python.exe bench\asr_standalone.py` exited at the guard with 1,019,256,832 bytes available; no inference and no result file. No performance numbers or real transcript were produced.





Added token-protected local session list/detail and WAV streaming endpoints, with range requests and explicit silence for journaled timestamp gaps. Added a preliminary meeting library and short-recording browser playback (16 MiB preview limit); its JS syntax was checked but browser interaction, actual capture and playback were not manually tested. The API tests use isolated synthetic PCM and check authentication, gap reconstruction and byte range results. The existing live studio remains vanilla JS, not the specified React/TypeScript frontend.





Added exact line-revision quote/offset validation as an isolated evidence primitive and a local Ollama structured extraction primitive with bounded input, no-thinking request, keep-alive zero and RAM guard. The latter is not exposed by the recording API or UI and has not run against Qwen; test-only HTTP fixtures verify request schema and exact citation filtering. Citation validity does not establish semantic support; candidates remain unreviewed. No real LLM output, summaries, decision ledger, commitment lifecycle, closure audit or sharing is implemented. No diarization, ASR process supervisor, crash recovery or resource scheduler is complete.





Verification: `.\scripts\check.ps1` passed 10 Python tests and 2 JS tests; `node --check apps/web/library.js` and `py_compile` for the benchmark and extraction primitive passed. The user-provided free-RAM estimate and recorded point-in-time readings fluctuate. G0–G6 remain incomplete. Next: run standalone benchmark outside the agent when free RAM permits; test browser and replay path; replace threaded ASR with supervised recovery; implement session transcript revisions, actual post-stop inference with scheduling, reviewable ledger and evidence, React frontend and scoped share snapshots. Do not expose the unreviewed extractor as completed notes.





Follow-up: the studio now clears previous visible transcript lines before a new recording and waits for stop confirmation before enabling another recording; an AudioWorklet flush timeout reports possible incomplete audio instead of hanging indefinitely. Syntax and test checks were rerun successfully. This does not constitute a real browser capture test. A later memory snapshot was 771,264,512 bytes free, below the inference guard.








## 2026-12-01 ? verified model selection and integration checkpoint





The user-supplied, real local results in `bench/results/asr_standalone_20261130T192702106047Z.json` and `bench/results/llm_qwen3_gpu_verified.json` establish standalone Zipformer CPU and Qwen3 1.7B Ollama inference respectively, not browser latency, meeting accuracy or JSON Schema compliance. Retain these models. The Qwen GPU allocation/utilization figures were user-reported from NVIDIA monitoring; the JSON result contains the API timing and response, not GPU telemetry.





ASR startup now checks configurable LOW_MEMORY budgets: `VERDICT_ASR_STARTUP_MIB` (default 320), `VERDICT_OS_RESERVE_MIB` (512), and `VERDICT_COMMIT_RESERVE_MIB` (512). It requires both available physical memory and Windows system commit headroom, and denies startup if measurement fails. The 320 MiB startup budget is a provisional engineering allowance above the sampled 175.27 MiB standalone process peak, not a measured integrated peak or a guarantee of safety. The gateway continues journaling audio when ASR is unavailable. This does not implement process isolation, runtime pressure supervision or recovery.





Added persisted notes jobs for stopped sessions with explicitly finished transcript coverage, bounded sequential transcript windows, the actual Pydantic JSON Schema, exact unique quote validation and separate unreviewed semantic/human status. Qwen remains loaded for the job with `keep_alive: 5m`, then an unload request is attempted in `finally`. Recording and notes are mutually excluded in this process; user can generate/retry in the meeting library. Older sessions have unknown coverage and are blocked until a recovery/coverage mechanism exists. Candidates are not reviewed facts or a finished decision ledger. There is no summary, share link, or real extraction schema test yet. The job is an in-process task, not a durable restartable queue; interrupted jobs may remain queued/processing.





Test: `./scripts/check.ps1` passed 12 Python and 2 JavaScript tests; notes tests use fixtures, not model inference. `node --check apps/web/library.js` passed. Real gateway replay `./.venv311/Scripts/python.exe bench/replay.py models/sherpa-onnx-streaming-zipformer-en-2023-06-26/test_wavs/0.wav` acknowledged all 67 frames and preserved the recording, but the engine was unavailable under the admission policy (client startup RAM 832,434,176 bytes); zero partials/finals, transcript incomplete. Results: `bench/results/gateway_replay_20261201_resource_denied.json`. Browser/mic capture and integrated latency were not tested. No GPU experiment or model installation was performed.





Resume: close unneeded applications without terminating unrelated processes; launch `./scripts/run.ps1`, then run the replay command above. Check status and final lines; manually run Chrome/Edge capture using `docs/MANUAL_TESTS.md`. A complete replay session can be opened in the library and submitted for notes once ASR releases memory; inspect the actual Qwen JSON Schema result and verify that unload succeeds. If admission fails, retain audio and record available RAM/commit; do not simply lower headroom. Implement a supervised worker and journal replay, durable job restart, immutable line revisions, isolated scoped share server, actual speaker diarization/correction, ledger/audit, search, React frontend and remaining acceptance tests. No G1?G6 gate has passed.




## 2026-12-01 — audio investigation and refinement checkpoint



The user reports successful browser capture, playback, save/reopen, and a real integrated gateway replay: 67/67 ACKs, 16 partials, one final, 6.625 s audio, 6.781 s elapsed, 1,964,519,424 bytes starting free RAM. This is user-provided evidence; this session did not repeat it. The supplied 5.56% WER is one upstream example, not meeting accuracy. The user's real examples demonstrate quality concerns but have no manually transcribed references; no WER is calculated for them.



Inspected pipeline: AudioContext is requested at 16 kHz and recording is refused unless its actual `sampleRate` is exactly 16000; browser's internal input resampling is opaque and actual historical device/context telemetry was not persisted. Worklet averages input channels, blocks at 1600 samples and flushes the final partial block. `DataView.setInt16(..., true)` encodes little-endian PCM with saturation; sherpa reads `<i2` and divides by 32768. Gateway journals before ACK and passes identical PCM bytes to the worker if the bounded queue accepts them. Endpoint detection is enabled with library defaults; decoding defaults and token/model hashes are documented in `models/MODELS.md`. Stop drains the worker and calls input_finished, but 15-second timeout and queue failures lead to incomplete coverage; no per-frame decode delivery audit exists. Endpoint spans are approximate, not word alignment. Capture constraints may apply browser echo cancellation/noise suppression/automatic gain. There is no separately preserved pre-AudioContext original recording, so the journal is the earliest persisted audio, and a comparison against physical microphone input is impossible retroactively.



`bench/inspect_audio.py` compared concatenated journal PCM (the input if no ASR queue loss) against playback reconstruction for three latest stopped sessions. No sequence gaps in 109, 95, and 118 frames. Two had 256 leading silence samples (16 ms) added by playback; one matched byte for byte. Normalized RMS was 0.11480, 0.09898, 0.09192; absolute peaks 0.99997, 1.0, 0.99994; fractions at the PCM clipping threshold 0.00346%, 0.00329%, 0%. Near-full-scale points merit investigating capture gain, but do not prove audible distortion or explain WER. No independent FFmpeg comparison was performed. No inference under pressure: this session measured about 807 MiB available RAM. FFmpeg availability in the sandbox remains unverified.



Added isolated post-stop Faster-Whisper Small CPU INT8 provider consuming the saved WAV per channel, provisional 1800 MiB model budget plus 512 MiB reserve checked against physical RAM and commit; no automatic download. A separate subprocess exits before Qwen notes runs. After stop, refinement then notes are attempted; failures retain live transcript, display reasons and allow retry. The provisional budget is not a measurement, GPU is not enabled, queues are in-process and bounded by single admission, and a service restart marks interrupted jobs failed for explicit retry. The startup task is not a fully supervised durable scheduler; cancellation/crash recovery has not been end-to-end tested. No rolling refinement.



Added immutable transcript versions with individually unique revision-line IDs and channel/time spans; the live version is preserved, refinement creates a new version, and users can select earlier versions or manually correct text/speaker. Notes extraction reads the selected version; edits or selection changes mark prior notes stale. Timestamp reconciliation is segment ordering only: no word-level alignment, speaker diarization or automatic matching to original lines. Source audio remains the journal. Existing citations use revision IDs; exact quote validity does not prove semantic support. The library now polls processing state and exposes retry. Claims are candidates requiring review, not complete polished notes.



Faster-Whisper 1.2.1, CTranslate2 4.9.1 and sherpa-onnx 2.0.3 are installed. CTranslate2 reports one CUDA device, but `ctypes.util.find_library` did not locate `cublas64_12` or `cudnn64_9`; GPU execution is NOT verified and was not attempted. Upstream requires CUDA 12 cuBLAS and cuDNN 9 for current releases. Model download attempt from `Systran/faster-whisper-small` failed with WinError 10013 (network access forbidden); no model was installed. Exact user-run command in `docs/ASR_BENCHMARK.md`. No inference or accuracy comparison performed for Whisper. The scorer requires human-provided text and covers WER, CER and lexical term counts only; real-time factor, latencies, resource peaks, speaker and integrated stability must still be collected. No ground truth or meeting corpus was invented.



Verification: `scripts/check.ps1` passed 13 Python and 2 JS tests, with FastAPI lifecycle deprecation warnings and Windows subprocess transport warnings from cancelled test-server tasks in the initial run. `node --check apps/web/library.js` and Python compileall passed. Tests use fixtures, not Whisper/Qwen real inference; browser UI changes have not been manually verified. Restart checks, model download and real post-stop job completion remain unverified. All gates remain incomplete. Vite/React, glossary/hotwords, detailed metrics, supervised streaming recovery, diarization, decision/commitment ledger, closure audit, shares, search/memory and engineering lab remain incomplete.




Follow-up verification: `scripts/check.ps1` passed 14 Python and 2 JavaScript tests, including a subprocess fixture checking live/refined version preservation; only FastAPI lifecycle deprecation warnings remained. `node --check apps/web/library.js` passed. The subprocess fixture does not run actual inference.


# 2026-12-01 — verified CUDA configuration integrated





The user reports successful standalone GPU Whisper inference with CUDA INT8_FLOAT16, including 1.39 s load, 1.17 s inference and 0% WER on one 6.625 s upstream sample. This is user-executed, single-sample evidence; no broader accuracy or resource peak is implied. Supersedes earlier statements that the local model or CUDA DLLs are absent or GPU inference is unverified.





Implemented automatic project-local CUDA PATH and DLL registration with a retained handle, complete required-DLL validation, CUDA preference, explicit CPU fallback, provisional RAM/commit/VRAM admission, and failure gating so automatic notes do not consume a preliminary transcript after refinement fails. The subprocess remains sequential with notes and timeout/cancellation waits for process termination. Added a read-only transcript-version export for manual ground-truth scoring and Git ignores for runtime, databases, audio and virtual environments. Six stopped sessions and 5,408 journal frames were observed without reading their contents. No real saved recording was refined in this run: the doctor reported 858,071,040 bytes available RAM, below the provisional GPU admission requirement of 1,536 MiB. No dependency or model was installed or downloaded.





Verification: `scripts/check.ps1` passed 17 Python and 2 JavaScript tests, including mocked CUDA path, pressure, and failure-gating checks; Python compileall and `git check-ignore` passed. Tests do not constitute actual GPU pipeline inference or browser verification. The user-reported standalone Whisper benchmark has not been independently repeated here. `bench/export_transcripts.py` and the manual reference workflow are implemented but not exercised on personal recordings. CUDA package provenance, actual model revision and redistribution terms remain unverified.





Outstanding: real saved-audio refinement, human reference and WER/CER, inference resource peaks, full Qwen schema run, worker crash supervision, cancellation controls, real progress, React/Vite UI, measured browser latency, diarization, evidence navigation, ledger, commitments, audit, secure separate share server, search, reconnection, experimental profiles and Lab. The existing UI remains preliminary; no gate or hackathon-ready claim is made. Next: free memory, start `scripts/run.ps1` and retry a stopped session, verify its selected Whisper version and subsequent Qwen result, then gather actual telemetry and manual references. Do not lower admission budgets merely to force execution.







## 2026-12-01 — extraction investigation and evidence checkpoint



Located the user's meeting by matching its refined transcript (session `127594b4-9850-4573-966c-e44ba7f61dc1`); 489 audio frames remain in the journal. The stored ready job contains exactly the two displayed candidates. Thus the frontend did not omit additional persisted candidates. The old single-pass prompt required a single-line quote, limited output to 450 tokens, and silently discarded invalid citations. Since it retained neither raw generation nor rejected candidates, the individual causes of missing claims cannot be determined retrospectively. The saved recording and existing transcript versions were not changed.



Implemented bounded chronological overlapping windows, five sequential schema-constrained passes, multi-line exact quote/offset citations, rejection diagnostics, retry on invalid JSON/output-limit termination, and failure rather than ready on repeated generation failure. Source lines remain unchanged. Existing preliminary library displays diagnostics and provides evidence buttons that load the relevant channel audio at the source line timestamp; that UI change is not browser-tested. Citation validity, semantic support, speech accuracy and human approval remain distinct. Reconciliation is currently exact duplicate suppression only; no lifecycle reducer or semantic validation exists. Model output can still miss or misclassify claims, including treating assignments as accepted; all require review. Rejected candidates are stored in diagnostics, but model omissions are not detectable without comparison to a reference.



Created separately labeled actual-ASR and manually supplied intended fixtures. Deterministic tests cover adjacent-line spans, rejection diagnostics, overlapping coverage, and output truncation failure; they do not prove model recall on either fixture. `scripts/check.ps1` passed 19 Python and 2 JS tests; `node --check apps/web/library.js` passed. Current available RAM was 866 MiB, below the existing 1200 MiB Qwen guard, so no real model was run or benchmarked. User-reported previous browser and individual model successes remain as reported, not independently repeated here.



Remaining mandatory work: real Qwen regression and reconciliation of the expected meeting semantics; context vocabulary and live supervised Whisper with measured word-to-browser latency; automatic pipeline verification and recovery; React/TypeScript product UI; persistent decision and commitment revision lifecycles and closure audit; isolated secure sharing; actual diarization, Chrome/Edge tab tests; FTS historical memory, resource and resilience benchmarks. No gate is claimed complete.




## 2026-12-01 — semantic extraction correction (incomplete; real acceptance pending)



The failed browser result persisted 15 candidates: one proposal, six actions, seven facts and one question; six diagnostics recorded nonmatching evidence. Previous code did not store raw responses or token counts, so their exact cause cannot be established retrospectively. The generic schema permitted every pass to emit every category and required model-written quotations; exact evidence checks did not test meaning. Existing recordings, transcript revisions and saved notes were not modified by this work.



Introduced separate constrained decision, assignment, ownership-change, proposal, open-item and next-step event schemas, nullable fields, narrow prompts permitting empty results, temporary sentence reconstruction with source IDs and deterministic source-offset citation resolution. Local diagnostics in notes_diagnostics now include raw response, token counts where supplied, stop reason, parse failures and candidate rejection reasons. The admin API no longer sends those diagnostics to the UI; no sharing interface is implemented. Model data remains sensitive in the local SQLite database. Narrow literal field checks, greeting/fragment and oversized proposal checks, and unsupported script checks do not establish semantic correctness; all results remain review-required. Exact duplicate reconciliation only is implemented; chronology, task identity, conflicting candidates, resolved questions, decision/ownership lifecycle, semantic entailment, validated synthesis and comprehensive closure remain unfinished. Closure review currently flags missing task owner/deadline and unknown personal acceptance. No human approval or acceptance is inferred. UI labels completed generation as validation incomplete, groups candidate categories and fixes literal question marks around evidence; browser test pending.



Standalone genuine-model command, run from this directory with the IDE closed and Ollama running, after stopping Whisper/recording:

` .\.venv311\Scripts\python.exe bench\semantic_acceptance.py `

The runner uses both saved fixtures, qwen3:1.7b, strict schemas and the existing 1200 MiB free-RAM guard. Exit 0 means its automated reference checks passed, 1 means failed, 2 means incomplete. It saves sensitive responses and metrics under ignored data/semantic_acceptance.json. Metrics are fixture-specific automated proxies and require human semantic review; they are not a held-out benchmark. It does not silently substitute rules for model inference. This run returned exit 2: available RAM approximately 775 MiB; no inference was performed. GPU observation: RTX 3050, 4096 MiB total, 188 MiB in use at inspection, not a peak measurement. There is no evidence yet to justify downloading Qwen3 4B, and its RAM/VRAM fit has not been evaluated. The prior browser acceptance remains failed; no semantic quality improvement is claimed.



Verification: scripts/check.ps1 passed 20 Python and 2 JavaScript automated tests; node --check apps/web/library.js and Python compilation passed. Tests use mocks and do not constitute real Qwen inference or browser acceptance. Product priorities beyond the small closure review remain open: supervised persistent GPU Whisper, vocabulary, engine selection, React/TypeScript frontend, durable ledger and commitment history, full closure audit, secure sharing, diarization, search and recovery/Lab. Window edges can still produce incomplete temporary sentences and reconciling overlapping but differently worded claims remains unresolved. Resume by running the real acceptance command, inspecting private diagnostics and fixing failures before claiming validation.




## 2026-12-01 — semantic triage and live Whisper work in progress



The user reports Qwen3 1.7B on saved_meeting_asr: historical recall 1.0, historical precision 0.30435, 16 false positives, field correctness 1.0, evidence coverage 1.0, with two candidates matching frontend. The second fixture was blocked by the existing RAM guard. These are user-executed results; no new real inference was run here. The reported prior first-fixture result was not persisted by the old runner.



The runner now writes atomically at run start, during extraction and after each fixture, with statuses, diagnostics, resource snapshots, unload request and residency observations. Fixture selection and separate output paths permit independent runs. Historical matching is retained; new one-to-one candidate precision penalizes redundant matches. Predicates remain heuristic, field checks and citation coverage do not prove semantic support, and the new evaluator intentionally cannot pass until independent semantic/commitment adjudication exists. Resume, independent fixtures, robust semantic classification, complete negative controls and field-level scoring remain outstanding. The existing 1200 MiB check remains active per extraction window; residency can still trigger it inside a fixture. Unloading between fixtures is attempted and observed, not assumed.



Added deterministic verification triage: obvious speculation classified as an accepted decision and unsupported fields can be rejected; all retained outputs are ambiguous and need review. Exact citations and model output are not proof of entailment. Reconciliation suppresses high-similarity same-source same-field repeats and flags possible transfers; it does not yet implement a complete task/decision lifecycle, resolve later questions, or reliably identify semantic false positives. Model self-verification is not used. Existing saved records are untouched.



Added opt-in process-isolated CUDA Whisper live prototype: model loaded once, bounded eight-second non-overlapping windows, VAD via faster-whisper, two-second partial attempts, final events, source-time windows, vocabulary environment setting, GPU admission and timeout termination. Default remains Zipformer; explicit selection is required. The new worker has not run real inference, and is not a complete supervisor: automatic fallback/restart, boundary overlap reconciliation, queue and latency/resource measurement, and integrated browser tests are pending. The user-reported verified Whisper refinement is not a live-worker test.



Commands from `verdict` (the report contains private meeting text):



```

.\.venv311\Scripts\python.exe bench\semantic_acceptance.py --fixture saved_meeting_asr.json --output data\semantic_asr.json

.\.venv311\Scripts\python.exe bench\semantic_acceptance.py --fixture saved_meeting_intended.json --output data\semantic_intended.json

$env:VERDICT_LIVE_ASR = 'whisper'

$env:VERDICT_ASR_VOCABULARY = 'PostgreSQL, Kubernetes'

.\scripts\run.ps1

```



Set `VERDICT_LIVE_ASR` to `zipformer` for the existing engine. Fixture reports deliberately exit 1 until semantic adjudication is implemented; exit 2 means incomplete or blocked. Real inference requires adequate measured resources. React frontend, full ledger, commitment intelligence, closure audit, secure sharing, diarization, search, recovery and all uncompleted specification gates remain mandatory.




## 2026-12-01 — live overlap and review separation checkpoint



User reports a successful live browser recording with Whisper Small CUDA INT8_FLOAT16, with the quoted transcript in the task request. Vocabulary was enabled; its independent contribution and audio-to-display/stabilization latency were not measured. The persisted `data/semantic_asr.json` reports 6 true positives, 17 false positives, 0 false negatives, 23 candidates, 26.09% candidate precision, 100% recall and incomplete adjudication; this does not establish improved precision. The clean fixture remains unverified.



The existing process worker now requests word timestamps, retains three seconds of audio after the normal eight-second window, commits words through a cutoff and suppresses already committed timestamps, and flushes trailing audio at stop. A bounded per-meeting update interval is available. This is an initial timestamp heuristic, not a demonstrated guarantee against recognition/timestamp drift, and it has not been tested with the real model or browser. Stable partial prefixes, latency instrumentation, supervised restart, disk replay and improved finalization under a full queue remain outstanding. RAM/VRAM admission and the Zipformer server default were preserved. No model was downloaded.



Recording setup now exposes Whisper/Zipformer choice, optional vocabulary and interval. The status message no longer says the engine is starting after it has reported ready. The notes API exposes a separate review queue, and closure issues are generated only from supported candidates; legacy candidates without verification are treated as needing review. This is presentation isolation, not canonical routing, semantic verification or lifecycle persistence. Existing claims and recordings were not rewritten.



Validation: `scripts/check.ps1` passed 24 Python tests and 2 JavaScript tests; `node --check` passed on studio.js and library.js. A mocked timestamp test covers a boundary duplicate and final flush. No real inference or browser capture was performed this checkpoint. Qwen/Whisper remain sequential by default. Real verification commands: `./scripts/run.ps1`, select Whisper, provide vocabulary and record; compare audio and boundary words manually. With sufficient available memory and recording stopped, run `.\.venv311\Scripts\python.exe bench\semantic_acceptance.py --fixture saved_meeting_asr.json --output data\semantic_asr.json` and repeat with `saved_meeting_intended.json` and a separate output. These runs exercise the old extractor until canonical routing is implemented.



Next: implement and validate canonical event routing, semantic outcomes and durable entity/version reconciliation; React/Vite migration; stable partials, measured lag, supervised replay and queue-safe final flush; sharing, diarization, browser capture verification, search and remaining mandatory product features. No model change is proposed on current evidence. No acceptance gate or complete product is claimed.




## 2026-12-01 — canonical routing first implementation checkpoint



The user reset priorities toward product completion and explicitly deferred further Windows memory investigation and admission benchmarking. Existing guards and sequential execution remain in place.



Replaced six repeated category passes with a single schema-constrained classification/extraction call per window, supporting decisions, assignments, ownership/deadline revisions, proposals, unresolved items, explicit next-meeting topics and context, including empty output. Existing source reconstruction and exact multi-line offsets remain in use. Unsupported literal fields and existing verifier rejections are discarded; all surviving model interpretations remain semantically ambiguous and unreviewed. There is no demonstrated improvement in real-model precision yet. The classifier may still duplicate or misclassify events, and deterministic checks are not semantic proof.



Added SQLite canonical_events with source-version-scoped content/evidence-derived stable IDs, separate review state, and atomic generation replacement together with the notes job. The session detail API exposes the new generated records via existing notes fields. Old notes and recordings remain untouched; stale jobs are not treated as ready. The store is an initial event persistence layer, not a completed decision/commitment entity lifecycle: no human review mutation, linked entities, owner/deadline history, reliable transfer resolution, semantic summaries, or canonical closure audit exists. Existing audit remains limited and supported results remain empty pending verification. The legacy raw job result remains for compatibility. Added a separate negative-control fixture to the real-model runner; its heuristic checks do not replace adjudication. Existing fixture evaluator intentionally cannot pass without human adjudication.



Verification: `.\scripts\check.ps1` passed 26 Python and 2 JavaScript tests. Tests include mock classification, empty output, unsupported deadline and stable persistence; they do not run models. No real inference, browser test or acceptance score was produced in this checkpoint. Run `.\.venv311\Scripts\python.exe bench\semantic_acceptance.py --output data\semantic_canonical.json` with Ollama and the existing model available to gather genuine results; the report contains sensitive transcripts. Automated acceptance still requires human semantic adjudication.



Next: validate actual model routing against both reference fixtures and negative control, repair failures, implement event-level human review and conservative persistent entity/revision reduction with transactional history and canonical closure/synthesis; then live Whisper quality and saved-audio evaluation, React interface and all remaining features. No product gate is claimed complete.




## 2026-12-01 — React product checkpoint and benchmark response triage



Created `apps/frontend` with Vite, React and TypeScript source, a responsive workspace shell, meeting list/detail, transcript revision selection and correction, authenticated audio playback and evidence seeking, notes/refinement actions and polling, meeting-scoped intelligence/review/decision/commitment/closure views, recording and settings entry points. The original capture studio remains at `/studio`; React links there for actual recording, live transcript, vocabulary, and engine settings. These are not yet native React capture controls. Server `/` serves a production build when available, otherwise the original studio, and `/app/assets/` serves built assets. No browser regression test was run.



Inspection of the actual reports confirms the ASR request returned `{"events": []}` directly (336 prompt tokens, 6 generated, stop, not truncated); no downstream filtering caused that empty response. The broad prompt asks one small model to classify multiple event types and produce structured fields in one pass. No examples or deterministic cues were present in that effective request. Sentence reconstruction may join fragmented ASR lines on punctuation and the resulting imperfect language can compound ambiguity, but the precise reason for the model's empty output cannot be established from its response. In the clean run the model returned six classifications with sentence IDs but omitted typed owner/deadline fields, classified the proposal as context and pending work as unresolved; exact evidence did not establish the model's semantic classifications. Other classification errors cannot be corrected reliably by quotation validation alone.



Added deterministic contextual signals that trigger one focused secondary schema-constrained model interpretation after a suspicious empty result, while preserving exact source citations and review-required outputs. Repeated suspicious empty output now fails visibly; ordinary empty greetings remain valid. These signals do not themselves create claims and may conservatively flag harmless discussions. Added `VERDICT_NOTES_MODEL` configuration including matching unload; baseline remains Qwen3 1.7B. Added regression tests using the observed empty response and repeat failure. No model inference or model download occurred. Supported/ambiguous/unsupported remain conservative triage rather than proven semantic entailment; unsupported candidates are excluded and a robust entity lifecycle, typed field recovery and cross-event reconciliation remain incomplete.



Verification: `scripts/check.ps1` passed 28 Python and 2 JavaScript tests. npm installation was attempted but network access did not complete; `npm install --offline --no-audit --no-fund --prefix apps/frontend` failed ENOTCACHED for `@types/react`. Thus no frontend build, TypeScript check, or browser test was completed. Install/build/run commands are in README. Do not claim the React recording flow or frontend has passed regression. Remaining mandatory work includes native React recording and live transcript regression, review mutations and durable decision/commitment history, complete closure logic, model quality validation, summary, secure sharing/export, supervised recovery, diarization, search, browser and offline tests, and all other incomplete gates.




## 2026-12-03 — approved visual direction checkpoint



Refined the React workspace to the approved palette with compact navigation, a Ctrl+K/Command+K palette for navigation and saved meeting titles, real session-state counts, a review entry point, responsive navigation, and an accessible focus treatment. Evidence-bearing claim text opens its citation drawer; source playback now uses a persistent player and seeks after the audio element mounts. Existing API and studio capture remain in use. Counts reflect the sessions returned by the existing API (currently capped at 100), not workspace-wide totals beyond that limit.



Validation: `npm run build --prefix apps/frontend -- --configLoader runner` passed TypeScript and Vite production build. The default bundled Vite config loader encountered sandbox directory access denial; the runner loader worked. `scripts/check.ps1` passed 28 Python and 2 JavaScript tests. No browser, audio playback, or offline end-to-end test was run for this checkpoint. Rebuild after source changes before starting the server.



Remaining: decision history and commitment lifecycle persistence, human review actions, cross-meeting search beyond meeting titles, real summaries, full closure audit, native React recording, and integrated browser verification are not implemented. The current decision/commitment pages show meeting-scoped candidates only; generated candidates are not confirmed records. The G1–G6 gates remain incomplete; see prior checkpoints for model and resource constraints.






## 2026-12-03 - native React recording checkpoint



Implemented the recording setup and live workspace in React, using the existing /assets/audio-worklet.js, 16 kHz framing and authenticated WebSocket gateway. Setup includes microphone/device and tab selection, consent, measured microphone preview, engine selection, per-meeting vocabulary (blank passes null to retain the server default), and Whisper interval. The client tracks session and engine state, measured levels, live partial and final lines, frame acknowledgements, flush/ack before stop, confirmation before navigation, and cleanup. It opens the meeting after the server confirms stop; post-stop refinement state is queued before that confirmation. /studio remains available.



Server reports its selected engine and classifies database recording rows without a live connection as interrupted, without rewriting historical rows. Disconnect marks transcript coverage incomplete; interrupted audio can be inspected, and explicit recovery changes the session to stopped with incomplete coverage, without claiming a normal stop or automatically scheduling processing. No discard or resume of live capture is implemented. Process restart and connection loss can leave unacknowledged audio missing; browser reload cannot capture audio during the gap. Classification uses in-process connection state and assumes the existing single local server process.



Validation: scripts/check.ps1 passed 29 Python tests and 7 JavaScript tests, including isolated recovery/audio and mocked client lifecycle, framing, transcript, acknowledgement, permission, degradation and disconnect checks. npm run build --prefix apps/frontend -- --configLoader runner passed TypeScript and Vite 6.4.6 (34 modules). Tests do not exercise real browser audio, device permissions, shared-tab capture, actual inference, or GPU admission. No new model was downloaded and no inference was run. No production meetings were modified by tests.



Next: restart the server, perform the manual Chrome/Edge capture and interruption checks, verify source alignment and stop behavior with real devices, and retain /studio until acceptance. Existing worker supervision/replay, browser capture acceptance, diarization, quality evaluation and all unfinished gates remain open. Recovery is an inspection/finalization path, not automatic audio or transcript reconstruction; refinement and intelligence may fail independently while acknowledged audio remains available.



## 2026-12-03 — native recognition settings correction



Made the React speech recognition panel always visible with explicit Whisper CUDA and Zipformer CPU choices, fractional Whisper intervals from 0.5 to 8 seconds, and meeting vocabulary. Recognition preferences persist in browser local storage; title, consent and source choices are not persisted. Zipformer does not consume vocabulary, which the panel explains; it retains the vocabulary for Whisper. The live panel shows the engine selected by the server and its separate recognition state. Fixed the legacy studio engine labels. The native client permits a new session after completion, and continues to use the existing capture, stop and save path.



Verification: `.\scripts\check.ps1` passed 32 Python and 9 JavaScript tests (16 existing FastAPI deprecation warnings). Added mocked WebSocket/worker selection and client payload/persistence tests, plus a Whisper decoder test for vocabulary and a fractional update interval. `npm run build --prefix apps/frontend -- --configLoader runner` passed TypeScript and Vite (35 modules). No browser/device capture, real inference or GPU admission test was run, and no model was downloaded. Next: perform the previously documented manual Chrome/Edge capture and save checks with actual devices and recognition workers. G1–G6 and previously recorded gaps remain open.




## 2026-12-03 - reviewed records, local sharing and search checkpoint



Implemented additive SQLite `domain_entities`, `domain_revisions`, `review_actions` and `share_tokens` tables and indexes, plus nullable session creation time and an archive flag. Existing session dates remain unknown; no recording or audio was deleted. Changed extraction identity includes status, owner, deadline and typed event, so changed interpretations do not inherit prior approval. Inactive original events and changes of selected transcript revision mark reviewed records stale. New domain entities are created only through explicit review; history preserves manual status, owner and deadline changes and their reasons. Acceptance starts unknown. Review uses expected-state and entity-revision conflicts; original canonical payloads and source transcript revisions are retained. Event relationships, automatic task identity reconciliation, evidence-backed transfer/deadline interpretation, and all review types are not complete.



Added authenticated review, entity listing/revision, closure, meeting rename/archive, share management, Markdown/JSON export and full-text search endpoints in `server/receipts/app.py`. Closure reports not analyzed, unavailable, incomplete, review required, issues detected or no detected issues; its current deterministic checks cover unreviewed candidates, open items, stale evidence, proposals, missing owners/deadlines and unknown acceptance. Conflicts, dismissal, relationships and comprehensive audit remain open. Empty extraction is incomplete. The React review queue supports approval, rejection and edit/approve; ledger and commitment pages show reviewed records and revision history; meeting details expose rename/archive and share/export. Recording engine label separators were corrected. The command palette searches a transactionally rebuilt SQLite FTS5 index containing titles, selected transcripts and current reviewed entity text; search results navigate to meetings, not yet directly to a highlighted segment. Archived meetings are omitted. Existing legacy candidates without canonical IDs cannot be reviewed until regenerated.



The separate `receipts.sharing:app` exposes only `GET /s/{token}` and opens SQLite read-only. Tokens use 32 random bytes, are stored as SHA-256 hashes, have expiry and revocation, and refer to an immutable snapshot of reviewed active records for one explicit meeting/transcript revision. The response does not contain raw transcripts, audio, prompts, diagnostics, or credentials. Snapshots currently contain no citations or approved summary; a missing summary is stated explicitly. Share management is on the existing local admin service. `scripts/share.ps1` binds the separate service to loopback and disables access logs. Links are same-device only: LAN sharing has not been implemented, tested or enabled. Do not bind the administrative service publicly. Exports contain the same limited reviewed snapshot. No printable report or LAN mode was added.



Validation: `scripts/check.ps1` passed 40 Python tests and 9 JavaScript tests; FastAPI emitted 18 existing lifecycle deprecation warnings. The Python tests include isolated database and mocked/in-process HTTP checks for review conflicts and history, stale evidence, ownership/deadline revisions, search revision and archive updates, share hash/scope/expiry/revocation, and absence of admin routes on the read-only app. These do not establish real browser sharing, complete security assessment, model accuracy or live recording behavior. `npm run build --prefix apps/frontend -- --configLoader runner` passed TypeScript and Vite (36 modules; JS 270.62 kB, gzip 82.63 kB). No actual model inference or real microphone, tab, two-speaker, Chrome/Edge or performance test was run. No under-two-second latency or diarization claim is made. Existing automatic post-stop refinement/notes and interrupted-session handling were preserved, not newly verified end-to-end.



Launch: `npm run build --prefix apps/frontend -- --configLoader runner`, then `.\scripts\run.ps1`. For same-device shares, start `.\scripts\share.ps1` in another PowerShell window. Create a share from a meeting after reviewing a candidate; the token is displayed once. Copy/open the resulting 127.0.0.1 link in another browser window on the same device. Offline exports work without the share server. Real acceptance: record consenting participants in Chrome and Edge with microphone and shared tab audio, stop/save, check playback and source timestamps, wait for refinement and intelligence, review/correct claims, inspect stale revision behavior, run the separate share service and test copied/revoked links, and measure capture-to-display latency and two-person diarization separately. Do not claim the latter two pass without genuine measurements.



Remaining highest-priority implementation: reconcile ownership/deadline/decision relationships with explicit human confirmation and evidence; upgrade extraction and validate on real independent model fixtures; complete persistent processing job histories and recovery; implement genuine same-microphone diarization with a verified compatible model; complete LAN-restricted sharing, evidence in exports, search navigation, organizational memory, engineering metrics, comprehensive closure, and real-device acceptance. Next concrete step: add explicit reviewed links from an ownership/deadline revision candidate to an existing commitment, write evidence-linked revisions atomically, and test unrelated-task and stale-operation rejection. Do not infer cross-meeting identity from keywords. The full product and hackathon requirements remain incomplete.




### Follow-up - explicit transfer and deadline links

Added `POST /api/sessions/{session_id}/events/{event_id}/link` and a review control allowing a person to choose the existing commitment, confirm identity, and record a reason. New owner/deadline text must appear in the cited quotation. The update, review action and entity revision are transactional; the revision retains the source event and its meeting/revision, and ownership changes reset personal acceptance to unknown. Stale event/entity and repeated submissions fail. If any linked source revision becomes stale, the entity is flagged stale and omitted from search. Share snapshots exclude entities containing revisions from a different meeting or transcript version so that a scoped link does not leak another meeting. Reopening a linked review is not implemented; a new corrective revision is required. The UI links to the originating meeting but does not yet open each revision source directly. No semantic identity is inferred from keywords.

Next: implement reviewed decision supersession and evidence navigation for each revision, and complete reliable extraction, processing recovery, device acceptance, diarization and remaining milestones listed above.

Final follow-up validation: `scripts/check.ps1` passed 41 Python and 9 JavaScript tests (18 FastAPI deprecation warnings); the latest TypeScript/Vite production build passed with 36 modules, 271.77 kB JavaScript and 82.92 kB gzip. These are automated fixture/in-process checks, not real-device, genuine-model, LAN or measured-latency acceptance.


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

Summary integrity follow-up: approval records a fingerprint of source review states and linked entity revisions; later source review or entity changes mark the approved summary stale and exclude it from new shares until a person reassesses and reapproves it. The additional additive migration is `summary_revisions.source_reviews_json`. The latest frontend build after this follow-up passed (40 modules; JS 284.63 kB, gzip 86.04 kB).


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

## 2026-12-03 - verdict-3 real acceptance investigation (partial)

Inspected the existing database in SQLite read-only mode. Selected Whisper revision `53eedec9-a82c-4e92-a4b0-7c260ecded2a` followed intelligence on revision `ecec2313-c82b-4346-9172-3db3687e98ef`; the transcript text is identical, but its source line IDs and evidence revision differ. The latest intelligence attempt finished at 08:41:01 UTC and a new Whisper revision was created at 08:41:15 UTC. There is no summary for the selected revision. Historical summaries and claims remain in the database. No domain entities were present. Source audio, transcript, and reviewed records were not modified.

The stored raw diagnostics show canonical routing returned `{"events": []}`, then the focused empty retry emitted 13 events, mostly assignments, including the meeting purpose and thanks. Literal citation and field checks rejected some fragments, leaving 10 candidates; verifier unconditionally categorized surviving events as ambiguous. Reconciliation only identifies nearly identical same-kind claims that share an exact source span, so separate request and acceptance sentences and changes are not linked. Field repair suggested Rahul, but the prior trigger failed to request owner repair for a direct-address question. The job record does not record the model, actual prompt, or schema, so the exact historical model and exact historical prompt cannot be proven from stored diagnostics; the application default was qwen3:1.7b and current code uses RoutedEvents schema, but environment overrides and code changes are possible. Future routing diagnostics now retain model, prompt, and schema locally; these contain transcript text.

Added `server/tests/fixtures/verdict_3_actual.json` from the selected revision and separate `verdict_3_expected.json` adjudication. Added source-preserving sentence reconstruction and narrow false-positive checks; the existing sentence assembly already joined the split decision and request. Improved routing instructions and literal owner field-repair triggering. Corrected current-revision candidate presentation, truthful missing-summary pipeline state, and the diarization admission label; compacted stage display and collapsed technical history. These are partial mitigations: they do not implement typed lifecycle detection and reconciliation, a grouped transactional review, a useful current-revision summary, full workspace tabs, acceptance metrics for this new fixture, or all requested regression cases. In particular an incorrectly routed explicit decision is rejected, not automatically restored as a decision. The system must not be called acceptance-ready.

Both qwen3:1.7b and qwen3:4b-q4_K_M are installed; Ollama tags endpoint responded. Free RAM was 815 MiB at the first snapshot and 745 MiB later, below the unchanged 1200 MiB notes guard. No inference or model comparison was run. The existing `bench/semantic_acceptance.py` uses predicates for a different reference meeting and must be extended with a separate scorer before using it for this fixture. Reproducible existing controls: `.\.venv311\Scripts\python.exe bench\semantic_acceptance.py`; after adding an independent verdict-3 scorer, run it for each installed model with `$env:VERDICT_NOTES_MODEL='qwen3:1.7b'` and then `'qwen3:4b-q4_K_M'`, retaining separate result files. Never lower the resource guard.

Validation: `scripts/check.ps1` passed 70 Python and 10 JavaScript tests (20 FastAPI deprecation warnings); frontend production build passed, 41 modules. The check was run before the subsequent diagnostics-only addition of prompt, schema and model fields. No browser or actual model acceptance performed. Continue first with typed lifecycle events, conservative auditable relationship suggestions and transactional review, then correct summary/revision integration and the integrated workspace, add the independent fixture scorer and run real admission-permitted inference. Do not change production meeting data for experiments.

## 2026-12-03 - typed lifecycle proposals and grouped review (partial acceptance)

Implemented source-aware sentence context with channel, anonymous speaker and timestamp metadata; exact citations still address immutable per-line offsets. The routed event contract now includes requests, assignments, acceptance, historical ownership, transfer proposal/confirmation, deadline revision/acceptance, completion, cancellation, rejection, decision, context and open items. A narrowly scoped affirmative decision recovery changes a misrouted assignment to a decision; quoted, conditional or negated text is not automatically recovered. The semantic verifier has a narrow affirmative-decision supported outcome, explicit unsupported controls, and otherwise remains conservative; it is a heuristic and not independent semantic proof. Prompts request shared task references and retain per-event citations. Routing and repair diagnostics retain model, schema, prompt, options, timing and raw response locally. Model selection remains VERDICT_NOTES_MODEL.

Added `server/receipts/reconciliation.py`: ordered events with the same complete model-provided task reference form a review suggestion, not a verified identity; unanchored acceptance/change alone does not create a task. Proposed groups retain event links, owner/deadline histories, unknown personal acceptance and uncertain relationship warnings. Processing orders candidates by their source line/offset before generation. The API exposes revision-scoped suggestions and transactional group approval and rejection. Approval requires explicitly selected events, explicit state confirmation, valid current citations, field values present in the selected source, review-state checks, and guards against duplicate submission and exact same-state promotion; it records review actions and revisions with all selected event links. Different references are never automatically joined. Human review remains necessary and grouping by exact model-provided reference can still miss or mis-suggest relationships. A suggested group does not itself update a reviewed record. Linking a group to an existing reviewed entity is not implemented; existing individual revision-link controls remain available. Acceptance cannot be promoted as verified personal acceptance through this workflow.

Summary drafts now use proposed groups, retain context separately and show ownership/deadline/identity uncertainty. An empty extraction does not create a summary. Pipeline summary presentation checks that the artifact is current. Closure reports unreviewed ownership and deadline changes and does not mark context-only extraction complete. The React meeting view has Summary, Decisions, Commitments, Transcript and Closure Audit tabs, compact reviewed-record tables, source controls, grouped event selection, reject controls, contextual history, collapsed raw candidates and technical attempts, and audio controls. Browser interaction and accessibility were not manually tested. Grouped review does not yet edit an existing entity; closure conflict detection and comprehensive issue derivation remain incomplete. There is no automatic selected-revision regeneration.

Added the independent `bench/verdict3_score.py` and event references in the separate adjudicated fixture. The scorer reports one-to-one heuristic event/source matches and entity counts/field checks separately, checks source offsets when lines are supplied, and explicitly requires adjudication rather than claiming semantic acceptance. Its duplicate detection catches exact normalized duplicates only; semantic similarity and lifecycle relationship scoring remain heuristic. The scorer is now selectable in `bench/semantic_acceptance.py`. It does not generate production results.

Genuine model attempts, both including verdict-3, clean, noisy and negative fixtures, were blocked at unchanged notes admission before inference. Results are `data/semantic_verdict3_qwen17.json` and `data/semantic_verdict3_qwen4.json`; no precision, recall, entity accuracy or model comparison can be asserted. No original meeting audio, transcript or reviewed records were changed. Reproduce separately after resource admission permits:

```
$env:VERDICT_NOTES_MODEL='qwen3:1.7b'
.\.venv311\Scripts\python.exe bench\semantic_acceptance.py --fixture verdict_3_actual.json --fixture saved_meeting_asr.json --fixture saved_meeting_intended.json --fixture semantic_negative_controls.json --output data\semantic_verdict3_qwen17.json
$env:VERDICT_NOTES_MODEL='qwen3:4b-q4_K_M'
.\.venv311\Scripts\python.exe bench\semantic_acceptance.py --fixture verdict_3_actual.json --fixture saved_meeting_asr.json --fixture saved_meeting_intended.json --fixture semantic_negative_controls.json --output data\semantic_verdict3_qwen4.json
```

Verification: `scripts/check.ps1` passed 79 Python and 10 JavaScript tests; 20 existing FastAPI lifecycle deprecation warnings. `npm run build --prefix apps/frontend -- --configLoader runner` passed (42 modules). Tests include mocked typed event extraction, separate similar tasks, ownership/deadline chronology, missing references, group rollback, partial rejection, retry conflicts and stale revision. They do not prove genuine model accuracy, robust semantic identity, a complete review workflow, or real-browser behavior. The actual verdict-3 one-decision/two-commitment outcome remains unverified. Continue with measured model output and field repair, stronger context-aware relationship proposals, linking proposals to existing records, full audit findings and real browser acceptance. Do not relax admission or claim product readiness.

## 2026-12-03 — intelligence correction, partial checkpoint

The requested production correction is **not complete and not accepted**. The browser and saved benchmark were separate inferences; their outputs cannot be assumed identical. The benchmark saved `authentication_api`; the browser reported `authentication_api_completion` and a different extra decision. The old task normalizer counted underscores as word characters and discarded a single-token key, so multiple assignments with the same underscored reference formed separate groups. Owner and deadline were not group-key components. The original scorer compared display text and therefore did not reliably test duplicate references across different runs.

Changed the normalizer, separated reference from display text with source-based fallback, recovered a limited set of direct affirmative event types and explicit deadline changes, grouped audit review requirements by proposed entity, and made proposal review and summary editing opt-in. Legacy generated summaries containing identifiers now request regeneration. Processing stage display calls the automated review step candidate preparation. The scorer now recognizes underscored reference duplicates and reports undefined empty-event precision as null. This is not a full task identity resolver, temporal reducer, field-level verifier, or shared pipeline. Existing generated summaries must be regenerated for corrected content; reviewed data and transcript revisions were not modified.

`bench/replay_semantic_response.py` replays the exact saved Qwen3 1.7B responses using an in-process mock transport and checks the request prompt and schema. It cannot initiate inference and is explicitly labelled replay. On saved run `73a9036a-3f4d-4552-8e84-b1806f83665d`, heuristic scoring after these changes: 8/8 source events correctly typed, 80% event precision, 100% event recall, 2 false positives, 10 valid evidence references, 9 ambiguous; one decision, two commitments, three entity matches, zero reference duplicates, no verified personal acceptance. Current authentication owner and deadline and current testing owner match; previous deadline and owner and the testing lifecycle relation still fail. This is replay of one genuine old response, not new model accuracy, and requires human adjudication. The 4B run remains resource-blocked and unmeasured.

The all-ambiguous behavior comes from deterministic `verify_candidate`: it does not call a semantic verifier and defaults to ambiguous except a narrow explicit-decision rule. Production and benchmark share extraction/reconciliation functions but independently orchestrate windows, serialization, and persistence; no per-attempt reproducibility metadata or shared end-to-end entry point exists yet. Do not call parity established. Browser workspace still needs the requested structured summary, complete lifecycle/identity review, grouped linking, field uncertainty, actual artifact-state status, and full UX work. Audit does not yet derive all lifecycle issues. Scoring remains heuristic. Do not treat this checkpoint as production acceptance.

Next: implement the shared pipeline and attempt metadata; resolve related events conservatively without merging generic single-word references; implement chronological proposed/confirmed transitions, previous fields, rejection and conflict handling; add field-level evidence/identity states and comprehensive tests; finish summary, closure, review and workspace UX; compare the same serialized run through API and benchmark; run new admitted inference on all fixtures and browser acceptance. Keep resource guard and original diagnostics intact. Commands: `.\.venv311\Scripts\python.exe bench\replay_semantic_response.py`; `.\scripts\check.ps1`; `npm run build --prefix apps/frontend -- --configLoader runner`; `.\.venv311\Scripts\python.exe bench\semantic_acceptance.py --fixture verdict_3_actual.json --output data\semantic_verdict3_next.json` when admission permits.

## 2026-12-03 - lifecycle and shared intelligence continuation (not production accepted)

Implemented an ordered deterministic lifecycle reducer in `server/receipts/reconciliation.py`. It retains original/current deadlines and owners, source-linked history, pending proposed changes, acceptance event IDs, conflicts and transition evidence; participant acceptance remains unknown and human approval remains separate. A direct imperative deadline instruction is represented as a proposed current state with an explicit review-required transition; suggestions remain pending until an acceptance. Rejections clear a single unambiguous pending change; contradictory or unlinked changes are retained as conflicts. Exact-reference identity now distinguishes common implement/test/deploy action families. A generic one-word reference can relate historical ownership, an intervening pronominal transfer proposal and a confirmation only when the explicit task wording overlaps; this remains a suggestion requiring review. Differently worded references and more complex anaphora are not reliably resolved, and source order is assumed by the reducer. Field-level support labels identify literal source presence, identity uncertainty and review state, not independent semantic verification. Broad model event verification remains mostly ambiguous.

`server/receipts/intelligence.py` is now called by production, the semantic benchmark and replay for windowing, typed extraction, deduplication, serialization and source ordering. Production persists successful run metadata and local diagnostics in `intelligence_runs`: input revision/fingerprint, run ID, model where present, generation options, prompt/schema hashes, pipeline version, mode and duration. Lab exposes metadata but not raw prompt text. Failed attempts do not yet receive complete run metadata; historical model details remain unknown when not retained. Grouped proposals, summary and audit use the same reducer, although the benchmark and API still independently invoke proposal construction after this common extraction path; complete serialized end-to-end parity remains unproven. A controlled test compares shared-path output; it is not a production API versus benchmark end-to-end saved-response parity test.

Added a transactional grouped link operation and UI for linking explicitly selected evidence to an existing reviewed same-meeting entity, guarded by transcript/entity revisions, evidence validity, explicit reviewer confirmation and duplicate review checks. Selected owner/deadline changes must appear in selected citations and reset acceptance when the owner changes. It does not automatically approve related events. Generated summaries now include suggested ownership/deadline change sections, and audit derives missing fields, pending changes and conflicts for reviewable proposals. The workspace includes a compact suggested decision/responsibility section, current review state, real date/duration/audio-source metadata, secondary processing controls, keyboard focus styling and responsive tabs. This is not yet the full requested redesigned workspace, polished structured prose, or complete closure taxonomy; browser acceptance has not been repeated.

Genuine saved Qwen3 1.7B response replay (no new inference), `bench/replay_semantic_response.py`: 8/8 reference event types, precision 80%, recall 100%, 2 heuristic false positives, 10 exact valid citations, 9 ambiguous candidates; one decision, two commitments, 3/3 entity matches, no duplicate references or unsupported participant acceptance; expected current/previous owner and deadline checks and both fixture relationship checks pass. The two unmatched candidates are meeting purpose (informational context excluded by reference event list) and an additional first-person future commitment sentence (potentially meaningful but not an adjudicated reference event). Do not remove either merely for score. Replay remains unaccepted, requires human adjudication, and is not a new model-quality result. Admission check for fresh inference failed with the existing `Insufficient free RAM` guard; no inference or model download occurred, and 4B remains unmeasured.

Validation before last two additional reducer tests: `scripts/check.ps1` passed 87 Python and 10 JavaScript tests, with 20 existing FastAPI deprecation warnings; the frontend production build passed. Additional focused reducer tests passed. Full final validation should be rerun after this entry. Further work: robust task linking across different references with explicit uncertainty and conflict review; calibrate event/field-level semantic verification and evidence integrity; complete supported-vs-proposed semantics for varied language; persist failed-run metadata and prove production/API/benchmark replay parity; broaden grouped corrections and audit; complete responsive evidence-centered workspace and structured reviewed summary; conduct genuine model and browser acceptance. Preserve source recordings, immutable transcript versions, previous reviewed records, saved diagnostics and the admission guards.

Final validation for this checkpoint: `.\scripts\check.ps1` passed 89 Python and 10 JavaScript tests (20 FastAPI deprecation warnings); `npm run build --prefix apps/frontend -- --configLoader runner` passed (42 modules). The replay was rerun after the reducer changes and retained the metrics above. No new browser acceptance or genuine inference was performed.

## 2026-12-03 - production response reconciliation and partial interface restoration

The repository has no Git commits and all source is untracked; no earlier frontend snapshot was found in the workspace. Exact restoration of the previously approved interface is therefore not established. Exposed processing and meeting controls again, removed the new sticky tabs treatment, kept the five tabs and review/evidence features, and removed visible question-mark artifacts in audit/search. The header, sidebar, forms, spacing and other layouts cannot be verified against the unavailable previous version. No new visual design was intentionally introduced. Browser acceptance remains outstanding.

Read the latest stored verdict-3 run without modifying the source database: run `bdadac6494994bf9b0e61034e35bf17e`, Qwen3 1.7B, revision `16f86d94-a945-460a-8ad9-b6e80f6c1bfa`, input fingerprint `62d0bb5711c532c1e5538baebaaf2e6f84f6865abccb03b4884db6bb7cb06859`. Assignment and acceptance use `authentication_api_completion`; revision and deadline acceptance use `authentication_api_deadline`. The previous exact-key grouper put these in separate groups and discarded the lifecycle-only group from proposals, so the reducer and API returned Friday. The stored generated summary also contained Friday. Historical testing ownership had a null reference and was likewise disconnected from the transfer. The source transcript and raw diagnostics are unchanged.

Conservative unique concrete-object matching now suggests related lifecycle groups, checks action-family compatibility, and leaves multiple matches unmerged. The retained run reduces to one authentication task, Rahul, original Friday, current Monday, with both revision and acceptance evidence; the testing task retains previous owner Divyash and current owner Aman. Personal acceptance stays unknown and relationships require human review. Grounded task statements and a narrow decision rephrasing are generated without altering source quotations. Existing unreviewed generated summaries are rendered from current proposals on read; persisted summary revisions and all human edits/approvals remain intact. Existing supported/ambiguous candidate labels remain cautious; new extraction records a separate source-pattern classification for explicit deadline revisions. Failed runs with an available input revision now retain limited metadata and diagnostics; failures before input selection cannot yet have complete run metadata.

`bench/replay_production_run.py` replays the retained model responses with matching model, prompt and schema, through production extraction, isolated SQLite persistence, session API serialization, and benchmark scoring; it checks fingerprint, claims and normalized lifecycle parity. This is replay, not inference. The source database is opened read-only and copied to an isolated temporary database. On the retained run: 8/8 reference event types, 80% heuristic precision, 100% recall, one decision, two commitments, 3/3 entity matches, all applicable current/previous field checks and both relationship checks pass, no duplicate references or unsupported personal acceptance. These scores still require human adjudication. The separate saved fixture replay gives the same headline metrics. A regression test uses the retained production diagnostic when available and skips when absent; independent synthetic linking and ambiguity tests also run.

Validation: `scripts/check.ps1` passed 92 Python and 10 JavaScript tests (20 existing FastAPI deprecation warnings); production frontend build passed 42 modules. Final historical-owner adjustment was followed by focused regression checks. No inference was attempted, resource thresholds were not changed, and no model downloaded. Existing recording, database, immutable evidence, sharing, grouped review, run metadata and admission logic were retained. Limitations: contextual linking and generated statements are narrow heuristics, ambiguous unlinked lifecycle candidates remain in raw extraction rather than a dedicated suggested-link UI; semantic classification remains mostly ambiguous; failed-run metadata can be incomplete; exact approved frontend snapshot and actual device/browser acceptance are unavailable. Next: obtain a recoverable prior frontend snapshot, restore and compare visually in a browser, exercise playback and review on real devices, expand ambiguous-link review, and validate genuine admitted inference on additional meetings.
