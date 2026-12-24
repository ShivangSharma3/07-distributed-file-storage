"""Measure repeated uploads and verify multi-chunk downloads on localhost."""
import os
from time import perf_counter

import httpx

from storage.chunks import CHUNK, digest


def main():
    data = os.urandom(CHUNK * 4 + 137)
    parts = [data[i:i+CHUNK] for i in range(0, len(data), CHUNK)]
    manifest = {"name":"benchmark.bin", "size":len(data), "hashes":[digest(p) for p in parts]}
    with httpx.Client(base_url="http://127.0.0.1:8006", timeout=30, trust_env=False) as client:
        client.get("/api/session").raise_for_status()
        for n in (1, 2):
            start = perf_counter()
            upload = client.post("/api/uploads", json=manifest).raise_for_status().json()
            job = upload["id"]
            for i in upload["missing"]:
                client.put(f"/api/uploads/{job}/{i}", content=parts[i]).raise_for_status()
            client.post(f"/api/uploads/{job}/complete").raise_for_status()
            saved = perf_counter()
            result = client.get(f"/api/files/{job}/download").raise_for_status()
            if result.content != data:
                raise RuntimeError("Download mismatch")
            print(f"Pass {n}: {len(upload['missing'])} transferred, upload {saved-start:.3f}s, "
                  f"download {perf_counter()-saved:.3f}s, verified")


if __name__ == "__main__":
    main()
