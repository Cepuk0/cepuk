"""Quiet audio normalization: ffmpeg (loudnorm) when a ffmpeg binary is available, otherwise the original file.

normalize(path) returns the path of the normalized copy. When ffmpeg is not available, or when it fails,
it returns the original path unchanged — the caller must never fail because of normalization.
"""
from __future__ import annotations

import os
import shutil
import struct
import subprocess
from pathlib import Path

ENV_BINARY = "AGENT_CORE_FFMPEG"
DEFAULT_FFMPEG = "ffmpeg"
FILTER = "loudnorm"
SAMPLE_RATE = "16000"
TIMEOUT = 120
QUIET_INPUT_LEVEL = 0.002


def input_level(path: str) -> float | None:
    """Level of the recorded input: the RMS of its int16 samples, 0.0 silence to 1.0 full scale.

    Read from the real file: only a WAV with int16 PCM samples can be measured, anything else
    (an ogg/webm/opus stream, a missing file) gives None — no level, so no quiet judgement.
    """
    try:
        raw = Path(path).read_bytes()
    except Exception:  # noqa: BLE001  unreadable file: nothing can be measured
        return None
    if raw[:4] != b"RIFF" or raw[8:12] != b"WAVE":
        return None
    fmt_pos = raw.find(b"fmt ")
    data_pos = raw.find(b"data")
    if fmt_pos < 0 or data_pos < 0 or len(raw) < data_pos + 8:
        return None
    fmt_size = int.from_bytes(raw[fmt_pos + 4:fmt_pos + 8], "little")
    fmt = raw[fmt_pos + 8:fmt_pos + 8 + fmt_size]
    if len(fmt) < 16:
        return None
    audio_format, channels, _, _, _, bits = struct.unpack("<HHIIHH", fmt)
    if audio_format != 1 or bits != 16 or not channels:
        return None
    size = int.from_bytes(raw[data_pos + 4:data_pos + 8], "little")
    samples = raw[data_pos + 8:data_pos + 8 + size]
    count = len(samples) // 2
    if not count:
        return 0.0
    total = 0
    for i in range(count):
        sample = struct.unpack_from("<h", samples, i * 2)[0]
        total += sample * sample
    return (total / count) ** 0.5 / 32768.0


def ffmpeg_binary() -> str | None:
    """The ffmpeg binary to use: AGENT_CORE_FFMPEG (default "ffmpeg"), None when it is not available.

    The name is returned as it is set in the environment, so the command shows exactly what was asked for.
    """
    binary = os.environ.get(ENV_BINARY) or DEFAULT_FFMPEG
    if shutil.which(binary):
        return binary
    p = Path(binary)
    if p.is_file() and os.access(p, os.X_OK):
        return str(p)
    return None


def normalize(path: str) -> str:
    """Normalize quiet audio with the loudnorm filter; never fail — always returns a usable path.

    Input quieter than QUIET_INPUT_LEVEL is not amplified: loudnorm would turn the silence or the
    room noise into something at speech level, and the transcription server then invents words.
    Such a clip is returned as it was recorded.

    Returns the path of the normalized copy when ffmpeg is available and the run succeeds,
    otherwise the original path unchanged.
    """
    original = str(path)
    audio = Path(original)
    if not audio.is_file():
        return original
    level = input_level(original)
    if level is not None and level < QUIET_INPUT_LEVEL:
        return original
    binary = ffmpeg_binary()
    if not binary:
        return original

    out = audio.parent / f"{audio.stem}.normalized.wav"
    # 18.12 (owner's 70 s voice message lost): loudnorm resamples to 192 kHz by default, so a
    # minute of speech grew to 26 MB and hit the 25 MB transcription limit. Whisper listens at
    # 16 kHz mono anyway: the same words, ~12x smaller, long messages fit again.
    command = [binary, "-y", "-i", str(audio), "-af", FILTER, "-ar", SAMPLE_RATE, "-ac", "1", str(out)]
    try:
        result = subprocess.run(command, capture_output=True, timeout=TIMEOUT)
    except Exception:  # noqa: BLE001  missing binary, timeout, any OSError: keep the original file
        return original
    if result.returncode != 0:
        return original
    return str(out) if out.is_file() else original
