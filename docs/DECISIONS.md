# Architecture decisions

## ADR 001: local, low-memory architecture — planned
Use one loopback FastAPI origin serving a Vite/React/TypeScript build, SQLite WAL/FTS5 and local audio files. A supervised separate ASR worker isolates failures. Optional share process is independently scoped and read-only. No PyTorch runtime or mandatory cloud services. These are specified constraints, not performance findings.

## ADR 002: model choice — pending measurement
Start with one verified small sherpa-onnx streaming CPU model and real-time replay; try a small faster-whisper CPU fallback if unavailable or insufficient. Select from observed compatibility, memory, lag and quality; no model selected yet. Initial LLM candidate is a verified 1.5–2B quantized instruct model, sequentially tested under available memory. No inference while memory is insufficient.

## ADR 003: evidence semantics — binding
Immutable line revisions and exact quote offsets establish provenance only. Semantic and human reviews are separate. Ambiguous linkage requires review; ownership is not acceptance. Transcript changes invalidate affected evidence until revalidated.
