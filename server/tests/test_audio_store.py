import struct
import tempfile
import unittest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from receipts.audio import Frame
from receipts.store import FrameStore


class AudioStoreTest(unittest.TestCase):
    def test_validation(self):
        self.assertEqual(Frame.parse(struct.pack('<BII', 0, 1, 100) + b'\x01\x00').sequence, 1)
        for raw in (b'', struct.pack('<BII', 2, 0, 0) + b'\0\0', struct.pack('<BII', 0, 0, 0) + b'x'):
            with self.assertRaises(ValueError):
                Frame.parse(raw)

    def test_persistence_replay_gap_and_stop(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'test.db'
            store = FrameStore(path)
            with self.assertRaises(ValueError):
                store.start('meeting', False)
            session = store.start('meeting', True)
            frame = Frame(0, 0, 0, b'\x01\x00')
            self.assertEqual(store.append(session, frame), 0)
            store.close()
            store = FrameStore(path)
            self.assertEqual(store.append(session, frame), 0)
            with self.assertRaises(ValueError):
                store.append(session, Frame(0, 0, 0, b'\x02\x00'))
            with self.assertRaises(ValueError):
                store.append(session, Frame(0, 2, 200, b'\0\0'))
            store.stop(session)
            with self.assertRaises(ValueError):
                store.append(session, Frame(0, 1, 100, b'\0\0'))
            store.close()


if __name__ == '__main__':
    unittest.main()
