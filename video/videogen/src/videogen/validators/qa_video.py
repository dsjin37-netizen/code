"""영상 QA: 길이·프레임 수·해상도·fps·픽셀 형식, 의도하지 않은 검은 화면."""

from __future__ import annotations

import re
from pathlib import Path

from .. import ffmpeg as ff
from ..schema.manifest import TimelineManifest
from . import QAReport

_RE_BLACK = re.compile(r"black_start:\s*([\d.]+)\s+black_end:\s*([\d.]+)\s+black_duration:\s*([\d.]+)")


def detect_black(path: Path, *, min_duration: float, pixel_threshold: float, picture_ratio: float = 0.98) -> list[tuple[float, float]]:
    proc = ff.ffmpeg(
        "-nostats", "-i", str(path), "-map", "0:v:0",
        "-vf", f"blackdetect=d={min_duration}:pic_th={picture_ratio}:pix_th={pixel_threshold}",
        "-an", "-f", "null", "-",
    )
    return [(float(a), float(b)) for a, b, _ in _RE_BLACK.findall(proc.stderr)]


def _covered(seg: tuple[float, float], allowed: list[tuple[float, float]], tol: float) -> bool:
    """seg가 allowed 구간들의 합집합 안에 (tol 여유로) 들어가는지."""
    start, end = seg
    cur = start
    for a, b in sorted(allowed):
        if a - tol <= cur <= b + tol:
            cur = max(cur, b)
        if cur >= end - tol:
            return True
    return cur >= end - tol


def check_video(manifest: TimelineManifest, video: Path) -> QAReport:
    rep = QAReport(f"영상 QA: {video.name}")
    p = manifest.project
    if not video.exists():
        rep.add("파일", "FAIL", f"출력 파일이 없습니다: {video}")
        return rep
    info = ff.probe(video, count_frames=True)
    if not info.has_video:
        rep.add("영상 트랙", "FAIL", "영상 트랙이 없습니다")
        return rep

    exp_frames = manifest.total_frames
    if info.video_frames == exp_frames:
        rep.add("프레임 수", "PASS", f"{info.video_frames}프레임", info.video_frames, exp_frames)
    else:
        rep.add("프레임 수", "FAIL", f"{info.video_frames}프레임 (기대 {exp_frames})", info.video_frames, exp_frames)

    frame = 1.0 / float(p.fps_fraction)
    exp_dur = manifest.total_duration
    if abs(info.duration_s - exp_dur) <= frame + 0.03:
        rep.add("길이", "PASS", f"{info.duration_s:.3f}s (기대 {exp_dur:.3f}s)", info.duration_s, exp_dur)
    else:
        rep.add("길이", "FAIL", f"{info.duration_s:.3f}s (기대 {exp_dur:.3f}s)", info.duration_s, exp_dur)

    res_ok = (info.width, info.height) == (p.width, p.height)
    rep.add("해상도", "PASS" if res_ok else "FAIL", f"{info.width}x{info.height}", f"{info.width}x{info.height}", f"{p.width}x{p.height}")
    fps_ok = info.fps is not None and abs(info.fps - float(p.fps_fraction)) < 0.01
    rep.add("fps", "PASS" if fps_ok else "FAIL", f"{info.fps:.3f}" if info.fps else "알 수 없음", info.fps, float(p.fps_fraction))
    pix_ok = info.pix_fmt == "yuv420p"
    rep.add("픽셀 형식", "PASS" if pix_ok else "FAIL", f"{info.pix_fmt} (yuv420p여야 플레이어·업로드 호환)", info.pix_fmt, "yuv420p")

    if info.has_audio:
        sr_ok = info.audio_rate == p.sample_rate
        rep.add("오디오 트랙", "PASS" if sr_ok else "FAIL", f"{info.audio_rate} Hz, {info.audio_channels}ch", info.audio_rate, p.sample_rate)
    else:
        rep.add("오디오 트랙", "FAIL", "오디오 트랙이 없습니다")

    qa = manifest.qa
    blacks = detect_black(video, min_duration=qa.black_min_duration, pixel_threshold=qa.black_pixel_threshold)
    allowed = manifest.allowed_black_ranges()
    bad = [b for b in blacks if not _covered(b, allowed, tol=2 * frame)]
    if bad:
        rep.add("검은 화면", "FAIL",
                "의도하지 않은 검은 구간: " + ", ".join(f"{a:.2f}–{b:.2f}s" for a, b in bad)
                + " (의도한 것이면 qa.allow_black에 적으세요)", bad, allowed)
    elif blacks:
        rep.add("검은 화면", "PASS", f"검은 구간 {len(blacks)}개 모두 허용 목록(페이드·allow_black) 안", blacks, allowed)
    else:
        rep.add("검은 화면", "PASS", f"{qa.black_min_duration}s 이상 검은 구간 없음", [], allowed)
    return rep
