"""명령줄 도구: videogen render | export-xml | verify | cache-stats | validate

종료 코드: 0 성공(QA PASS), 1 QA FAIL, 2 입력·실행 오류.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Optional

import typer
from pydantic import ValidationError

from . import __version__
from . import ffmpeg as ff
from .audio.essential_sound import load_presets, reusable_match_gains
from .cache.scene_cache import FingerprintStore, cache_summary, clear_cache
from .export.fcp7_xml import export_fcp7_xml
from .pipeline import RenderOptions, output_paths, render as run_render, run_qa
from .schema.manifest import TimelineManifest, load_manifest
from .validators.qa_xml import check_xml

app = typer.Typer(
    help="VideoGen v2: 매니페스트(JSON) → 씬 캐시 렌더·역할별 오디오·글로벌 컬러 → MP4 + FCP7 XML + QA",
    no_args_is_help=True,
    add_completion=False,
)


def _out(text: str) -> None:
    typer.echo(text)


def _load(path: Path) -> TimelineManifest:
    try:
        return load_manifest(path)
    except FileNotFoundError:
        _out(f"오류: 매니페스트가 없습니다: {path}")
        raise typer.Exit(2)
    except json.JSONDecodeError as exc:
        _out(f"오류: JSON 문법 오류 ({path}:{exc.lineno}:{exc.colno}) {exc.msg}")
        raise typer.Exit(2)
    except ValidationError as exc:
        _out(f"오류: 매니페스트 검증 실패 ({exc.error_count()}건)")
        for err in exc.errors():
            loc = ".".join(str(x) for x in err["loc"]) or "(전체)"
            _out(f"  - {loc}: {err['msg'].removeprefix('Value error, ')}")
        raise typer.Exit(2)


def _guard(fn):
    """실행 오류를 한국어 한 줄로 보여 주고 종료 코드 2로 끝낸다."""
    try:
        return fn()
    except typer.Exit:
        raise
    except (ff.FFmpegError, FileNotFoundError, ValueError) as exc:
        _out(f"오류: {exc}")
        raise typer.Exit(2)


@app.command()
def render(
    manifest: Path = typer.Argument(..., help="매니페스트 JSON"),
    encoder: str = typer.Option("auto", help="auto | nvenc | x264 (auto: NVENC 시험 인코딩 성공 시 NVENC, 아니면 libx264)"),
    quality: int = typer.Option(17, min=0, max=51, help="x264 CRF / NVENC CQ. 낮을수록 고화질"),
    preset: Optional[str] = typer.Option(None, help="인코더 프리셋(x264: medium 기본, NVENC: p5 기본)"),
    no_cache: bool = typer.Option(False, "--no-cache", help="캐시를 읽지 않고 모두 다시 렌더(결과는 캐시에 저장)"),
    no_xml: bool = typer.Option(False, "--no-xml", help="FCP7 XML을 만들지 않음"),
    no_qa: bool = typer.Option(False, "--no-qa", help="QA를 건너뜀"),
    output: Optional[Path] = typer.Option(None, "-o", "--output", help="출력 MP4 (기본: 매니페스트의 project.output)"),
) -> None:
    """MP4를 렌더하고 FCP7 XML·QA 보고서를 만든다."""
    m = _load(manifest)
    opts = RenderOptions(encoder=encoder, quality=quality, preset=preset, use_cache=not no_cache,
                         export_xml=not no_xml, run_qa=not no_qa, output=output)
    result = _guard(lambda: run_render(m, opts, log=_out))
    if result.qa is not None and not result.qa.passed:
        raise typer.Exit(1)


@app.command("export-xml")
def export_xml(
    manifest: Path = typer.Argument(..., help="매니페스트 JSON"),
    output: Optional[Path] = typer.Option(None, "-o", "--output", help="XML 경로 (기본: 출력 MP4와 같은 이름 .xml)"),
    no_file_check: bool = typer.Option(False, "--no-file-check", help="pathurl이 가리키는 파일 존재 검사를 건너뜀"),
) -> None:
    """렌더 없이 FCP7 XML만 만든다. 렌더 보고서가 있으면 그때 구한 클립 음량(Audio Levels)을 쓴다."""
    m = _load(manifest)
    paths = output_paths(m)
    xml_path = Path(output).resolve() if output else paths["xml"]
    gains: dict[str, float] | None = None
    if paths["report"].exists():
        rep = json.loads(paths["report"].read_text(encoding="utf-8"))
        presets = _guard(lambda: load_presets(m.resolve(m.audio.presets) if m.audio.presets else None))
        store = FingerprintStore(m.cache_root / "fingerprints.json")
        match, stale = _guard(
            lambda: reusable_match_gains(m, presets, store, rep.get("audio", {}).get("clips", [])))
        store.save()
        gains = {c.id: match.get(c.id, 0.0) + c.gain_db for c in m.effective_audio_clips()}
        _out(f"렌더 보고서의 음량 맞춤 이득에 지금 gain_db를 더해 씁니다: {paths['report'].name}")
        if stale:
            _out(f"  경고: 렌더 뒤에 바뀐 클립은 gain_db만 넣었습니다. 음량을 맞추려면 다시 렌더하세요: {', '.join(stale)}")
    else:
        _out("렌더 보고서가 없어 gain_db만 Audio Levels에 넣습니다(음량 맞춤 이득은 render 뒤에 들어감)")
    warnings = _guard(lambda: export_fcp7_xml(m, xml_path, gains))
    _out(f"→ {xml_path}")
    for w in warnings:
        _out(f"  경고: {w}")
    qa = check_xml(m, xml_path, check_files=not no_file_check)
    for line in qa.lines():
        _out(line)
    if not qa.passed:
        raise typer.Exit(1)


@app.command()
def verify(
    manifest: Path = typer.Argument(..., help="매니페스트 JSON"),
    video: Optional[Path] = typer.Option(None, help="검사할 MP4 (기본: project.output)"),
    xml: Optional[Path] = typer.Option(None, help="함께 검사할 XML (기본: 있으면 출력과 같은 이름 .xml)"),
    json_out: bool = typer.Option(False, "--json", help="결과를 JSON으로 출력"),
) -> None:
    """렌더 결과를 검사한다: 프레임 수·해상도·fps·검은 화면·LUFS·트루 피크·XML 구조."""
    m = _load(manifest)
    paths = output_paths(m)
    v = Path(video).resolve() if video else paths["video"]
    x = Path(xml).resolve() if xml else (paths["xml"] if paths["xml"].exists() else None)
    qa = _guard(lambda: run_qa(m, v, x))
    if json_out:
        _out(json.dumps(qa.as_dict(), ensure_ascii=False, indent=2))
    else:
        for line in qa.lines():
            _out(line)
    if not qa.passed:
        raise typer.Exit(1)


@app.command("cache-stats")
def cache_stats(
    manifest: Path = typer.Argument(..., help="매니페스트 JSON (캐시 위치를 찾는 데 씀)"),
    clear: bool = typer.Option(False, "--clear", help="캐시를 비운다"),
    json_out: bool = typer.Option(False, "--json", help="JSON으로 출력"),
) -> None:
    """씬·오디오 캐시 항목 수·용량과 마지막 렌더의 HIT/MISS를 보여 준다."""
    m = _load(manifest)
    root = m.cache_root
    if clear:
        n = clear_cache(root)
        _out(f"캐시를 비웠습니다: {root} ({n}개 파일)")
        return
    s = cache_summary(root)
    if json_out:
        _out(json.dumps(s, ensure_ascii=False, indent=2))
        return
    _out(f"캐시: {root}")
    for kind, label in (("scenes", "씬"), ("audio", "오디오")):
        k = s["kinds"][kind]
        _out(f"  {label}: {k['entries']}개, {k['bytes'] / 1e6:.1f} MB")
    last = s.get("last_run")
    if last:
        _out(f"마지막 렌더 ({last['time']}):")
        for kind, label in (("scene", "씬"), ("audio", "오디오")):
            d = last[kind]
            _out(f"  {label}: HIT {d['hits']} / MISS {d['misses']}")
            for it in d["items"]:
                _out(f"    {it['status']:<4} {it['id']}")


@app.command()
def validate(manifest: Path = typer.Argument(..., help="매니페스트 JSON")) -> None:
    """매니페스트 검증만 한다(스키마·타임라인 규칙·파일 존재). 렌더하지 않는다."""
    m = _load(manifest)
    missing = []
    files = [sc.source for sc in m.scenes] + [ov.source for sc in m.scenes for ov in sc.baked_overlays]
    files += [c.source for c in m.audio_clips] + [ov.source for ov in m.overlays]
    if m.color.lut:
        files.append(m.color.lut)
    if m.audio.presets:
        files.append(m.audio.presets)
    for f in files:
        if not m.resolve(f).exists():
            missing.append(f)
    if missing:
        _out("오류: 없는 파일 " + ", ".join(sorted(set(missing))))
        raise typer.Exit(2)
    _out(f"OK: 씬 {len(m.scenes)}개, 오디오 클립 {len(m.effective_audio_clips())}개, 오버레이 {len(m.overlays)}개, "
         f"{m.total_duration:.3f}s ({m.total_frames}프레임)")


@app.callback(invoke_without_command=True)
def _main(version: bool = typer.Option(False, "--version", help="버전 출력")) -> None:
    if version:
        _out(f"videogen {__version__}")
        raise typer.Exit(0)


def main() -> None:  # pragma: no cover
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # Windows 콘솔에서 한글 깨짐 방지
    except (AttributeError, OSError):
        pass
    app()


if __name__ == "__main__":  # pragma: no cover
    main()
