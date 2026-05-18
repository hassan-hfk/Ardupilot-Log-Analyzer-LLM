"""
core/parser.py
ArduPilot DataFlash binary (.bin) log parser.
Decodes FMT records then all subsequent typed data records.
"""

import struct
from collections import defaultdict

HEAD1 = 0xA3
HEAD2 = 0x95
FMT_TYPE = 128  # 0x80

# DataFlash format-char → struct format + optional scale
FORMAT_MAP = {
    'b': ('b',  None),
    'B': ('B',  None),
    'h': ('h',  None),
    'H': ('H',  None),
    'i': ('i',  None),
    'I': ('I',  None),
    'f': ('f',  None),
    'd': ('d',  None),
    'n': ('4s', None),
    'N': ('16s',None),
    'Z': ('64s',None),
    'c': ('h',  0.01),
    'C': ('H',  0.01),
    'e': ('i',  0.01),
    'E': ('I',  0.01),
    'L': ('i',  1e-7),
    'M': ('B',  None),
    'q': ('q',  None),
    'Q': ('Q',  None),
}
STRING_TYPES = {'n', 'N', 'Z'}


def _build_struct(fmt_str: str):
    parts = []
    for c in fmt_str:
        if c in FORMAT_MAP:
            parts.append(FORMAT_MAP[c][0])
    return '<' + ''.join(parts)


def _parse_fmt_record(data: bytes):
    """Parse a 86-byte FMT payload → (type_id, length, name, fmt_str, labels)"""
    if len(data) < 86:
        return None
    type_id = data[0]
    length  = data[1]
    name    = data[2:6].rstrip(b'\x00').decode('ascii', errors='replace').strip()
    fmt_str = data[6:22].rstrip(b'\x00').decode('ascii', errors='replace').strip()
    labels  = data[22:86].rstrip(b'\x00').decode('ascii', errors='replace').strip()
    return type_id, length, name, fmt_str, [l.strip() for l in labels.split(',')]


def parse(filepath: str, progress_cb=None):
    """
    Parse an ArduPilot DataFlash .bin file.

    Returns
    -------
    dict  { message_name : list[dict] }
        Each inner dict maps column label → value (scaled where applicable).
    """
    with open(filepath, 'rb') as fh:
        data = fh.read()

    n = len(data)
    formats = {}          # type_id → (name, fmt_str, labels, struct_str)
    records = defaultdict(list)

    i = 0
    parsed = 0
    report_every = max(1, n // 20)   # ~5 % increments for progress

    while i < n - 3:
        if progress_cb and (i % report_every == 0):
            progress_cb(int(i / n * 100))

        if data[i] != HEAD1 or data[i + 1] != HEAD2:
            i += 1
            continue

        msg_type = data[i + 2]

        # ── FMT definition ───────────────────────────────────────────────────
        if msg_type == FMT_TYPE:
            if i + 89 <= n:
                result = _parse_fmt_record(data[i + 3: i + 89])
                if result:
                    type_id, length, name, fmt_str, labels = result
                    try:
                        struct_str = _build_struct(fmt_str)
                        struct.calcsize(struct_str)          # validate
                        formats[type_id] = (name, fmt_str, labels, struct_str)
                    except struct.error:
                        pass
            i += 89
            continue

        # ── Data record ──────────────────────────────────────────────────────
        if msg_type not in formats:
            i += 1
            continue

        name, fmt_str, labels, struct_str = formats[msg_type]
        try:
            sz  = struct.calcsize(struct_str)
            end = i + 3 + sz
            if end > n:
                i += 1
                continue

            raw  = data[i + 3: end]
            vals = struct.unpack(struct_str, raw)

            row = {}
            for j, (fc, val) in enumerate(zip(fmt_str, vals)):
                if j >= len(labels):
                    break
                lbl = labels[j]
                if fc in STRING_TYPES:
                    val = val.rstrip(b'\x00').decode('ascii', errors='replace').strip()
                elif FORMAT_MAP[fc][1] is not None:
                    val = val * FORMAT_MAP[fc][1]
                row[lbl] = val

            records[name].append(row)
            parsed += 1
            i = end

        except Exception:
            i += 1

    if progress_cb:
        progress_cb(100)

    return dict(records)


def list_message_types(records: dict) -> list:
    """Return message types sorted by record count (descending)."""
    return sorted(records.keys(), key=lambda k: -len(records[k]))
