"""Content-addressed chunks and validated upload manifests."""
import hashlib
from typing import Annotated

from pydantic import BaseModel, Field, model_validator

CHUNK = 1024 * 1024
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Manifest(BaseModel):
    name: str = Field(min_length=1, max_length=180, pattern=r"^[^/\\\x00-\x1f]+$")
    size: int = Field(ge=0, le=256 * CHUNK)
    hashes: list[Digest] = Field(max_length=256)

    @model_validator(mode="after")
    def validate_parts(self):
        if len(self.hashes) != (self.size + CHUNK - 1) // CHUNK:
            raise ValueError("Unexpected chunk count")
        return self

    def length(self, index):
        return min(CHUNK, self.size - index * CHUNK)
