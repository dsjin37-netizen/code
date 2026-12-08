"""오디오 QA: 통합 음량(LUFS)·트루 피크(dBTP), 오디오·영상 길이 차이."""

from __future__ import annotations

from pathlib import Path

from .. import ffmpeg as ff
from ..audio.essential_sound import measure_loudness
from ..schema.manifest import TimelineManifest
from . import QAReport


def check_audio(manifest: TimelineManifest, video: Path) -> QAReport:
    rep = QAReport(f"오디오 QA: {video.name}")
    a = manifest.audio
    qa = manifest.qa
    if not video.exists():
        rep.add("파일", "FAIL", f"출력 파일이 없습니다: {video}")
        return rep
    info = ff.probe(video)
    if not info.has_audio:
        rep.add("오디오 트랙", "FAIL", "오디오 트랙이 없습니다")
        return rep

    loud = measure_loudness(video)
    has_clips = bool(manifest.effective_audio_clips())
    if loud.integrated is None:
        status = "FAIL" if has_clips else "SKIP"
        rep.add("통합 음량", status, "무음이거나 너무 짧아 측정할 수 없습니다" + ("" if has_clips else " (오디오 클립 없음)"))
    else:
        diff = loud.integrated - a.target_lufs
        ok = abs(diff) <= qa.loudness_tolerance_lu
        rep.add("통합 음량", "PASS" if ok else "FAIL",
                f"{loud.integrated:.1f} LUFS (목표 {a.target_lufs:.1f} ± {qa.loudness_tolerance_lu})",
                loud.integrated, a.target_lufs)

    if loud.true_peak is None:
        rep.add("트루 피크", "SKIP" if not has_clips else "WARN", "측정값 없음")
    else:
        limit = a.true_peak_db + qa.true_peak_tolerance_db
        ok = loud.true_peak <= limit
        rep.add("트루 피크", "PASS" if ok else "FAIL",
                f"{loud.true_peak:.2f} dBTP (상한 {a.true_peak_db:.1f}, 허용 +{qa.true_peak_tolerance_db})",
                loud.true_peak, a.true_peak_db)

    # 오디오 스트림 길이(AAC 앞 패딩 때문에 수십 ms 차이는 정상)
    a_stream = next((s for s in info.streams if s.get("codec_type") == "audio"), {})
    v_stream = next((s for s in info.streams if s.get("codec_type") == "video"), {})
    try:
        ad, vd = float(a_stream.get("duration")), float(v_stream.get("duration"))
        ok = abs(ad - vd) <= 0.1
        rep.add("오디오·영상 길이", "PASS" if ok else "FAIL", f"오디오 {ad:.3f}s / 영상 {vd:.3f}s", ad, vd)
    except (TypeError, ValueError):
        rep.add("오디오·영상 길이", "WARN", "스트림 길이를 읽지 못했습니다")
    return rep
