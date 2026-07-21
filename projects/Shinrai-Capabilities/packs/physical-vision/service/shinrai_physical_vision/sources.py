from __future__ import annotations

import hashlib
import os
import stat
import struct
from dataclasses import dataclass
from pathlib import Path

from .contracts import ContractError, SourceRef

MAX_SOURCE_BYTES = 16 * 1024 * 1024
MAX_TOTAL_BYTES = 64 * 1024 * 1024
MAX_PIXELS = 25_000_000


@dataclass(frozen=True)
class VerifiedSource:
    ref: SourceRef
    content: bytes
    width: int
    height: int


def _dimensions(content: bytes, media_type: str) -> tuple[int, int]:
    if media_type == "image/png":
        if len(content) < 24 or content[:8] != b"\x89PNG\r\n\x1a\n" or content[12:16] != b"IHDR":
            raise ContractError("invalid PNG")
        return struct.unpack(">II", content[16:24])
    if media_type == "image/jpeg":
        if len(content) < 4 or content[:2] != b"\xff\xd8":
            raise ContractError("invalid JPEG")
        pos = 2
        while pos + 4 <= len(content):
            if content[pos] != 0xFF:
                pos += 1
                continue
            marker = content[pos + 1]
            pos += 2
            if marker in {0xD8, 0xD9}:
                continue
            if pos + 2 > len(content):
                break
            length = int.from_bytes(content[pos:pos + 2], "big")
            if length < 2 or pos + length > len(content):
                break
            if marker in {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}:
                if length < 7:
                    break
                return int.from_bytes(content[pos + 3:pos + 5], "big"), int.from_bytes(content[pos + 5:pos + 7], "big")
            pos += length
        raise ContractError("JPEG dimensions are unavailable")
    if media_type == "image/webp":
        if len(content) < 30 or content[:4] != b"RIFF" or content[8:12] != b"WEBP":
            raise ContractError("invalid WebP")
        kind = content[12:16]
        if kind == b"VP8X":
            return 1 + int.from_bytes(content[24:27], "little"), 1 + int.from_bytes(content[27:30], "little")
        if kind == b"VP8L" and content[20] == 0x2F:
            bits = int.from_bytes(content[21:25], "little")
            return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
        if kind == b"VP8 " and len(content) >= 30 and content[23:26] == b"\x9d\x01\x2a":
            return int.from_bytes(content[26:28], "little") & 0x3FFF, int.from_bytes(content[28:30], "little") & 0x3FFF
        raise ContractError("unsupported WebP encoding")
    raise ContractError("media type is not admitted")


def verify_sources(root: Path, refs: tuple[SourceRef, ...]) -> tuple[VerifiedSource, ...]:
    root = root.resolve(strict=True)
    total = 0
    verified: list[VerifiedSource] = []
    for ref in refs:
        candidate = root.joinpath(*ref.path.split("/"))
        current = root
        for part in ref.path.split("/"):
            current = current / part
            if current.is_symlink():
                raise ContractError("symlinked sources are forbidden")
        resolved = candidate.resolve(strict=True)
        if not resolved.is_relative_to(root):
            raise ContractError("source escapes the product-local root")
        fd = os.open(resolved, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_SOURCE_BYTES:
                raise ContractError("source is not a bounded regular file")
            content = b""
            while len(content) <= MAX_SOURCE_BYTES:
                chunk = os.read(fd, min(1024 * 1024, MAX_SOURCE_BYTES + 1 - len(content)))
                if not chunk:
                    break
                content += chunk
            if len(content) != info.st_size:
                raise ContractError("source changed or exceeded its declared bound")
        finally:
            os.close(fd)
        actual = "sha256:" + hashlib.sha256(content).hexdigest()
        if actual != ref.sha256:
            raise ContractError("source digest mismatch")
        width, height = _dimensions(content, ref.media_type)
        if width <= 0 or height <= 0 or width * height > MAX_PIXELS:
            raise ContractError("source dimensions exceed the evaluation bound")
        total += len(content)
        if total > MAX_TOTAL_BYTES:
            raise ContractError("aggregate source bytes exceed the evaluation bound")
        verified.append(VerifiedSource(ref=ref, content=content, width=width, height=height))
    return tuple(verified)
