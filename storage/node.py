"""Run one process per storage directory."""
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse

from .chunks import CHUNK, Digest, digest

app = FastAPI(title="Storage node")
root = Path(os.environ.get("NODE_DIR", "data/node"))
root.mkdir(parents=True, exist_ok=True)


@app.get("/health")
def health():
    return {"ready": True}


@app.get("/chunks/{key}")
def read(key: Digest):
    path = root / key
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, media_type="application/octet-stream")


@app.put("/chunks/{key}")
async def write(key: Digest, request: Request):
    body = bytearray()
    async for part in request.stream():
        body.extend(part)
        if len(body) > CHUNK:
            raise HTTPException(413)
    if digest(body) != key:
        raise HTTPException(422, "Checksum mismatch")
    with NamedTemporaryFile(dir=root, delete=False) as temp:
        temp.write(body)
        temp.flush()
        os.fsync(temp.fileno())
    os.replace(temp.name, root / key)
    return Response(status_code=204)
