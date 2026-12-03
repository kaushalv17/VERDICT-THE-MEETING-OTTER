import sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from receipts.asr import SherpaStreaming


def test_missing_model_fails_before_inference(tmp_path):
    with pytest.raises(FileNotFoundError, match='tokens.txt'):
        SherpaStreaming(tmp_path)
