"""The speech server answers each sentence group with its own MP3 file, each with its own Xing/Info
header that declares only its own part. A Xing/Info header starts with its tag, then its flags, so
the frame-count field is only present when the encoder marks it. Walking the physical frame headers
and reading the fields as the encoder wrote them shows the truth; merge keeps every frame byte, lets
one surviving header declare the whole result and rejects parts with different sample rates."""
BR = [None, 32, 40, 48, 56, 64, 72, 80, 96, 112, 128, 160, 192, 224, 256, None]
# The header version bits are read as stored in the frame header: 3 is MPEG1, 2 is MPEG2,
# 1 is MPEG2.5, and 0 is a reserved/invalid version.
SR_BY_VERSION = {
    3: [44100, 48000, 32000],
    2: [22050, 24000, 16000],
    1: [11025, 12000, 8000],
}
SAMPLES_BY_VERSION = {3: 1152, 2: 576, 1: 576}
TAGS = (b"Xing", b"Info")
FRAME_FIELD = 1


def _frame_header(data: bytes, i: int):
    if i + 4 > len(data) or data[i] != 0xFF or (data[i + 1] & 0xE0) != 0xE0:
        return None
    version = (data[i + 1] >> 3) & 3
    if version not in SR_BY_VERSION:
        return None
    bidx, sidx = (data[i + 2] >> 4) & 15, (data[i + 2] >> 2) & 3
    if bidx in (0, 15) or sidx >= len(SR_BY_VERSION[version]):
        return None
    sample_rate = SR_BY_VERSION[version][sidx]
    samples = SAMPLES_BY_VERSION[version]
    size = samples * BR[bidx] // sample_rate
    return version, sample_rate, samples, max(size, 1)


def _physical_frame_headers(data: bytes) -> list[int]:
    heads, i = [], 0
    while i + 4 <= len(data):
        info = _frame_header(data, i)
        if info:
            heads.append(i)
            i += info[3]
        else:
            i += 1
    return heads


def _tag_positions(data: bytes) -> list[int]:
    return [i for i in range(len(data) - 3) if data[i:i + 4] in TAGS]


def _field_flags(data: bytes, tag: int) -> int:
    if tag + 8 > len(data):
        return 0
    return int.from_bytes(data[tag + 4:tag + 8], "big")


def _frame_fields(data: bytes, tags: list[int]) -> list[int]:
    fields = []
    for tag in tags:
        if _field_flags(data, tag) & FRAME_FIELD:
            if tag + 12 <= len(data):
                fields.append(int.from_bytes(data[tag + 8:tag + 12], "big"))
    return fields


def _first_tag_position(data: bytes) -> int:
    heads = _physical_frame_headers(data)
    if not heads:
        return 0
    info = _frame_header(data, heads[0])
    if not info:
        return heads[0] + 36
    version = info[0]
    return heads[0] + 4 + (32 if version == 3 else 9)


def analyze(data: bytes) -> dict:
    heads = _physical_frame_headers(data)
    tags = _tag_positions(data)
    first = _frame_header(data, heads[0]) if heads else None
    sample_rate = first[1] if first else None
    samples = first[2] if first else 0

    fields = _frame_fields(data, tags)
    declared = fields[0] if fields else 0
    frames = sum(fields) if fields else len(heads)

    return {
        "headers": tags,
        "frames": frames,
        "sample_rate": sample_rate,
        "declared_frames": declared,
        "declared_seconds": declared * samples / sample_rate if sample_rate else 0,
        "seconds_true": frames * samples / sample_rate if sample_rate else 0,
    }


def merge_parts(parts) -> list[bytes]:
    groups: list[list[bytes]] = []
    current_rate = None
    started = False
    for part in parts:
        rate = analyze(part).get("sample_rate")
        if not started:
            groups.append([part])
            current_rate = rate
            started = True
        elif rate == current_rate:
            groups[-1].append(part)
        else:
            groups.append([part])
            current_rate = rate
    return [merge(group) for group in groups]


def merge(parts) -> bytes:
    if not parts:
        return b""

    rates = {analyze(part).get("sample_rate") for part in parts}
    if len(rates) > 1:
        raise ValueError("merge: parts have different sample rates")

    raw = bytes(b"".join(parts))
    data = bytearray(raw)
    heads = _physical_frame_headers(raw)
    tags = _tag_positions(raw)
    if not heads:
        return bytes(data)

    first = tags[0] if tags else _first_tag_position(raw)
    if first + 16 > len(data):
        return bytes(data)

    fields = _frame_fields(raw, tags)
    # every extra header frame stays in the file as an ordinary (silent) frame and a player decodes it, so the
    # surviving header counts it too: a header that declares less than the file holds makes players cut the end
    frames = (sum(fields) + len(tags) - 1) if fields else len(heads)

    for tag in tags[1:]:
        data[tag:tag + 4] = b"\x00" * 4

    data[first:first + 4] = b"Xing"
    data[first + 4:first + 8] = b"\x00\x00\x00\x03"
    data[first + 8:first + 12] = frames.to_bytes(4, "big")
    data[first + 12:first + 16] = len(data).to_bytes(4, "big")
    return bytes(data)