# VERDICT

Early G0/G1 checkpoint. Run `./scripts/run.ps1` and visit `http://127.0.0.1:8000/`. A preliminary capture interface, recording gateway and background ASR connection are implemented, but browser capture and real speech inference have not been verified. The speech engine refuses to start when available RAM is below its provisional 1,200 MiB guard. No end-to-end product gate has passed.

Run `./scripts/check.ps1` for current lightweight tests. The existing `.venv311` uses Python 3.11; `requirements-bootstrap.txt` captures the installed package versions, but a clean install has not yet been verified. `node tools/doctor.cjs` shows a hardware snapshot, though its PATH-based tool checks do not yet locate the project virtual environment or applications outside PATH. See `docs/PROGRESS.md` for blockers and resumption instructions. The authoritative specification is in the parent directory.


### Transcript and notes checkpoint

Recording journals audio even when the speech engine cannot start. Open a stopped meeting in the library and select **Generate or retry notes** after the transcript has complete coverage. The generated candidates have exact citations but require human semantic review. Qwen is loaded for the processing job and an unload is requested afterward. Browser capture, real schema-constrained extraction, and end-to-end notes have not yet been verified. The default ASR admission budgets are documented in `docs/PROGRESS.md`; do not lower them without measuring integrated memory and commit headroom.

Current checkpoint: post-stop CPU Whisper refinement and transcript revision groundwork are implemented but unverified with real model inference; the model is absent and network access was denied. See `docs/PROGRESS.md` and `docs/ASR_BENCHMARK.md` for the exact download command, measured PCM inspection and remaining work. Recent user-reported browser capture succeeded; no gate has passed and no general transcription accuracy is established.

## React application

From the `verdict` directory, install project-local frontend dependencies and build:

```powershell
npm install --prefix apps/frontend
npm run build --prefix apps/frontend
.\scripts\run.ps1
```

Open http://127.0.0.1:8000. The server serves the React build when present; without it the original studio is served at `/`. The original studio is always available at http://127.0.0.1:8000/studio. Recordings and live capture continue to use that studio. The React meeting workspace uses the existing local APIs. Review decisions, persistent commitment lifecycles and cross-meeting aggregation are not implemented.

The notes model defaults to `qwen3:1.7b`; an already-installed compatible Ollama model can be selected before starting the server with `$env:VERDICT_NOTES_MODEL = 'model:tag'`. Do not interpret an alternative model as validated without running the same fixtures and checking resources. No model is downloaded by this setting. The benchmark runner currently identifies its baseline as Qwen3 1.7B; use separate output paths and record the actual setting when comparing models.
