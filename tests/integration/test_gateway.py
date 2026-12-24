import httpx
import pytest
from fastapi.testclient import TestClient

from storage.api import create_app
from storage.chunks import CHUNK, digest


@pytest.fixture
def lab(tmp_path):
    nodes = [{}, {}, {}]

    def handle(request):
        node = nodes[request.url.port - 8201]
        key = request.url.path.split("/")[-1]
        if request.method == "PUT":
            node[key] = request.content
            return httpx.Response(204)
        return httpx.Response(200, content=node[key]) if key in node else httpx.Response(404)

    with TestClient(create_app(tmp_path/"test.db", httpx.MockTransport(handle))) as client:
        client.get("/api/session")
        yield client, nodes


def begin(client, data):
    hashes = [digest(data[i:i+CHUNK]) for i in range(0, len(data), CHUNK)]
    return client.post("/api/uploads", json={"name":"a.txt","size":len(data),"hashes":hashes}).json()


def publish(client, data):
    job = begin(client, data)
    path = "/api/uploads/" + job["id"]
    for i in job["missing"]:
        assert client.put(f"{path}/{i}", content=data[i*CHUNK:(i+1)*CHUNK]).status_code == 204
    assert client.post(path+"/complete").status_code == 200
    return "/api/files/" + job["id"]


def test_interrupt(lab):
    c, _ = lab
    data = b"a"*CHUNK + b"b"
    upload = begin(c, data)
    path = "/api/uploads/" + upload["id"]
    assert c.put(path+"/0", content=data[:CHUNK]).status_code == 204
    assert c.post(path+"/complete").status_code == 409
    assert begin(c, data) == {"id": upload["id"], "missing":[1]}
    assert c.put(path+"/1", content=b"c").status_code == 422
    assert c.get(publish(c,data)+"/download").content == data


def test_version_dedup(lab):
    c, _ = lab
    first = publish(c,b"one")
    assert begin(c,b"one")["missing"] == []
    publish(c,b"one")
    latest = publish(c,b"two")
    assert c.get(first+"/download").content == b"one"
    assert c.get(latest+"/download").content == b"two"
    assert c.get("/api/files").json()["unique_bytes"] == 6
    assert c.post(latest.replace("files","uploads")+"/complete").json()["version"] == 3


def test_repair_and_corruption(lab):
    c, nodes = lab
    path = publish(c,b"data")
    copies = [n for n in nodes if n]
    assert len(copies) == 2
    copies[0][digest(b"data")] = b"oops"
    assert c.get(path+"/download").content == b"data"
    assert c.post(path+"/repair").json()["repaired"] == 1
    assert sum(n.get(digest(b"data")) == b"data" for n in nodes) == 2
    for node in nodes:
        node.clear()
    assert c.get(path+"/download").status_code == 503


def test_link_and_browser_scope(lab, monkeypatch):
    c, _ = lab
    path = publish(c,b"secret")
    share = c.post(path+"/share?seconds=1").json()["path"]
    c.cookies.clear()
    c.get("/api/session")
    assert c.get(path+"/download").status_code == 404
    assert c.get(share).content == b"secret"
    from types import SimpleNamespace
    monkeypatch.setattr("storage.api.time",SimpleNamespace(time=lambda: 9999999999))
    assert c.get(share).status_code == 404


def test_node_outage(lab):
    c, _ = lab
    path = publish(c,b"ok")
    for i in range(3):
        c.put(f"/api/nodes/{i}?paused=true")
        assert c.get(path+"/download").content == b"ok"
        c.put(f"/api/nodes/{i}?paused=false")
    for i in range(2):
        c.put(f"/api/nodes/{i}?paused=true")
    upload = begin(c,b"new")
    assert c.put("/api/uploads/"+upload["id"]+"/0",content=b"new").status_code == 503


def test_empty(lab):
    c, _ = lab
    assert c.get(publish(c,b"")+"/download").content == b""
