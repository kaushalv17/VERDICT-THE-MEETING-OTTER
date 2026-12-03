"""Validation for protocol v1 audio frames.

Timestamps are capture timestamps, never network arrival times.
"""
from dataclasses import dataclass
import struct

HEADER = struct.Struct("<BII")
MAX_FRAME_SAMPLES = 3200  # 200 ms, at 16 kHz


@dataclass(frozen=True)
class Frame:
    channel: int
    sequence: int
    capture_ms: int
    pcm: bytes

    @classmethod
    def parse(cls, data: bytes) -> "Frame":
        if len(data) <= HEADER.size:
            raise ValueError("empty or truncated frame")
        channel, sequence, capture_ms = HEADER.unpack_from(data)
        pcm = data[HEADER.size:]
        if channel not in (0, 1):
            raise ValueError("unknown channel")
        if len(pcm) % 2 or len(pcm) > MAX_FRAME_SAMPLES * 2:
            raise ValueError("invalid PCM16 payload length")
        return cls(channel, sequence, capture_ms, pcm)
