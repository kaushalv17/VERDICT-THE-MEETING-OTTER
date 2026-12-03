# Model manifest

## Whisper and CUDA runtime checkpoint, 2026-12-01

The user reports a successful actual local run of the existing `models/faster-whisper-small` with Faster-Whisper 1.2.1, CTranslate2 4.9.1, Python 3.11.9, CUDA `int8_float16`, English and beam size 3. On the supplied 6.625-second Zipformer test WAV, reported load was 1.39 seconds and inference 1.17 seconds (RTF about 0.177, 0% normalized WER for that one sample). This is user-executed evidence, not an integrated meeting benchmark or a general accuracy claim. Peak memory, long meetings and Indian-English accuracy remain unmeasured.

The user supplied CUDA 12 cuBLAS and cuDNN 9 DLLs in ignored `runtime/cuda12/`; the exact package builds, source archives, licenses and hashes have not been independently recorded. The Whisper model's exact revision, license and file hashes also remain unverified. Before redistributing any runtime or weights, establish their actual provenance and review NVIDIA's applicable redistribution terms and the model and dependency licenses; their presence here does not grant redistribution permission. No DLLs or weights should be committed. Faster-Whisper project and model references: https://github.com/SYSTRAN/faster-whisper and https://huggingface.co/Systran/faster-whisper-small.

Ollama lists `qwen3:1.7b`, ID `8f68893c685c`, size approximately 1.4 GB. User reports download and SHA-256 verification; independently verified installed tag and ID with Ollama 0.40.19, but full blob digest and license not yet independently recorded. No inference has been tested or run by this project.

## Streaming ASR candidate, inspected 2026-11-30

User downloaded the official sherpa-onnx English 2023-06-26 Zipformer archive from https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-streaming-zipformer-en-2023-06-26.tar.bz2. Upstream documentation: https://k2-fsa.github.io/sherpa/onnx/pretrained_models/online-transducer/zipformer-transducer-models.html. Bundled README declares `apache-2.0` and links the source model https://huggingface.co/Zengwei/icefall-asr-librispeech-streaming-zipformer-2023-05-17. A separate license text was not present in the extracted root; verify upstream distribution obligations before release.

Archive: 310,414,022 bytes; computed SHA-256 `639e25b578e9e997131402199419c13a941f8e4e198e2da1ce57dbf5cf401282`. Extracted directory, including both precisions and sample WAVs: 335,746,916 bytes. Computed hashes document the local files; they do not establish authenticity without independently published matching digests.

| File (suffix `epoch-99-avg-1-chunk-16-left-128`) | Bytes | SHA-256 |
|---|---:|---|
| encoder, INT8 | 70,108,816 | `5022b2eca5b19d1bc104fcf33e26bc32604b7df553cd2e1f62e31dc7b05e9c87` |
| encoder, float | 260,642,850 | `d1d74ba2fd9ce2186662cec93eab9f9c102d97a18e86dafdaf584776c961ab1d` |
| decoder, INT8 | 540,688 | `780c63ee94c7cfa314211172e5d09b406c0da2beab5c40ea2f54cc95670b76a5` |
| decoder, float | 2,093,080 | `85914f840b71110487ece7a30ebd0bd4b8fb5c2623215bba3aa5ab4c138fc591` |
| joiner, INT8 | 259,416 | `abd5e30f3f16fc510605c6029dba33f10e4386bd75c5bdc30cf94076864db10d` |
| joiner, float | 1,026,462 | `5fe99bb91ea035ab82765f65955b6a9cd2f8b7ebd320761e432d16e432dcaad9` |
| tokens.txt | 5,048 | `49e3c2646595fd907228b3c6787069658f67b17377c60aeb8619c4551b2316fb` |
| bpe.model | 244,865 | `c53433de083c4a6ad12d034550ef22de68cec62c4f58932a7b6b8b2f1e743fa5` |

Initial configuration uses INT8 encoder/joiner and float decoder, matching the upstream documented example; INT8 decoder exists but has not been validated with this runtime. Model compatibility, runtime memory and recognition quality are unmeasured. Bundled `test_wavs/0.wav` is 16 kHz mono PCM16, 106,000 samples, and has a supplied reference in `test_wavs/trans.txt`; this is external sample speech, not a team-recorded clip.
