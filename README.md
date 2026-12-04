<div align="center">

# VERDICT

### Meetings end. Accountability shouldn't.

An AI-powered meeting assistant that turns conversations into decisions, responsibilities and searchable knowledge.

![Release](https://img.shields.io/badge/release-v1.0.0--rc.2-59663b?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.11-3776ab?style=flat-square&logo=python&logoColor=white)
![React](https://img.shields.io/badge/Frontend-React%20%2B%20TypeScript-3178c6?style=flat-square)
![Deepgram](https://img.shields.io/badge/ASR-Deepgram%20Nova--3-252820?style=flat-square)
![Qwen](https://img.shields.io/badge/AI-Local%20Qwen3-59663b?style=flat-square)

[Features](#features) · [Architecture](#architecture) · [Tech stack](#tech-stack) · [Getting started](#getting-started) · [Demo](#demo-workflow)

</div>

---

## Overview

Meetings are where teams make decisions, assign work and discuss important changes. But after a meeting ends, deadlines get forgotten, responsibilities become unclear and valuable context gets buried in long transcripts.

**VERDICT goes beyond meeting notes.** It captures authorized meeting audio, transcribes conversations in real time and turns them into reviewable decisions, action items and follow-ups. Participants can also access relevant meeting context from their own devices without interrupting the discussion.

The application uses a hybrid architecture: Deepgram handles online speech recognition, while audio storage and AI-powered meeting intelligence remain local. Offline speech recognition is also available when the required models are installed.

## Features

| Feature | What it does |
| --- | --- |
| **Live transcription** | Converts microphone and shared-tab audio into timestamped text using Deepgram Nova-3. |
| **Speaker management** | Separates anonymous speaker clusters and supports human-confirmed names in the latest local speaker upgrade. |
| **Smart meeting notes** | Generates reviewable summaries, decisions, responsibilities and open issues. |
| **Evidence Engine** | Connects extracted information to the original transcript and timestamps. |
| **Decision Ledger** | Maintains reviewed decisions and their history across meetings. |
| **Commitment Intelligence** | Tracks responsibilities, owners, deadlines and changes. |
| **Closure Audit** | Flags missing deadlines, unclear ownership and unresolved review items. |
| **Ask Verdict** | Retrieves relevant meeting excerpts in a private participant session. |
| **Late-attendee catch-up** | Provides access to authorized conversation from before a participant opened the assistant. |
| **Meeting library** | Stores previous meetings, transcript revisions and audio for later retrieval. |
| **Highlights and playback** | Marks important moments and allows users to revisit recorded audio. |
| **Read-only sharing** | Creates restricted, expiring and revocable links to meeting snapshots, with export options. |
| **Engineering Lab** | Displays actual processing measurements and model-run information. |

### What makes VERDICT different?

Consider this conversation:

> Rahul will complete the authentication API by Friday.
>
> We have agreed to move the deadline from Friday to Monday.
>
> Aman will handle database testing, but no deadline has been decided.

Instead of treating these as three unrelated action items, VERDICT is designed to produce the following reviewed state:

| Responsibility | Owner | Current deadline | Follow-up |
| --- | --- | --- | --- |
| Authentication API | Rahul | Monday | Previous deadline: Friday |
| Database testing | Aman | Not specified | Missing deadline flagged |

The original evidence remains available. Changes are preserved as history, and uncertain relationships require review. This is an illustrative target outcome, not guaranteed automatic extraction.

## Architecture

```mermaid
flowchart TD
    A[Microphone / Meeting tab] --> B[React + AudioWorklet]
    B -->|Binary WebSocket| C[FastAPI gateway]
    C --> D[(SQLite audio journal)]
    C --> E{Speech recognition}
    E --> F[Deepgram Nova-3]
    E --> G[Whisper / Zipformer]
    F --> H[Timestamped transcript]
    G --> H
    H --> I[Speaker management]
    H --> D
    I --> J[Local Qwen3 via Ollama]
    J --> K[Evidence validation and human review]
    K --> L[Decisions / Commitments / Closure Audit]
    L --> D
    D --> M[Participant companion]
    D --> N[Read-only sharing]
```

The diagram includes the latest local speaker-management upgrade. Deepgram and local speech engines are alternatives, not simultaneous requirements.

### How it works

1. **Capture:** Browser media APIs collect authorized microphone and meeting-tab audio.
2. **Stream:** AudioWorklet processes the signal into 16 kHz PCM16 frames and sends them over a WebSocket.
3. **Save:** FastAPI validates frames, writes them to SQLite and acknowledges committed audio.
4. **Transcribe:** Deepgram or an available local model returns live transcript updates.
5. **Understand:** Local Qwen3 proposes decisions, responsibilities and other structured information.
6. **Review:** Evidence validation and human approval help establish reliable operational records.
7. **Share:** Authorized participants retrieve meeting context or open read-only snapshots.

### Reliable audio recording

VERDICT uses a lightweight binary protocol with a 9-byte header containing the source channel, sequence number and capture timestamp. A typical 100 ms PCM16 audio payload is 3,200 bytes per mono source.

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as FastAPI
    participant D as SQLite
    participant S as Speech provider
    B->>A: Audio frame
    A->>D: Validate and persist
    D-->>A: Commit complete
    A-->>B: Acknowledgement
    A->>S: PCM audio
    S-->>A: Transcript result
    A-->>B: Live text update
```

Recording and speech recognition are separate paths. If recognition fails, already journaled audio remains available for playback and later refinement.

### Speaker identity

Deepgram diarization identifies anonymous voices. Actual names require an explicitly declared dedicated audio source or human-confirmed speaker mapping. The latest local upgrade includes a participant roster, persistent mappings, cluster merging and transcript-line corrections. It does not automatically recognize arbitrary people by voice.

## Tech stack

| Layer | Technology | Why we use it |
| --- | --- | --- |
| Frontend | React, TypeScript, Vite | Responsive UI and typed recording state |
| Backend | Python 3.11, FastAPI, Uvicorn | Async APIs and AI integration |
| Audio capture | Web Audio API, AudioWorklet | Controlled real-time audio processing |
| Communication | WebSocket, REST | Live audio streaming and management APIs |
| Online recognition | Deepgram Nova-3 | Cloud speech recognition with low local inference overhead |
| Offline recognition | Faster-Whisper, Sherpa-ONNX Zipformer | GPU and CPU alternatives without cloud ASR |
| AI intelligence | Ollama, Qwen3 1.7B / optional 4B | Local structured extraction |
| Database | SQLite WAL | Lightweight persistent storage without a separate database server |
| Testing | Pytest, Node.js tests | Backend and frontend regression coverage |

### Why hybrid AI?

VERDICT originally used fully local Zipformer and Faster-Whisper recognition. Real meeting tests revealed memory limitations and errors in technical terminology and names. Deepgram improved recognition in observed tests while freeing local resources for Qwen. The original offline engines remain available as alternatives. Cloud recognition requires internet access, authorization and available API credit.

## Getting started

The following commands are for Windows PowerShell. Install Python 3.11, Node.js/npm, Git and Ollama first. Use Chrome or Edge for recording. The quickest setup uses Deepgram and does not require local speech model weights or CUDA.

### 1. Clone and install

```powershell
git clone https://github.com/kaushalv17/VERDICT-THE-MEETING-OTTER.git
cd VERDICT-THE-MEETING-OTTER

py -3.11 -m venv .venv311
.\.venv311\Scripts\python.exe -m pip install -r requirements-bootstrap.txt

npm ci --prefix apps/frontend
npm run build --prefix apps/frontend -- --configLoader runner
```

### 2. Set up the local AI model

Start Ollama if it is not running, then execute:

```powershell
ollama pull qwen3:1.7b
ollama list
```

### 3. Configure Deepgram and start VERDICT

Create an API key at the [Deepgram console](https://console.deepgram.com/). Run the following in the project directory:

```powershell
$secret = Read-Host "Deepgram API key" -AsSecureString
$env:DEEPGRAM_API_KEY = [System.Net.NetworkCredential]::new("", $secret).Password
Remove-Variable secret

$env:VERDICT_NOTES_MODEL = 'qwen3:1.7b'
.\scripts\run.ps1
```

Open **http://127.0.0.1:8000** in your browser. Keep this terminal running. Never commit your API key.

### 4. Start the participant and sharing services

Open two additional PowerShell terminals in the repository. Run `ipconfig` to find your host's Wi-Fi IPv4 address. Replace the example IP below with your actual address.

```powershell
# Terminal 2 — Participant companion
.\scripts\companion.ps1 -LanAddress 192.168.1.42
```

```powershell
# Terminal 3 — Read-only sharing
.\scripts\share.ps1 -LanAddress 192.168.1.42
```

| Service | Address |
| --- | --- |
| Main workspace | `http://127.0.0.1:8000` |
| Participant companion | `http://<host-ip>:8766` |
| Read-only sharing | `http://<host-ip>:8765` |
| Ollama | `http://127.0.0.1:11434` |

For testing on the host only, omit `-LanAddress` from both scripts. Participants need a generated invitation or snapshot link, not just the service address. Use a trusted network that permits communication between devices.

Offline models are optional; see the [model inventory](models/MODELS.md). Fresh-machine setup has not yet been fully verified, and the dependency manifest is an environment snapshot.

## Demo workflow

1. Open VERDICT and select **New recording**.
2. Choose Deepgram Nova-3, enable microphone or shared-tab audio and authorize recording and cloud processing.
3. Start recording and observe the live transcript.
4. Enable the participant companion and create an individual invitation. Allow full-meeting access if catch-up is authorized.
5. Open the invitation on another device and ask a question about earlier discussion.
6. Stop and save the meeting. Inspect the generated summary, decisions and commitments.
7. Review the evidence, correct incorrect information and inspect Closure Audit findings.
8. Approve eligible information and generate a read-only sharing link.

For online meetings, join through the official meeting client and authorize tab capture. VERDICT currently supports attended participation, not autonomous bot joining. Headphones help reduce audio leakage between the microphone and shared tab.

## Project structure

```text
verdict/
├── apps/
│   ├── frontend/          # React workspace and landing page
│   ├── companion/         # Participant web interface
│   └── web/               # Browser audio and legacy capture
├── server/
│   ├── receipts/          # Backend services and AI pipeline
│   └── tests/             # Python tests
├── bench/                 # Evaluation and replay tools
├── scripts/               # Startup and validation commands
├── docs/                  # Technical documentation
├── models/                # Local model inventory
├── requirements-bootstrap.txt
└── README.md
```

Key backend modules:

| File | Responsibility |
| --- | --- |
| `app.py` | Main API and recording gateway |
| `deepgram_asr.py` | Cloud speech recognition |
| `store.py` | SQLite storage and revisions |
| `speaker_identity.py` | Speaker mappings (latest local upgrade) |
| `ollama_notes.py` | Local Qwen integration |
| `intelligence.py` | Structured meeting intelligence |
| `reconciliation.py` | Decision and responsibility relationships |
| `summaries.py` | Meeting summaries |
| `companion_core.py` | Participant access and contextual retrieval |
| `sharing.py` | Restricted snapshots |

## Engineering validation

| Milestone | Passing tests |
| --- | ---: |
| Published `v1.0.0-rc.2` (`0ed1d1d`) | **235** |
| Latest local speaker upgrade | **244** (226 Python + 18 JavaScript) |

Real-world tests demonstrated Deepgram streaming, audio persistence, local intelligence generation, host-browser sharing and Android companion access. The latest local speaker upgrade passed automated checks and the production build but still requires real-world acceptance.

Historical local benchmarks recorded a Whisper median decode time of 343 ms and journal P95 of 15 ms. These are component measurements, not end-to-end transcription latency guarantees.

Run the checks:

```powershell
.\scripts\check.ps1
npm run build --prefix apps/frontend -- --configLoader runner
.\scripts\acceptance.ps1
```

## Privacy and security

Audio and meeting records are stored locally. When Deepgram is selected, authorized audio is sent to its cloud API. API keys remain server-side. Participant access is meeting-scoped, and sharing links can expire or be revoked.

The current LAN demo uses unencrypted HTTP; use non-sensitive content on trusted networks. The host can access locally stored participant data. Evidence validation confirms source provenance, not the correctness of every AI interpretation.

Before public redistribution, review [repository privacy](docs/REPOSITORY_PRIVACY.md): previously tracked transcript-derived fixtures may remain in Git history. Never publish credentials, private recordings or active invitation tokens.

## Current status and roadmap

VERDICT is a release-candidate prototype. The published RC.2 checkpoint is stable, with a newer speaker-management milestone awaiting release and real-world testing.

Remaining work includes multi-speaker accuracy evaluation, fresh deadline-reconciliation testing, natural-language live Qwen answers, synthesized catch-up briefings, autonomous meeting participation, automatic cloud reconnection and HTTPS deployment. Current live Q&A uses extractive retrieval; speaker names are not biometric identity verification.

## Further documentation

- [System architecture](docs/ARCHITECTURE.md)
- [Demonstration guide](docs/DEMO_RUNBOOK.md)
- [Security](docs/SECURITY.md)
- [Acceptance tests](docs/FINAL_ACCEPTANCE.md)
- [Speaker diarization](docs/DIARIZATION.md)
- [Model comparison](docs/MODEL_COMPARISON.md)

---

<div align="center">

**VERDICT — From spoken context to accountable action.**

</div>
