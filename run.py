"""Launch the file gateway and three independent local node processes."""
import os
import subprocess
import sys

import uvicorn

if __name__ == "__main__":
    nodes = []
    try:
        for i in range(3):
            nodes.append(subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "storage.node:app", "--port", str(8201+i),
                 "--no-access-log", "--log-level", "warning"],
                env={**os.environ, "NODE_DIR": f"data/node-{i+1}"}
            ))
        uvicorn.run("core.main:app", port=8006, access_log=False)
    finally:
        for node in nodes:
            node.terminate()
        for node in nodes:
            node.wait()
