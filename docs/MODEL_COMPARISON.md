# Controlled local intelligence model comparison

The baseline remains `qwen3:1.7b`. A reasonable candidate for a controlled comparison is `qwen3:4b-q4_K_M`: it is the original Qwen3 4B quantized model, rather than an unpinned alias that may resolve to a different release. [Ollama's tag list](https://ollama.com/library/qwen3/tags) reports a 2.6 GB model download; [Qwen's release announcement](https://qwenlm.github.io/blog/qwen3/) identifies the original dense Qwen3 models as Apache 2.0. Disk size is not runtime RAM or VRAM usage. Actual fit, CPU/GPU placement, latency, schema reliability and accuracy are unmeasured; use adequate headroom and the higher-memory machine if necessary.

No model is downloaded by VERDICT. If you choose to install the candidate, run `ollama pull qwen3:4b-q4_K_M` yourself. Use the same fixture and settings with separate private output files, stopping recording and other inference first:

```powershell
$env:VERDICT_NOTES_MODEL = 'qwen3:1.7b'
.\.venv311\Scripts\python.exe bench\semantic_acceptance.py --output data\semantic_1_7b.json
$env:VERDICT_NOTES_MODEL = 'qwen3:4b-q4_K_M'
$env:VERDICT_NOTES_MIN_FREE_MIB = '4096'
.\.venv311\Scripts\python.exe bench\semantic_acceptance.py --output data\semantic_4b.json
```

`VERDICT_NOTES_MIN_FREE_MIB` strengthens the existing 1200 MiB minimum and cannot reduce it. The suggested 4096 MiB is a provisional admission setting, not a verified peak or guarantee of fit. Ollama may use CPU memory, GPU memory or both. The default 4096-token context and temperature zero remain the same across runs. Reports contain private fixture text and raw model diagnostics; keep them local. Exit 2 means blocked or incomplete, and automated fixture checks still require independent human semantic adjudication. Do not infer general accuracy or superior quality from one result. Compare event precision/recall, owner and deadline accuracy, acceptance errors, evidence correctness, generation reliability, elapsed time and observed resource use. After comparison, remove or set the environment variables for the desired production profile; no model change is made automatically.
