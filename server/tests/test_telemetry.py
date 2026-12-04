import math
import pytest
from server.receipts.store import FrameStore
from server.receipts import telemetry


def test_telemetry_is_scoped_to_recording_session(tmp_path):
    store = FrameStore(tmp_path / 'test.db')
    first = store.start('First', True)
    second = store.start('Second', True)
    with store.db:
        telemetry.record(store.db, first, 'whisper_decode_ms', 100)
        telemetry.record(store.db, second, 'whisper_decode_ms', 300)
        telemetry.record(store.db, second, 'browser_receive_to_paint_opportunity_ms', 12)
    assert telemetry.aggregates(store.db, first)['whisper_decode_ms']['median'] == 100
    assert telemetry.aggregates(store.db, first)['browser_receive_to_paint_opportunity_ms'] is None
    assert telemetry.aggregates(store.db, second)['whisper_decode_ms']['median'] == 300
    assert telemetry.aggregates(store.db)['whisper_decode_ms']['median'] == 200
    store.close()


@pytest.mark.parametrize('value', [float('nan'), float('inf'), -1, 600001, True])
def test_telemetry_rejects_invalid_values(tmp_path, value):
    store = FrameStore(tmp_path / 'test.db')
    session = store.start('Test', True)
    with pytest.raises(ValueError):
        telemetry.record(store.db, session, 'whisper_decode_ms', value)
    assert telemetry.aggregates(store.db, session)['whisper_decode_ms'] is None
    store.close()

