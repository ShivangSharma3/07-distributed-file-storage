# Parcel · Distributed file storage

A FastAPI gateway splits local uploads into 1 MiB chunks, stores two copies on separate HTTP nodes and reconstructs each download from verified data. The browser dashboard supports drag and drop, upload resumption, version history, expiring links and repair.

## Run locally

Use Python 3.11+ from the repository root.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python run.py
```

Open [Parcel](http://127.0.0.1:8006/ui/) or [Swagger UI](http://127.0.0.1:8006/docs). The launcher starts the gateway on 8006 and three nodes on 8201–8203. Ctrl+C stops them. The data directory survives restarts. Use a consistent browser profile and host name to keep your workspace cookie. Alternatively run `docker compose up --build` for four containers with separate named volumes.

## Try the storage behaviors

- Upload a sample file up to 256 MiB. Reselecting the same file after a completed upload creates another version and reuses existing chunks.
- Pause a large upload, then choose the same file again. The gateway matches the filename, size and ordered hashes and returns the missing indexes.
- Pause one storage node and download a saved version. Verify & repair checks all available replicas and restores a second copy when possible. Resume the node afterward.
- Select Share and choose a lifetime. A link gives anyone who has it download access to one version until expiration. Localhost links work on this computer.
- Logical size includes all published versions. Unique chunks counts distinct bytes acknowledged for this workspace, including incomplete uploads. It excludes replica overhead.

## Architecture

```mermaid
flowchart LR
 Browser --> Gateway[FastAPI gateway]
 Gateway --> Catalog[(SQLite metadata)]
 Gateway --> A[Node 01]
 Gateway --> B[Node 02]
 Gateway --> C[Node 03]
```

| Path | Responsibility |
| --- | --- |
| core/main.py and run.py | ASGI entry point and process launcher |
| storage/api.py | Upload, verification, download, node controls and sharing |
| storage/catalog.py | Workspace metadata, manifests and version commits |
| storage/chunks.py | Chunk boundaries, checksum and manifest validation |
| storage/cluster.py | Placement, replica fallback and repair |
| storage/node.py | Atomic chunk writes and reads |
| frontend/ | HTML, CSS and JavaScript |
| tests/unit/ and tests/integration/ | Manifest validation, restart behavior and gateway tests |
| benchmarks/transfer.py | Two upload passes and byte-for-byte download verification |

## Verification

Run `python -m pytest -q`. With the lab running, execute `./.venv/bin/python -m benchmarks.transfer` in a second terminal. It writes five random chunks into a fresh workspace, downloads the file, repeats the upload and checks both downloads.

## Scope

This local lab uses unauthenticated node APIs and a workspace cookie. Node controls affect the entire instance. Use disposable sample files. Replicas share one physical computer, and SQLite is a single metadata authority. Clearing the cookie loses browser access. Storage has no automatic garbage collection. Download assembly uses temporary disk for files larger than 2 MiB. A successful upload records acknowledged writes. Use verification to check the current physical replicas.
