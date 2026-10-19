"""Parsers the process-pool tests run INSIDE a worker (importable by a spawned process)."""
import os
import time

from shinrai_ingest.guards import GuardRejection
from shinrai_ingest.types import ParsedDocument, TextSegment


class Echo:
    def parse(self, data: bytes, filename: str) -> ParsedDocument:
        text = f"{filename}:{len(data)}:pid{os.getpid()}"
        return ParsedDocument(text=text, segments=[TextSegment("text", 0, 0, len(text))], source_kind="text", page_count=None)


class Boom:
    def parse(self, data: bytes, filename: str) -> ParsedDocument:
        if filename == "crash.bin":
            os._exit(139)  # what a segfault looks like to the parent: the process is simply gone
        if filename == "reject.bin":
            raise GuardRejection(422, "no", "いいえ")
        if filename == "bug.bin":
            raise ValueError("a plain bug")
        return Echo().parse(data, filename)


class Slow(Echo):
    def parse(self, data: bytes, filename: str) -> ParsedDocument:
        time.sleep(0.8)
        return super().parse(data, filename)


class Flaky(Echo):
    """Dies the FIRST time a document named flaky:<flagfile> arrives, then reads it fine (a crash that does not repeat)."""

    def parse(self, data: bytes, filename: str) -> ParsedDocument:
        if filename.startswith("flaky:"):
            flag = filename.split(":", 1)[1]
            if not os.path.exists(flag):
                open(flag, "w").close()
                os._exit(139)
        return super().parse(data, filename)


class Hang(Echo):
    def parse(self, data: bytes, filename: str) -> ParsedDocument:
        if filename == "hang.bin":
            time.sleep(600)
        return super().parse(data, filename)
