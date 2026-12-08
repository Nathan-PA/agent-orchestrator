"""Cache em disco por hash de conteúdo."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def content_hash(payload: Any, namespace: str = "") -> str:
    """SHA-256 estável de um objeto serializável em JSON."""
    raw = json.dumps([namespace, payload], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class DiskCache:
    """Um arquivo JSON por chave, em subpastas pelos dois primeiros caracteres do hash."""

    def __init__(self, directory: Path | str) -> None:
        self.directory = Path(directory)

    def _path(self, key: str) -> Path:
        return self.directory / key[:2] / f"{key}.json"

    def get(self, key: str) -> dict[str, Any] | None:
        path = self._path(key)
        if not path.is_file():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None  # entrada corrompida vale como miss

    def put(self, key: str, value: dict[str, Any]) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
