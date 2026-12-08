from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from generate_fixtures import generate  # noqa: E402

from videogen.pipeline import RenderOptions, render  # noqa: E402
from videogen.schema.manifest import load_manifest  # noqa: E402

if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:  # pragma: no cover
    pytest.skip("ffmpeg/ffprobe가 없어 테스트를 건너뜁니다", allow_module_level=True)

# 테스트는 화질보다 속도. 프리셋만 바꾸고 나머지 설정은 실제와 같다.
FAST = dict(encoder="x264", preset="veryfast")


@pytest.fixture(scope="session")
def project(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("videogen 프로젝트")  # 공백·한글 경로에서도 돌아야 한다
    return generate(root)


@pytest.fixture(scope="session")
def first_render(project):
    logs: list[str] = []
    manifest = load_manifest(project)
    result = render(manifest, RenderOptions(**FAST), log=logs.append)
    return manifest, result, logs


def write_variant(base: Path, name: str, mutate) -> Path:
    """기준 매니페스트를 고친 사본을 같은 폴더에 쓴다(캐시를 함께 쓰도록). 출력은 따로."""
    data = json.loads(base.read_text(encoding="utf-8"))
    data["project"]["output"] = f"output/{name}.mp4"
    mutate(data)
    path = base.parent / f"manifest_{name}.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path
