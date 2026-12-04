# Offline speaker diarization

VERDICT includes a local Sherpa-ONNX offline diarization path. Live labels remain audio channels, not people. The provider processes each channel independently, creates anonymous speaker clusters, leaves overlapping or uncertain transcript lines unassigned, and preserves manual speaker labels. It creates a new immutable transcript revision and makes earlier intelligence stale. The current implementation is limited to ten minutes per channel and can be enabled for optional post-recording processing. If disabled or model files are missing, the pipeline records the skip and continues to intelligence. It has not been tested with real two-person audio or benchmarked on this machine.

The installed sherpa-onnx runtime has the required offline diarization API. The two optional model files are present according to the 2026-12-03 readiness check; file presence does not establish admission, runtime compatibility or accuracy. The [Sherpa Python example](https://github.com/k2-fsa/sherpa-onnx/blob/master/python-api-examples/offline-speaker-diarization.py) documents this model combination. The [ONNX segmentation repository](https://huggingface.co/csukuangfj/sherpa-onnx-pyannote-segmentation-3-0/tree/main) lists `model.int8.onnx` as 1.54 MB and provides an MIT license; the original pyannote segmentation model is also MIT and its original distribution requests acceptance of its access conditions. The [embedding repository](https://huggingface.co/csukuangfj/speaker-embedding-models/tree/main) lists `3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx` as 39.6 MB. The [3D-Speaker project](https://github.com/modelscope/3D-Speaker) is Apache-2.0; verify the checkpoint and converted file terms before redistribution. Download sizes are repository-reported, not local measurements.

For a separate installation where these files are absent, the historical optional commands below are provided for reference. Do not redownload files that are already present:

```powershell
New-Item -ItemType Directory -Force -Path .\models\speaker-diarization | Out-Null
Invoke-WebRequest -Uri 'https://huggingface.co/csukuangfj/sherpa-onnx-pyannote-segmentation-3-0/resolve/main/model.int8.onnx' -OutFile .\models\speaker-diarization\model.int8.onnx
Invoke-WebRequest -Uri 'https://huggingface.co/csukuangfj/speaker-embedding-models/resolve/main/3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx' -OutFile .\models\speaker-diarization\3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx
```

Review the model provenance and licenses before downloading or redistributing. Use a stopped meeting with a transcript and choose Analyze speakers offline. The existing resource admission check applies; audio and existing transcript revisions remain intact if the analysis fails. Names are never inferred from voices. Correct individual segment labels in the transcript editor. A user can rename a label across the current transcript revision; that mapping is recorded for the meeting and is not assumed to identify a person across a later clustering run. An evaluated two-speaker test remains outstanding.

## Independent speaker annotation and scoring

For a consenting stopped meeting, manually annotate speech independently of the model. Use two JSON arrays: the reference and the provider turns. Each entry has a recording channel (0 microphone, 1 shared tab), integer times relative to the recording in milliseconds, and an arbitrary anonymous speaker ID. Never derive the reference from predicted speaker labels. Example reference structure:

```json
[{"channel":0,"start_ms":0,"end_ms":1200,"speaker":"A"},{"channel":0,"start_ms":1200,"end_ms":2200,"speaker":"B"}]
```

From the project root, after resource admission permits, run the provider against a local journal and stopped session. Replace the example placeholders with real local paths and session ID; outputs are sensitive and should remain in ignored `data/`:

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'server')
.\.venv311\Scripts\python.exe -m receipts.speaker_diarization .\data\receipts.db <session-id> .\models\speaker-diarization | Set-Content -Encoding UTF8 .\data\speaker-turns.json
.\.venv311\Scripts\python.exe bench\score_diarization.py .\data\speaker-reference.json .\data\speaker-turns.json
```

The scorer uses 10 ms bins and an optimal anonymous label mapping independently for each channel; reference overlap is excluded, no boundary collar is applied, and extra hypothesis speakers during reference speech are not separately penalized. It reports missed speech, false alarm and confusion in the included bins, not a standard DER or verified-person identity accuracy. Compare excluded overlap and uncertainty separately. A real two-person result is still required.
