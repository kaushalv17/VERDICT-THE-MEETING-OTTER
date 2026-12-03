# Offline speaker diarization

VERDICT includes a local Sherpa-ONNX offline diarization path. Live labels remain audio channels, not people. The provider processes each channel independently, creates anonymous speaker clusters, leaves overlapping or uncertain transcript lines unassigned, and preserves manual speaker labels. It creates a new immutable transcript revision and makes earlier intelligence stale. The current implementation is limited to ten minutes per channel and can be enabled for optional post-recording processing. If disabled or model files are missing, the pipeline records the skip and continues to intelligence. It has not been tested with real two-person audio or benchmarked on this machine.

The installed sherpa-onnx runtime has the required offline diarization API. Two optional model files are missing. The [Sherpa Python example](https://github.com/k2-fsa/sherpa-onnx/blob/master/python-api-examples/offline-speaker-diarization.py) documents this model combination. The [ONNX segmentation repository](https://huggingface.co/csukuangfj/sherpa-onnx-pyannote-segmentation-3-0/tree/main) lists `model.int8.onnx` as 1.54 MB and provides an MIT license; the original pyannote segmentation model is also MIT and its original distribution requests acceptance of its access conditions. The [embedding repository](https://huggingface.co/csukuangfj/speaker-embedding-models/tree/main) lists `3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx` as 39.6 MB. The [3D-Speaker project](https://github.com/modelscope/3D-Speaker) is Apache-2.0; verify the checkpoint and converted file terms before redistribution. Download sizes are repository-reported, not local measurements.

If you choose to install those files, from the project root in PowerShell:

```powershell
New-Item -ItemType Directory -Force -Path .\models\speaker-diarization | Out-Null
Invoke-WebRequest -Uri 'https://huggingface.co/csukuangfj/sherpa-onnx-pyannote-segmentation-3-0/resolve/main/model.int8.onnx' -OutFile .\models\speaker-diarization\model.int8.onnx
Invoke-WebRequest -Uri 'https://huggingface.co/csukuangfj/speaker-embedding-models/resolve/main/3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx' -OutFile .\models\speaker-diarization\3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx
```

Review the model provenance and licenses before downloading or redistributing. Use a stopped meeting with a transcript and choose Analyze speakers offline. The existing resource admission check applies; audio and existing transcript revisions remain intact if the analysis fails. Names are never inferred from voices. Correct individual segment labels in the transcript editor. A user can rename a label across the current transcript revision; that mapping is recorded for the meeting and is not assumed to identify a person across a later clustering run. An evaluated two-speaker test remains outstanding.
