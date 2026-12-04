import asyncio
import hashlib

from .core import RemoteFile


class Demo:
    """Deterministic provider for correctness checks, not HTTP performance claims."""

    namespace = "synthetic:test-account"

    def __init__(self, count=30, delay=0.01):
        self.count = count
        self.delay = delay

    def content(self, index):
        return bytes([index % 256]) * (1024 if index % 3 else 1024 * 1024)

    async def discover(self, root):
        for index in range(self.count):
            data = self.content(index)
            yield RemoteFile(
                str(index),
                f"sample-{index}.bin",
                "1",
                size=len(data),
                md5=hashlib.md5(data, usedforsecurity=False).hexdigest(),
            )

    async def chunks(self, item):
        await asyncio.sleep(self.delay)
        data = self.content(int(item.id))
        for offset in range(0, len(data), 256 * 1024):
            yield data[offset : offset + 256 * 1024]

    async def current(self, item):
        return item
