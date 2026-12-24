import pytest
from pydantic import ValidationError
from storage.catalog import Catalog
from storage.chunks import Manifest, digest


@pytest.mark.parametrize("name", ["../escape", "a/b", "bad\nname", ""])
def test_invalid_name(name):
    with pytest.raises(ValidationError):
        Manifest(name=name, size=0, hashes=[])


def test_missing_hash():
    with pytest.raises(ValidationError):
        Manifest(name="a", size=1, hashes=[])


def test_restart(tmp_path):
    path = tmp_path / "test.db"
    manifest = Manifest(name="one", size=1, hashes=[digest(b"x")])
    upload = Catalog(path).begin("owner", manifest)
    assert Catalog(path).begin("owner", manifest) == upload
