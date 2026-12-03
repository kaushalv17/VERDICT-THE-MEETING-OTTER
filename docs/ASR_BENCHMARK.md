# Standalone ASR benchmark

Close Antigravity, Codex, browsers and other unneeded applications first. Do not close unrelated processes automatically. In a new PowerShell window run:

```powershell
cd "C:\Users\DELL\Desktop\THE OTTER_MEETING BOT\verdict"
.\.venv311\Scripts\python.exe -c "import psutil; print('Available MiB:', round(psutil.virtual_memory().available / 1024**2))"
.\.venv311\Scripts\python.exe .\bench\asr_standalone.py --reference "AFTER EARLY NIGHTFALL THE YELLOW LAMPS WOULD LIGHT UP HERE AND THERE THE SQUALID QUARTER OF THE BROTHELS"
```

This uses the model's supplied `test_wavs/0.wav` and its supplied transcript. It is sample speech, not a real team meeting. The script requires at least 1,200 MiB available RAM and does not disable the normal model guard. It runs one CPU model and does not start the application or Ollama. The result JSON is written under `bench/results/` only when a final transcript exists. It reports model load time, decode time and RTF, peak process RSS, partial/final event counts and WER against the supplied reference. Peak RSS is sampled every 100 ms; short spikes can be missed. WER normalizes case, punctuation and whitespace only. It does not report browser paint or word-level latency, speaker accuracy, meeting quality or GPU compatibility. No benchmark result exists until the command completes successfully.

For the actual gateway separately, first start `./scripts/run.ps1` in one PowerShell window and run this in another after checking free memory:

```powershell
cd "C:\Users\DELL\Desktop\THE OTTER_MEETING BOT\verdict"
.\.venv311\Scripts\python.exe .\bench\replay.py .\models\sherpa-onnx-streaming-zipformer-en-2023-06-26\test_wavs\0.wav
```

The gateway replay is paced at 1x and records a session in the local database. It reports event counts, not WER or word latency. It is not a browser microphone test. Do not run the standalone and gateway benchmarks simultaneously.

## Meeting quality evaluation and Whisper Small

Start from manually labelled speech. Do not use a model-generated transcript as the reference. Save consenting audio and a verbatim reference covering Indian English, names, organizations, technical vocabulary, numbers, deadlines, multiple speakers, conversation, noise and Hinglish when applicable. Record exact audio/model identifiers and segment boundaries. Existing PCM journal is the only stored capture; there is no independent original source before browser audio processing.

The existing local Small model and CUDA runtime are already installed; do not redownload them. Restart VERDICT from a fresh PowerShell using `./scripts/run.ps1`, open a stopped meeting and select **Refine transcript or retry**. CUDA INT8_FLOAT16 is preferred, with provisional RAM, commit and free-VRAM admission thresholds. If denied, close unneeded applications and retry. An explicit CPU fallback can be selected before starting the server with `$env:VERDICT_WHISPER_DEVICE = 'cpu'`; it has a separate 1800 MiB plus OS reserve admission budget. No automatic CPU retry occurs after a GPU failure. See `models/MODELS.md` for provenance limitations.

To compare the preserved versions, copy the session ID from the browser's requests or database, then export into a new private directory under ignored `data/`:

```powershell
.\.venv311\Scripts\python.exe .\bench\export_transcripts.py SESSION_ID --output .\data\evaluation\meeting1
```

Listen to the saved audio and manually write a verbatim `reference.txt` in that directory. Create a manifest using the actual exported filenames and run the scoring command below once per version. Keep evaluation files private: transcripts can contain sensitive meeting content. Exported versions are read-only copies; original audio and revisions remain in the database. This workflow does not measure time or memory peaks.

`bench/inspect_audio.py data/receipts.db SESSION_ID --channel 0` reports journal continuity, levels, clipping and difference between concatenated PCM and the timeline-adjusted WAV; it cannot prove what the ASR consumed if its queue dropped frames. Use `bench/score_meetings.py manifest.json` after saving human references and model outputs. Manifest example:

```json
{"samples":[{"id":"meeting-1","reference":"reference.txt","hypothesis":"hypothesis.txt","terms":{"names":["Asha Rao"],"technical":["PostgreSQL"],"numbers_deadlines":["Friday"]}}]}
```

Use the same audio and reference for each candidate, report substitutions/deletions/insertions where available, and measure latency, real-time factor, peak RAM/VRAM and stability separately. This scorer reports aggregate edit-distance WER/CER and exact lexical term matching, not semantic accuracy or speaker attribution. No Indian-accented meeting benchmark has been run. Small.en, a licensed verified Indian-English Zipformer, and quantized Turbo remain candidates only if measurements justify trying them sequentially.
