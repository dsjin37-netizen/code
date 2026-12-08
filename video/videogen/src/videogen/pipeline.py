"""렌더 파이프라인.

    매니페스트 ─┬─ 씬 렌더(해시 캐시) ── concat ── 글로벌 컬러 패스 ── 오버레이 합성 ─┐
                └─ 클립 준비(해시 캐시) ── 버스 믹스·덕킹 ── 마스터링 ───────────────┴─ MP4
                                                                              ├─ FCP7 XML
                                                                              └─ QA 보고서
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import __version__
from . import ffmpeg as ff
from .audio import essential_sound as es
from .cache.scene_cache import (
    ArtifactCache, CacheEvent, CacheReport, FingerprintStore, ffmpeg_version, hash_payload,
)
from .color import lumetri_pass as lp
from .export.fcp7_xml import export_fcp7_xml
from .schema.manifest import SceneSlot, TimelineManifest
from .validators import QAReport
from .validators.qa_audio import check_audio
from .validators.qa_video import check_video
from .validators.qa_xml import check_xml

SCENE_RECIPE = "scene-v1"

_MATRIX = {
    "bt709": "bt709", "smpte170m": "smpte170m", "bt470bg": "bt470", "bt2020nc": "bt2020",
    "bt2020c": "bt2020", "smpte240m": "smpte240m", "fcc": "fcc",
}

Log = Callable[[str], None]


def fps_arg(manifest: TimelineManifest) -> str:
    f = manifest.project.fps_fraction
    return f"{f.numerator}/{f.denominator}"


def track_timescale(manifest: TimelineManifest) -> int:
    """mp4 시간 단위. 30 → 30000(프레임당 1000), 29.97 → 30000(프레임당 1001). 모든 씬이 같아야 concat이 맞는다."""
    f = manifest.project.fps_fraction
    return f.numerator * (1000 if f.denominator == 1 else 1)


def output_paths(manifest: TimelineManifest, output: Path | None = None) -> dict[str, Path]:
    out = Path(output).resolve() if output else manifest.output_path
    return {
        "video": out,
        "xml": out.with_suffix(".xml"),
        "report": out.with_suffix(".report.json"),
        "qa": out.with_suffix(".qa.json"),
        "work": out.parent / f"{out.stem}_work",
    }


# ---------------------------------------------------------------------------
# 씬
# ---------------------------------------------------------------------------


def _input_matrix(info: ff.MediaInfo) -> str:
    if info.color_space in _MATRIX:
        return _MATRIX[info.color_space]
    # 태그가 없으면 HD 이상은 BT.709, SD는 BT.601로 본다(편집기들의 관례)
    return "bt709" if (info.height or 0) >= 720 else "smpte170m"


def scene_payload(manifest: TimelineManifest, slot: SceneSlot, encoder: ff.Encoder, fps: FingerprintStore) -> dict:
    sc = slot.scene
    p = manifest.project
    adj = sc.color_override
    return {
        "recipe": SCENE_RECIPE,
        "ffmpeg": ffmpeg_version(),
        "encoder": encoder.cache_id,
        "size": [p.width, p.height],
        "fps": fps_arg(manifest),
        "source": fps.fingerprint(manifest.resolve(sc.source)),
        "source_in": round(sc.source_in, 6),
        "frames": slot.frames,
        "color": None if adj is None or adj.is_identity() else adj.model_dump(),
        "fade": [round(sc.fade_in, 6), round(sc.fade_out, 6)],
        "baked": [
            dict(ov.model_dump(exclude={"id"}), source=fps.fingerprint(manifest.resolve(ov.source)))
            for ov in sc.baked_overlays
        ],
    }


def build_scene_command(manifest: TimelineManifest, slot: SceneSlot, encoder: ff.Encoder, out: Path) -> tuple[list[str], list[str]]:
    """씬 하나를 렌더하는 ffmpeg 인자와 경고 목록."""
    sc = slot.scene
    p = manifest.project
    W, H = p.width, p.height
    fps = fps_arg(manifest)
    src = manifest.resolve(sc.source)
    info = ff.probe(src)
    warnings: list[str] = []
    if not info.has_video:
        raise ff.FFmpegError(f"씬 {sc.id}: {src.name}에 영상 트랙이 없습니다")
    dur = p.seconds(slot.frames)
    image = lp.is_image(src)
    if not image:
        if sc.source_in >= info.duration_s:
            raise ValueError(f"씬 {sc.id}: source_in {sc.source_in}s가 원본 길이 {info.duration_s:.3f}s 이상입니다")
        avail = info.duration_s - sc.source_in
        if avail + 0.5 / float(p.fps_fraction) < dur:
            warnings.append(f"씬 {sc.id}: 원본이 {dur - avail:.3f}s 짧아 마지막 프레임을 늘렸습니다")

    args: list[str] = ["-y"]
    if image:
        args += ["-loop", "1", "-framerate", fps, "-t", f"{dur + 1.0:.6f}", "-i", str(src)]
    else:
        args += ["-ss", f"{sc.source_in:.6f}", "-t", f"{dur + 1.0:.6f}", "-i", str(src)]
    for ov in sc.baked_overlays:
        args += lp.overlay_input_args(ov, manifest.resolve(ov.source), fps)

    matrix = "" if image else f":in_color_matrix={_input_matrix(info)}"
    in_range = ":in_range=pc" if info.color_range == "pc" else ""
    base = [
        "setpts=PTS-STARTPTS",
        f"fps={fps}",
        f"scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos{matrix}{in_range}:out_color_matrix=bt709:out_range=tv",
        "format=yuv420p",
        f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=black",
        "setsar=1",
        f"tpad=stop_mode=clone:stop_duration={dur:.6f}",
    ]
    base += lp.adjust_filters(sc.color_override)
    parts = [f"[0:v]{','.join(base)}[s0]"]
    cur = "[s0]"
    for i, ov in enumerate(sc.baked_overlays, start=1):
        dst = f"[s{i}]"
        parts.append(lp.overlay_graph(ov, i, cur, dst, ov.start, fps))
        cur = dst
    tail = []
    if sc.fade_in > 0:
        tail.append(f"fade=t=in:st=0:d={sc.fade_in:.6f}")
    if sc.fade_out > 0:
        tail.append(f"fade=t=out:st={dur - sc.fade_out:.6f}:d={sc.fade_out:.6f}")
    tail.append("format=yuv420p")
    parts.append(f"{cur}{','.join(tail)}[vout]")

    args += [
        "-filter_complex", ";".join(parts), "-map", "[vout]", "-an",
        "-frames:v", str(slot.frames), "-fps_mode", "passthrough",
        *encoder.args,
        *lp.OUTPUT_TAGS,
        "-video_track_timescale", str(track_timescale(manifest)),
        "-fflags", "+bitexact", "-map_metadata", "-1",
        str(out),
    ]
    return args, warnings


def render_scenes(manifest: TimelineManifest, encoder: ff.Encoder, fps_store: FingerprintStore, cache: ArtifactCache,
                  report: CacheReport, *, use_cache: bool, log: Log) -> tuple[list[Path], list[str]]:
    paths: list[Path] = []
    warnings: list[str] = []
    for slot in manifest.scene_slots():
        sc = slot.scene
        key = hash_payload(scene_payload(manifest, slot, encoder, fps_store))
        t0 = time.monotonic()
        hit = cache.lookup(key) if use_cache else None
        if hit:
            path = hit
        else:
            tmp = cache.tmp_path(key)
            args, warns = build_scene_command(manifest, slot, encoder, tmp)
            warnings += warns
            try:
                ff.ffmpeg(*args)
            except Exception:
                tmp.unlink(missing_ok=True)
                raise
            got = ff.probe(tmp, count_frames=True).video_frames
            if got != slot.frames:
                tmp.unlink(missing_ok=True)
                raise ff.FFmpegError(f"씬 {sc.id}: {got}프레임이 나왔습니다(기대 {slot.frames})")
            path = cache.commit(key, tmp, {"label": f"scene:{sc.id}", "payload": scene_payload(manifest, slot, encoder, fps_store)})
        dt = time.monotonic() - t0
        report.events.append(CacheEvent("scene", sc.id, key, bool(hit), dt))
        log(f"  [{'HIT ' if hit else 'MISS'}] {sc.id:<14} {slot.frames:>5}프레임  {key[:12]}  {dt:5.1f}s")
        paths.append(path)
    return paths, warnings


def _concat_quote(path: Path) -> str:
    text = Path(path).resolve().as_posix()
    return "'" + text.replace("'", "'\\''") + "'"


# ---------------------------------------------------------------------------
# 렌더
# ---------------------------------------------------------------------------


@dataclass
class RenderOptions:
    encoder: str = "auto"
    quality: int = 17
    preset: str | None = None
    use_cache: bool = True
    export_xml: bool = True
    run_qa: bool = True
    output: Path | None = None


@dataclass
class RenderResult:
    output: Path
    cache: CacheReport
    master: es.MasterResult
    xml: Path | None
    qa: QAReport | None
    report_path: Path
    encoder: ff.Encoder
    warnings: list[str] = field(default_factory=list)
    clip_gains_db: dict[str, float] = field(default_factory=dict)


def render(manifest: TimelineManifest, opts: RenderOptions | None = None, log: Log = print) -> RenderResult:
    opts = opts or RenderOptions()
    t_start = time.monotonic()
    paths = output_paths(manifest, opts.output)
    out, work = paths["video"], paths["work"]
    out.parent.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    p = manifest.project

    encoder = ff.select_encoder(opts.encoder, quality=opts.quality, preset=opts.preset)
    log(f"VideoGen {__version__} · {p.name} · {p.width}x{p.height} {p.fps}fps · {manifest.total_duration:.2f}s "
        f"({manifest.total_frames}프레임) · 인코더 {encoder.name}")

    root = manifest.cache_root
    fps_store = FingerprintStore(root / "fingerprints.json")
    scene_cache = ArtifactCache(root, "scenes", ".mp4")
    audio_cache = ArtifactCache(root, "audio", ".wav")
    report = CacheReport()
    warnings: list[str] = []

    # 1. 씬
    log("1/5 씬 렌더 (해시 캐시)")
    scene_files, w = render_scenes(manifest, encoder, fps_store, scene_cache, report, use_cache=opts.use_cache, log=log)
    warnings += w

    # 2. 오디오
    log("2/5 오디오: 역할별 처리·음량 맞춤 → 버스·덕킹 → 마스터링")
    preset_path = manifest.resolve(manifest.audio.presets) if manifest.audio.presets else None
    presets = es.load_presets(preset_path)
    clips = es.prepare_clips(manifest, presets, fps_store, audio_cache, report, use_cache=opts.use_cache, log=log)
    fps_store.save()
    for pc in clips:
        warnings += pc.warnings
    mixed = es.mix(manifest, clips, work)
    master = es.master(
        mixed.premix, work / "master.wav", target_lufs=manifest.audio.target_lufs,
        true_peak_db=manifest.audio.true_peak_db, sample_rate=p.sample_rate,
    )
    hits, misses = report.counts("audio")
    log(f"  클립 {len(clips)}개 (캐시 HIT {hits} / MISS {misses}), 덕킹: {', '.join(mixed.ducked) or '없음'}")
    if master.integrated is not None:
        log(f"  마스터: {master.integrated:.1f} LUFS, {master.true_peak:.2f} dBTP (이득 {master.gain_db:+.2f} dB, 반복 {master.iterations}회)")
    else:
        log(f"  마스터: {master.note}")

    # 3. 글로벌 컬러 패스 + 오버레이 + 합치기
    log("3/5 글로벌 컬러 패스 → 오버레이 합성 → 인코딩")
    concat = work / "scenes.ffconcat"
    concat.write_text("ffconcat version 1.0\n" + "".join(f"file {_concat_quote(f)}\n" for f in scene_files), encoding="utf-8")
    fps = fps_arg(manifest)
    args: list[str] = ["-y", "-f", "concat", "-safe", "0", "-i", str(concat)]
    for ov in manifest.overlays:
        args += lp.overlay_input_args(ov, manifest.resolve(ov.source), fps)
    audio_idx = 1 + len(manifest.overlays)
    args += ["-i", str(master.path)]
    lut = manifest.resolve(manifest.color.lut) if manifest.color.lut else None
    if lut is not None and not lut.exists():
        raise FileNotFoundError(f"LUT 파일이 없습니다: {lut}")
    graph = [lp.global_grade_graph(manifest.color, lut, "[0:v]", "[g0]")]
    cur = "[g0]"
    for i, ov in enumerate(manifest.overlays, start=1):
        dst = f"[g{i}]"
        graph.append(lp.overlay_graph(ov, i, cur, dst, ov.start, fps))
        cur = dst
    graph.append(f"{cur}format=yuv420p[vout]")
    tmp_out = out.with_name(f".{out.stem}.{os.getpid()}.tmp{out.suffix}")
    args += [
        "-filter_complex", ";".join(graph),
        "-map", "[vout]", "-map", f"{audio_idx}:a",
        "-frames:v", str(manifest.total_frames), "-fps_mode", "passthrough",
        *encoder.args, *lp.OUTPUT_TAGS,
        "-video_track_timescale", str(track_timescale(manifest)),
        "-c:a", "aac", "-b:a", p.audio_bitrate, "-ar", str(p.sample_rate),
        "-movflags", "+faststart", "-fflags", "+bitexact", "-map_metadata", "-1",
        str(tmp_out),
    ]
    try:
        ff.ffmpeg(*args)
    except Exception:
        tmp_out.unlink(missing_ok=True)
        raise
    os.replace(tmp_out, out)
    log(f"  → {out}")

    # 4. XML
    gains = {pc.clip.id: round(pc.total_gain_db, 3) for pc in clips}
    xml_path = None
    if opts.export_xml:
        log("4/5 FCP7 XML 내보내기")
        xml_path = paths["xml"]
        warnings += export_fcp7_xml(manifest, xml_path, gains)
        log(f"  → {xml_path}")
    else:
        log("4/5 FCP7 XML 내보내기 (건너뜀)")

    # 5. QA
    qa = None
    if opts.run_qa:
        log("5/5 QA")
        qa = run_qa(manifest, out, xml_path)
        paths["qa"].write_text(json.dumps(qa.as_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        for line in qa.lines():
            log("  " + line)
    else:
        log("5/5 QA (건너뜀)")

    for wmsg in warnings:
        log(f"  경고: {wmsg}")

    elapsed = time.monotonic() - t_start
    rep = {
        "videogen": __version__,
        "project": p.name,
        "output": str(out),
        "encoder": encoder.name,
        "encoder_args": list(encoder.args),
        "frames": manifest.total_frames,
        "duration_s": round(manifest.total_duration, 6),
        "cache": report.as_dict(),
        "audio": {
            "clips": es.summarize_clips(clips),
            "ducked": mixed.ducked,
            "stems": {k: str(v) for k, v in mixed.stems.items()},
            "master": {
                "integrated_lufs": master.integrated,
                "true_peak_dbtp": master.true_peak,
                "gain_db": round(master.gain_db, 3),
                "ceiling_db": round(master.ceiling_db, 3),
                "iterations": master.iterations,
                "note": master.note,
            },
        },
        "xml": str(xml_path) if xml_path else None,
        "qa": qa.status if qa else None,
        "warnings": warnings,
        "elapsed_s": round(elapsed, 2),
    }
    paths["report"].write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    (root / "last_run.json").write_text(
        json.dumps({"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "project": p.name, **report.as_dict()}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    sh, sm = report.counts("scene")
    log(f"완료: {elapsed:.1f}s · 씬 캐시 HIT {sh} / MISS {sm} · QA {qa.status if qa else '-'}")
    return RenderResult(out, report, master, xml_path, qa, paths["report"], encoder, warnings, gains)


def run_qa(manifest: TimelineManifest, video: Path, xml: Path | None = None) -> QAReport:
    rep = QAReport(f"VideoGen QA: {manifest.project.name}")
    rep.extend(check_video(manifest, video))
    rep.extend(check_audio(manifest, video))
    if xml is not None and Path(xml).exists():
        rep.extend(check_xml(manifest, xml))
    return rep
