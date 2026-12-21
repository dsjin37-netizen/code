"""씬 해시 캐시 (Premiere의 렌더 미리보기 파일과 같은 역할).

씬을 그리는 데 영향을 주는 값만 모아 SHA-256 키를 만든다. 키가 같으면 다시 렌더하지 않는다.

키에 들어가는 것: 원본 파일 내용 해시, in·길이(프레임), 씬 보정값, 페이드, baked overlay(파일 해시 포함),
출력 해상도·fps, 인코더 설정, ffmpeg 버전, 렌더 방식 버전(RECIPE).
키에 들어가지 않는 것: 씬 id·label·타임라인 위치. 씬 순서를 바꾸거나 이름을 바꿔도 다시 렌더하지 않는다.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from .. import ffmpeg as ff


def canonical_json(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def hash_payload(payload: Any) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


@lru_cache(maxsize=None)
def ffmpeg_version() -> str:
    out = ff.ffmpeg("-version").stdout.splitlines()
    return out[0].strip() if out else "unknown"


class FingerprintStore:
    """파일 내용 해시를 (경로, 크기, 수정 시각)으로 기억해 큰 파일을 매번 다시 읽지 않는다."""

    def __init__(self, path: Path):
        self.path = path
        self._data: dict[str, dict] = {}
        self._dirty = False
        if path.exists():
            try:
                self._data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                self._data = {}

    def fingerprint(self, file: Path) -> str:
        file = Path(file).resolve()
        if not file.exists():
            raise FileNotFoundError(f"파일이 없습니다: {file}")
        st = file.stat()
        key = str(file)
        rec = self._data.get(key)
        if rec and rec.get("size") == st.st_size and rec.get("mtime_ns") == st.st_mtime_ns:
            return rec["sha256"]
        h = hashlib.sha256()
        with file.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        digest = h.hexdigest()
        self._data[key] = {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "sha256": digest}
        self._dirty = True
        return digest

    def save(self) -> None:
        if self._dirty:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(canonical_json(self._data), encoding="utf-8")
            os.replace(tmp, self.path)
            self._dirty = False


@dataclass
class CacheEvent:
    kind: str          # "scene" | "audio"
    item_id: str
    key: str
    hit: bool
    seconds: float = 0.0


@dataclass
class CacheReport:
    events: list[CacheEvent] = field(default_factory=list)

    def of(self, kind: str) -> list[CacheEvent]:
        return [e for e in self.events if e.kind == kind]

    def counts(self, kind: str) -> tuple[int, int]:
        ev = self.of(kind)
        hits = sum(1 for e in ev if e.hit)
        return hits, len(ev) - hits

    def as_dict(self) -> dict:
        out = {}
        for kind in ("scene", "audio"):
            hits, misses = self.counts(kind)
            out[kind] = {
                "hits": hits,
                "misses": misses,
                "items": [
                    {"id": e.item_id, "status": "HIT" if e.hit else "MISS", "key": e.key[:16], "seconds": round(e.seconds, 3)}
                    for e in self.of(kind)
                ],
            }
        return out


class ArtifactCache:
    """키 → 파일. 쓰기는 임시 파일에 한 뒤 os.replace로 바꿔 끼우므로 중간에 멈춰도 깨진 캐시가 남지 않는다."""

    def __init__(self, root: Path, kind: str, suffix: str):
        self.root = Path(root)
        self.kind = kind
        self.suffix = suffix
        self.dir = self.root / kind
        self.dir.mkdir(parents=True, exist_ok=True)

    def path_for(self, key: str) -> Path:
        return self.dir / f"{key}{self.suffix}"

    def meta_path(self, key: str) -> Path:
        return self.dir / f"{key}.json"

    def lookup(self, key: str) -> Path | None:
        p = self.path_for(key)
        if p.exists() and p.stat().st_size > 0 and self.meta_path(key).exists():
            os.utime(p)  # 최근 사용 시각 갱신(정리할 때 기준)
            return p
        return None

    def tmp_path(self, key: str) -> Path:
        return self.dir / f".{key}.{os.getpid()}.tmp{self.suffix}"

    def commit(self, key: str, tmp: Path, meta: dict) -> Path:
        final = self.path_for(key)
        meta = dict(meta, key=key, created=time.strftime("%Y-%m-%dT%H:%M:%S"))
        mtmp = self.meta_path(key).with_suffix(".json.tmp")
        mtmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, final)
        os.replace(mtmp, self.meta_path(key))
        return final

    def read_meta(self, key: str) -> dict:
        return json.loads(self.meta_path(key).read_text(encoding="utf-8"))

    def entries(self) -> list[dict]:
        out = []
        for meta in sorted(self.dir.glob("*.json")):
            if meta.name.endswith(".tmp"):
                continue
            key = meta.stem
            art = self.path_for(key)
            try:
                info = json.loads(meta.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                info = {}
            out.append(
                {
                    "key": key,
                    "file": art.name,
                    "bytes": art.stat().st_size if art.exists() else 0,
                    "last_used": time.strftime("%Y-%m-%d %H:%M", time.localtime(art.stat().st_mtime)) if art.exists() else "-",
                    "label": info.get("label", ""),
                }
            )
        return out

    def clear(self) -> int:
        n = 0
        for f in self.dir.iterdir():
            if f.is_file():
                f.unlink()
                n += 1
        return n


def cache_summary(root: Path) -> dict:
    root = Path(root)
    summary = {"root": str(root), "kinds": {}}
    for kind, suffix in (("scenes", ".mp4"), ("audio", ".wav")):
        d = root / kind
        if not d.exists():
            summary["kinds"][kind] = {"entries": 0, "bytes": 0, "items": []}
            continue
        cache = ArtifactCache(root, kind, suffix)
        items = cache.entries()
        summary["kinds"][kind] = {"entries": len(items), "bytes": sum(i["bytes"] for i in items), "items": items}
    last = root / "last_run.json"
    if last.exists():
        summary["last_run"] = json.loads(last.read_text(encoding="utf-8"))
    return summary


def clear_cache(root: Path) -> int:
    """캐시가 만든 것만 지운다(cache_dir을 잘못 적어도 다른 파일은 건드리지 않음)."""
    root = Path(root)
    removed = 0
    for sub in ("scenes", "audio"):
        d = root / sub
        if d.is_dir():
            removed += sum(1 for f in d.iterdir() if f.is_file())
            shutil.rmtree(d)
    for name in ("fingerprints.json", "last_run.json"):
        f = root / name
        if f.is_file():
            f.unlink()
    return removed
