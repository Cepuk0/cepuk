#!/usr/bin/env python3
"""Reads a text file the way it was written.

Programs of Windows still save lists in the old way of the country, cp1252 in Germany and cp1251 in Russia. Read as
UTF-8 the euro sign and the umlauts are broken, and a program that wants to read the file ends with an error."""
from __future__ import annotations

import codecs
import re
from typing import Tuple

_MARKS = ((codecs.BOM_UTF8, "utf-8-sig"), (codecs.BOM_UTF16_LE, "utf-16"), (codecs.BOM_UTF16_BE, "utf-16"))
_CYRILLIC_WORD = re.compile(rb"[\xc0-\xff\xa8\xb8]{3,}")  # letter after letter; umlauts stand alone between others


def decoded(data: bytes) -> Tuple[str, str]:
    """The text, and the name of the way it was written. `data` may be the beginning of a file and break off in a letter."""
    for mark, way in _MARKS:
        if data.startswith(mark):
            return codecs.getincrementaldecoder(way)("replace").decode(data), way
    try:
        return codecs.getincrementaldecoder("utf-8")().decode(data), "utf-8"
    except UnicodeDecodeError:
        pass
    if b"\0" in data:
        return data.decode("utf-8", "replace"), "utf-8"
    strange = len(re.findall(rb"[\xc0-\xff\xa8\xb8]", data))
    way = "cp1251" if strange and sum(map(len, _CYRILLIC_WORD.findall(data))) * 2 > strange else "cp1252"
    return data.decode(way, "replace"), way
