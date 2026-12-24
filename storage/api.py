import os
import secrets
import tempfile
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .catalog import Catalog
from .chunks import CHUNK, Manifest, digest
from .cluster import Cluster


def workspace(request: Request):
    cookie = request.cookies.get("vault")
    if not cookie:
        raise HTTPException(401, "Open the dashboard first")
    return digest(cookie.encode())


def create_app(path=None, transport=None):
    @asynccontextmanager
    async def lifespan(app):
        db_path = Path(path or os.getenv("CATALOG", "data/catalog.db"))
        db_path.parent.mkdir(parents=True, exist_ok=True)
        app.state.catalog = Catalog(db_path)
        urls = [os.getenv(f"NODE_{i}", f"http://127.0.0.1:{8201+i}") for i in range(3)]
        async with httpx.AsyncClient(timeout=3, transport=transport, trust_env=False) as client:
            app.state.cluster = Cluster(client, urls)
            yield

    app = FastAPI(title="Parcel · File storage", lifespan=lifespan)
    app.mount("/ui", StaticFiles(directory=Path(__file__).resolve().parents[1] / "frontend",
                                html=True), name="ui")

    @app.get("/", include_in_schema=False)
    def home():
        return RedirectResponse("/ui/")

    @app.get("/api/session")
    def session(request: Request, response: Response):
        if not request.cookies.get("vault"):
            response.set_cookie("vault", secrets.token_urlsafe(32), httponly=True,
                                samesite="strict", max_age=31536000)
        response.headers["Cache-Control"] = "no-store"
        return {"chunk_size": CHUNK}

    @app.get("/api/files")
    def listing(owner=Depends(workspace)):
        return app.state.catalog.listing(owner)

    @app.get("/api/nodes")
    async def nodes():
        cluster = app.state.cluster
        probes = await cluster.health()
        return [{"id": i, "paused": i in cluster.paused, "online": probe is not None}
                for i, probe in enumerate(probes)]

    @app.put("/api/nodes/{index}")
    def toggle(index: int, paused: bool, owner=Depends(workspace)):
        if index not in range(3):
            raise HTTPException(404)
        pool = app.state.cluster.paused
        (pool.add if paused else pool.discard)(index)
        return {"paused": paused}

    @app.post("/api/uploads")
    def start(manifest: Manifest, owner=Depends(workspace)):
        return app.state.catalog.begin(owner, manifest)

    @app.put("/api/uploads/{job}/{index}", status_code=204)
    async def part(job: str, index: int, request: Request, owner=Depends(workspace)):
        catalog = app.state.catalog
        m = catalog.file(owner, job, False)
        if not 0 <= index < len(m.hashes):
            raise HTTPException(404)
        body = bytearray()
        async for block in request.stream():
            body.extend(block)
            if len(body) > m.length(index):
                raise HTTPException(413)
        key = m.hashes[index]
        if len(body) != m.length(index) or digest(body) != key:
            raise HTTPException(422, "Chunk checksum or size mismatch")
        await app.state.cluster.write(key, bytes(body))
        with catalog.db() as db:
            db.execute("INSERT OR IGNORE INTO parts VALUES(?,?,?)", (owner, key, len(body)))
        return Response(status_code=204)

    @app.post("/api/uploads/{job}/complete")
    def complete(job: str, owner=Depends(workspace)):
        return app.state.catalog.commit(owner, job)

    @app.post("/api/files/{job}/repair")
    async def repair(job: str, owner=Depends(workspace)):
        m = app.state.catalog.file(owner, job)
        repaired = 0
        for i, key in enumerate(m.hashes):
            repaired += await app.state.cluster.read(key, m.length(i), repair=True)
        return {"repaired": repaired}

    async def download(m):
        stream = tempfile.SpooledTemporaryFile(max_size=2*CHUNK)
        try:
            for i, key in enumerate(m.hashes):
                stream.write(await app.state.cluster.read(key, m.length(i)))
            stream.seek(0)
        except BaseException:
            stream.close()
            raise

        def blocks():
            with stream:
                while block := stream.read(CHUNK):
                    yield block

        return StreamingResponse(blocks(), media_type="application/octet-stream", headers={
            "Content-Disposition": "attachment; filename*=UTF-8''" + quote(m.name, safe=""),
            "Content-Length": str(m.size), "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff"})

    @app.get("/api/files/{job}/download")
    async def fetch(job: str, owner=Depends(workspace)):
        return await download(app.state.catalog.file(owner, job))

    @app.post("/api/files/{job}/share")
    def share(job: str, seconds: int = Query(3600, ge=1, le=86400), owner=Depends(workspace)):
        catalog = app.state.catalog
        catalog.file(owner, job)
        token = secrets.token_urlsafe(32)
        with catalog.db() as db:
            db.execute("INSERT INTO shares VALUES(?,?,?)", (digest(token.encode()), job, int(time.time())+seconds))
        return {"path": "/s/" + token}

    @app.get("/s/{token}")
    async def shared(token: str):
        with app.state.catalog.db() as db:
            row = db.execute("""SELECT manifest FROM shares JOIN files ON shares.file=files.id
                                WHERE token=? AND expires>?""", (digest(token.encode()), int(time.time()))).fetchone()
        if not row:
            raise HTTPException(404, "Share missing or expired")
        return await download(Manifest.model_validate_json(row["manifest"]))

    return app
