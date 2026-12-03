import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from receipts.store import FrameStore
from receipts import telemetry


def test_bounded_telemetry_uses_actual_samples_and_needs_coverage_for_p95(tmp_path):
    store=FrameStore(tmp_path/'telemetry.db');session=store.start('fixture',True)
    with store.db:
        for value in range(1,21): telemetry.record(store.db,session,'journal_ms',value)
    result=telemetry.aggregates(store.db)
    assert result['journal_ms']=={'count':20,'median':10.5,'p95':19,'max':20}
    assert result['whisper_decode_ms'] is None
    with pytest.raises(ValueError): telemetry.record(store.db,session,'journal_ms',float('nan'))
    with pytest.raises(ValueError): telemetry.record(store.db,session,'secret',1)
    with store.db: telemetry.record(store.db,session,'ack_round_trip_ms',15)
    assert telemetry.aggregates(store.db)['ack_round_trip_ms']['p95'] is None
    store.close()
