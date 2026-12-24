import asyncio

import httpx
from fastapi import HTTPException

from .chunks import digest


class Cluster:
    def __init__(self, client, urls):
        self.client = client
        self.urls = urls
        self.paused = set()

    async def request(self, index, method, path, body=None):
        if index in self.paused:
            return None
        try:
            response = await self.client.request(method, self.urls[index] + path, content=body)
            if response.is_success:
                return response.content
        except httpx.HTTPError:
            pass
        return None

    async def health(self):
        return await asyncio.gather(*(self.request(i, "GET", "/health") for i in range(3)))

    async def read(self, key, length, repair=False):
        start = int(key[:8], 16) % 3
        valid = []
        data = None
        for i in ((start + n) % 3 for n in range(3)):
            candidate = await self.request(i, "GET", "/chunks/" + key)
            if candidate is not None and len(candidate) == length and digest(candidate) == key:
                if not repair:
                    return candidate
                valid.append(i)
                data = candidate
        if data is None:
            raise HTTPException(503, "No verified copy available. Restore a node and retry.")
        if len(valid) < 2:
            await self.write(key, data, valid)
            return True
        return False

    async def write(self, key, body, existing=()):
        copies = len(existing)
        start = int(key[:8], 16) % 3
        for offset in range(3):
            i = (start + offset) % 3
            if i in existing:
                continue
            if await self.request(i, "PUT", "/chunks/" + key, body) is not None:
                copies += 1
                if copies == 2:
                    return
        raise HTTPException(503, "Two writable nodes are required. Resume a node and retry.")
