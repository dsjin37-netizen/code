"""역할별 오디오 처리(Premiere Essential Sound 구조를 옮긴 것).

1. 클립 준비: 역할(대화·음악·효과음·환경음) 프리셋 필터를 건 뒤 통합 음량을 재고,
   역할 목표 음량에 맞는 **정적 이득**을 구한다(클립마다 한 값. 동적 loudnorm은 쓰지 않는다).
2. 버스 믹스: 클립을 타임라인 위치에 놓고 역할별 버스로 합친다.
   음악·환경음 버스는 대화 버스를 사이드체인으로 받아 자동으로 줄어든다(덕킹).
3. 마스터링: 전체 음량을 재서 정적 이득을 주고, 4배 오버샘플 리미터로 트루 피크를 막는다.
   측정 → 보정을 최대 4번 반복해 목표 LUFS·dBTP에 맞춘다.
"""

from __future__ import annotations

import json
import re
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from .. import ffmpeg as ff
from ..cache.scene_cache import ArtifactCache, CacheEvent, CacheReport, FingerprintStore, ffmpeg_version, hash_payload
from ..schema.manifest import ROLES, AudioClipItem, TimelineManifest

AUDIO_RECIPE = "audio-v1"

# 프리셋 필터로 쓸 수 있는 ffmpeg 오디오 필터(파일을 읽거나 쓰는 필터는 받지 않는다)
ALLOWED_FILTERS = {
    "highpass", "lowpass", "equalizer", "bass", "treble", "acompressor", "afftdn", "anlmdn",
    "deesser", "agate", "adeclick", "volume", "alimiter",
}

DEFAULT_PRESETS: dict = {
    "dialogue": {
        "label": "대화",
        "target_lufs": -20.0,
        "max_gain_db": 20.0,
        "filters": [
            {"filter": "highpass", "f": 80},
            {"filter": "afftdn", "nr": 8, "nf": -50},
            {"filter": "equalizer", "f": 3000, "t": "q", "w": 1.0, "g": 2},
            {"filter": "acompressor", "threshold": 0.125, "ratio": 3, "attack": 10, "release": 150, "makeup": 1},
        ],
    },
    "music": {
        "label": "음악",
        "target_lufs": -26.0,
        "max_gain_db": 12.0,
        "filters": [{"filter": "highpass", "f": 30}],
    },
    "sfx": {
        "label": "효과음",
        "target_lufs": -22.0,
        "max_gain_db": 12.0,
        "filters": [],
    },
    "ambience": {
        "label": "환경음",
        "target_lufs": -34.0,
        "max_gain_db": 12.0,
        "filters": [{"filter": "highpass", "f": 60}, {"filter": "lowpass", "f": 12000}],
    },
}

SILENCE_RMS_DB = -60.0   # 이보다 조용하면 무음으로 보고 이득을 주지 않는다
MIN_GAIN_DB = -40.0


# ---------------------------------------------------------------------------
# 프리셋
# ---------------------------------------------------------------------------


def load_presets(path: Path | None) -> dict:
    """프리셋 JSON을 읽어 내장 기본값 위에 덮는다. 역할 4개가 모두 있어야 한다."""
    presets = json.loads(json.dumps(DEFAULT_PRESETS))
    if path is not None:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        for role, conf in data.items():
            if role.startswith("_"):
                continue
            if role not in ROLES:
                raise ValueError(f"프리셋 역할 이름이 잘못됐습니다: {role} (가능: {', '.join(ROLES)})")
            presets[role].update(conf)
    for role, conf in presets.items():
        for flt in conf.get("filters", []):
            name = flt.get("filter")
            if name not in ALLOWED_FILTERS:
                raise ValueError(f"프리셋 {role}: 허용하지 않는 필터 {name!r} (허용: {', '.join(sorted(ALLOWED_FILTERS))})")
        float(conf["target_lufs"])
    return presets


def filter_string(spec: dict) -> str:
    name = spec["filter"]
    opts = []
    for k, v in spec.items():
        if k == "filter":
            continue
        if not re.fullmatch(r"[a-z_0-9]+", k):
            raise ValueError(f"필터 {name}: 옵션 이름이 잘못됐습니다: {k!r}")
        if isinstance(v, bool):
            v = int(v)
        val = repr(v) if isinstance(v, float) else str(v)
        opts.append(f"{k}={ff.escape_ffmpeg_filter_value(val)}")
    return name + ("=" + ":".join(opts) if opts else "")


def chain_string(filters: Iterable[dict]) -> str:
    return ",".join(filter_string(f) for f in filters)


# ---------------------------------------------------------------------------
# 측정
# ---------------------------------------------------------------------------


@dataclass
class Loudness:
    integrated: float | None   # LUFS. 측정 불가(0.4초 미만·무음)면 None
    true_peak: float | None    # dBTP
    lra: float | None


_RE_I = re.compile(r"^\s*I:\s+(-?[\d.]+|-inf)\s+LUFS", re.M)
_RE_PEAK = re.compile(r"^\s*Peak:\s+(-?[\d.]+|-inf)\s+dBFS", re.M)
_RE_LRA = re.compile(r"^\s*LRA:\s+(-?[\d.]+)\s+LU", re.M)


def _num(text: str | None) -> float | None:
    if text is None or text == "-inf":
        return None
    return float(text)


def measure_loudness(path: Path, *, stream: str = "a:0") -> Loudness:
    """EBU R128 통합 음량·트루 피크(ebur128 필터)."""
    proc = ff.ffmpeg(
        "-nostats", "-i", str(path), "-map", f"0:{stream}",
        "-filter:a", "ebur128=peak=true:framelog=verbose", "-f", "null", "-",
    )
    text = proc.stderr
    idx = text.rfind("Summary:")
    summary = text[idx:] if idx >= 0 else text
    i = _num(m.group(1)) if (m := _RE_I.search(summary)) else None
    if i is not None and i <= -70.0:
        i = None
    tp = _num(m.group(1)) if (m := _RE_PEAK.search(summary)) else None
    lra = _num(m.group(1)) if (m := _RE_LRA.search(summary)) else None
    return Loudness(i, tp, lra)


def measure_rms(path: Path, *, start: float | None = None, duration: float | None = None) -> float | None:
    """전체(또는 구간) RMS(dBFS). 무음이면 None."""
    args = ["-nostats"]
    if start is not None:
        args += ["-ss", f"{start:.6f}"]
    if duration is not None:
        args += ["-t", f"{duration:.6f}"]
    args += ["-i", str(path), "-map", "0:a:0", "-af", "astats=measure_perchannel=none:measure_overall=RMS_level", "-f", "null", "-"]
    text = ff.ffmpeg(*args).stderr
    m = re.findall(r"RMS level dB:\s+(-?[\d.]+|-inf)", text)
    return _num(m[-1]) if m else None


# ---------------------------------------------------------------------------
# 1. 클립 준비
# ---------------------------------------------------------------------------


@dataclass
class PreparedClip:
    clip: AudioClipItem
    stem: Path
    key: str
    timeline_start: float
    duration: float
    samples: int
    measured_lufs: float | None
    match_gain_db: float
    cache_hit: bool
    warnings: list[str] = field(default_factory=list)

    @property
    def total_gain_db(self) -> float:
        return self.match_gain_db + self.clip.gain_db

    @property
    def timeline_end(self) -> float:
        return self.timeline_start + self.duration


def _match_gain(measured: float | None, rms: float | None, target: float, max_gain: float) -> float:
    level = measured if measured is not None else rms
    if level is None or (measured is None and rms is not None and rms < SILENCE_RMS_DB):
        return 0.0
    return max(MIN_GAIN_DB, min(max_gain, target - level))


def clip_payload(
    manifest: TimelineManifest, presets: dict, fingerprints: FingerprintStore, clip: AudioClipItem,
) -> tuple[dict, float, list[str]]:
    """클립 준비 결과(스템·음량 맞춤 이득)를 정하는 입력값, 타임라인 시작 시각, 경고. gain_db는 준비 뒤에 더하므로 넣지 않는다."""
    sr = manifest.project.sample_rate
    total = manifest.total_duration
    src = manifest.resolve(clip.source)
    info = ff.probe(src)
    if not info.has_audio:
        raise ff.FFmpegError(f"오디오 클립 {clip.id}: {src.name}에 소리 트랙이 없습니다")
    start = manifest.clip_start(clip)
    warnings: list[str] = []
    available = max(0.0, info.duration_s - clip.source_in)
    dur = clip.duration if clip.duration is not None else available
    if clip.duration is not None and clip.duration > available + 1e-3:
        warnings.append(f"{clip.id}: 원본이 {available:.3f}s뿐이라 뒤 {clip.duration - available:.3f}s는 무음으로 채웁니다")
    if start + dur > total + 1e-9:
        if clip.duration is not None:  # 길이를 비웠으면 타임라인 끝에서 자르는 것이 정상 동작
            warnings.append(f"{clip.id}: 타임라인 끝을 넘는 {start + dur - total:.3f}s를 잘랐습니다")
        dur = total - start
    samples = round(dur * sr)
    if samples <= 0:
        raise ValueError(f"오디오 클립 {clip.id}: 길이가 0입니다")
    preset = presets[clip.role]
    payload = {
        "recipe": AUDIO_RECIPE,
        "ffmpeg": ffmpeg_version(),
        "source": fingerprints.fingerprint(src),
        "source_in": round(clip.source_in, 6),
        "samples": samples,
        "sample_rate": sr,
        "filters": preset.get("filters", []),
        "target_lufs": preset["target_lufs"] if clip.loudness_match else None,
        "max_gain_db": preset.get("max_gain_db", 12.0) if clip.loudness_match else None,
    }
    return payload, start, warnings


def reusable_match_gains(
    manifest: TimelineManifest, presets: dict, fingerprints: FingerprintStore, report_clips: list[dict],
) -> tuple[dict[str, float], list[str]]:
    """렌더 보고서의 음량 맞춤 이득 중 지금 매니페스트에도 맞는 것만 고른다. (클립별 이득, 다시 재야 하는 클립 id)"""
    recorded = {c["id"]: c for c in report_clips}
    gains: dict[str, float] = {}
    stale: list[str] = []
    for clip in manifest.effective_audio_clips():
        rec = recorded.get(clip.id)
        try:
            same = bool(rec) and rec.get("key") == hash_payload(clip_payload(manifest, presets, fingerprints, clip)[0])
        except (FileNotFoundError, ff.FFmpegError):  # 원본이 없으면 같은 소리인지 확인할 수 없다
            same = False
        if same:
            gains[clip.id] = float(rec["match_gain_db"])
        elif clip.loudness_match:
            stale.append(clip.id)
    return gains, stale


def prepare_clips(
    manifest: TimelineManifest,
    presets: dict,
    fingerprints: FingerprintStore,
    cache: ArtifactCache,
    report: CacheReport,
    *,
    use_cache: bool = True,
    log=print,
) -> list[PreparedClip]:
    sr = manifest.project.sample_rate
    out: list[PreparedClip] = []
    for clip in manifest.effective_audio_clips():
        payload, start, warnings = clip_payload(manifest, presets, fingerprints, clip)
        src = manifest.resolve(clip.source)
        samples = payload["samples"]
        preset = presets[clip.role]
        key = hash_payload(payload)
        t0 = time.monotonic()
        hit = cache.lookup(key) if use_cache else None
        if hit:
            meta = cache.read_meta(key)
            stem = hit
        else:
            tmp = cache.tmp_path(key)
            chain = ["aresample=%d" % sr, "aformat=sample_fmts=flt:channel_layouts=stereo"]
            pre = chain_string(preset.get("filters", []))
            if pre:
                chain.append(pre)
            chain += [f"apad=whole_len={samples}", f"atrim=end_sample={samples}"]
            ff.ffmpeg(
                "-y", "-ss", f"{clip.source_in:.6f}", "-i", str(src), "-map", "0:a:0", "-vn",
                "-af", ",".join(chain), "-c:a", "pcm_f32le", str(tmp),
            )
            loud = measure_loudness(tmp)
            rms = measure_rms(tmp) if loud.integrated is None else None
            gain = (
                _match_gain(loud.integrated, rms, float(preset["target_lufs"]), float(preset.get("max_gain_db", 12.0)))
                if clip.loudness_match
                else 0.0
            )
            meta = {
                "label": f"{clip.role}:{clip.id}",
                "measured_lufs": loud.integrated,
                "measured_rms_db": rms,
                "match_gain_db": round(gain, 3),
                "payload": payload,
            }
            stem = cache.commit(key, tmp, meta)
        report.events.append(CacheEvent("audio", clip.id, key, bool(hit), time.monotonic() - t0))
        prepared = PreparedClip(
            clip=clip,
            stem=stem,
            key=key,
            timeline_start=start,
            duration=samples / sr,
            samples=samples,
            measured_lufs=meta.get("measured_lufs"),
            match_gain_db=float(meta.get("match_gain_db", 0.0)),
            cache_hit=bool(hit),
            warnings=warnings,
        )
        out.append(prepared)
    return out


# ---------------------------------------------------------------------------
# 2. 버스 믹스 + 덕킹
# ---------------------------------------------------------------------------


@dataclass
class MixResult:
    premix: Path
    stems: dict[str, Path]
    ducked: list[str]


def _db_to_lin(db: float) -> float:
    return 10 ** (db / 20.0)


def build_mix_graph(manifest: TimelineManifest, clips: list[PreparedClip]) -> tuple[str, list[str], list[str]]:
    """믹스 filter_complex, 출력 라벨 목록(첫째가 [mix], 나머지는 스템), 덕킹한 역할 목록."""
    sr = manifest.project.sample_rate
    total_samples = round(manifest.total_duration * sr)
    parts: list[str] = []
    by_role: dict[str, list[str]] = {r: [] for r in ROLES}
    for i, pc in enumerate(clips):
        c = pc.clip
        chain = [f"volume={pc.total_gain_db:.4f}dB"]
        if c.fade_in > 0:
            chain.append(f"afade=t=in:st=0:d={min(c.fade_in, pc.duration):.6f}")
        if c.fade_out > 0:
            fo = min(c.fade_out, pc.duration)
            chain.append(f"afade=t=out:st={pc.duration - fo:.6f}:d={fo:.6f}")
        delay = round(pc.timeline_start * sr)
        if delay > 0:
            chain.append(f"adelay=delays={delay}S:all=1")
        parts.append(f"[{i}:a]{','.join(chain)}[c{i}]")
        by_role[c.role].append(f"[c{i}]")

    buses: dict[str, str] = {}
    for role, labels in by_role.items():
        if not labels:
            continue
        parts.append(
            f"{''.join(labels)}amix=inputs={len(labels)}:duration=longest:normalize=0,"
            f"apad=whole_len={total_samples},atrim=end_sample={total_samples}[bus_{role}]"
        )
        buses[role] = f"[bus_{role}]"

    duck = manifest.audio.ducking
    ducked: list[str] = []
    if duck.enabled and "dialogue" in buses:
        targets = [t for t in duck.targets if t in buses]
        if targets:
            sc_labels = [f"[sc_{t}]" for t in targets]
            parts.append(f"{buses['dialogue']}asplit={len(targets) + 1}[dlg_main]{''.join(sc_labels)}")
            buses["dialogue"] = "[dlg_main]"
            thr = max(0.000976563, _db_to_lin(duck.threshold_db))
            for t in targets:
                parts.append(
                    f"{buses[t]}[sc_{t}]sidechaincompress=threshold={thr:.6f}:ratio={duck.ratio}:"
                    f"attack={duck.attack_ms}:release={duck.release_ms}:makeup=1[duck_{t}]"
                )
                buses[t] = f"[duck_{t}]"
                ducked.append(t)

    outputs = ["[mix]"]
    mix_inputs = []
    for role in ROLES:
        if role not in buses:
            continue
        parts.append(f"{buses[role]}asplit=2[m_{role}][stem_{role}]")
        mix_inputs.append(f"[m_{role}]")
        outputs.append(f"[stem_{role}]")
    if mix_inputs:
        parts.append(f"{''.join(mix_inputs)}amix=inputs={len(mix_inputs)}:duration=longest:normalize=0[mix]")
    return ";".join(parts), outputs, ducked


def mix(manifest: TimelineManifest, clips: list[PreparedClip], workdir: Path) -> MixResult:
    sr = manifest.project.sample_rate
    workdir.mkdir(parents=True, exist_ok=True)
    stems_dir = workdir / "stems"
    if stems_dir.exists():
        shutil.rmtree(stems_dir)
    stems_dir.mkdir()
    premix = workdir / "premix.wav"
    total_samples = round(manifest.total_duration * sr)
    if not clips:
        ff.ffmpeg(
            "-y", "-f", "lavfi", "-i", f"anullsrc=r={sr}:cl=stereo", "-af", f"atrim=end_sample={total_samples}",
            "-c:a", "pcm_f32le", str(premix),
        )
        return MixResult(premix, {}, [])
    graph, outputs, ducked = build_mix_graph(manifest, clips)
    args: list[str] = ["-y"]
    for pc in clips:
        args += ["-i", str(pc.stem)]
    args += ["-filter_complex", graph]
    stems: dict[str, Path] = {}
    for label in outputs:
        if label == "[mix]":
            dest = premix
        else:
            role = label[len("[stem_"):-1]
            dest = stems_dir / f"{role}.wav"
            stems[role] = dest
        args += ["-map", label, "-c:a", "pcm_f32le", str(dest)]
    ff.ffmpeg(*args)
    return MixResult(premix, stems, ducked)


# ---------------------------------------------------------------------------
# 3. 마스터링
# ---------------------------------------------------------------------------


@dataclass
class MasterResult:
    path: Path
    integrated: float | None
    true_peak: float | None
    gain_db: float
    ceiling_db: float
    iterations: int
    note: str = ""


def master(premix: Path, out: Path, *, target_lufs: float, true_peak_db: float, sample_rate: int,
           headroom_db: float = 0.5, max_iter: int = 4) -> MasterResult:
    """정적 이득 + 4배 오버샘플 리미터. AAC 인코딩에서 생기는 피크를 위해 headroom_db만큼 더 낮춘다."""
    before = measure_loudness(premix)
    if before.integrated is None:
        shutil.copyfile(premix, out)
        return MasterResult(out, None, before.true_peak, 0.0, true_peak_db, 0, "무음(또는 0.4초 미만)이라 음량을 맞추지 않았습니다")
    gain = target_lufs - before.integrated
    ceiling = true_peak_db - headroom_db
    up = sample_rate * 4
    result = None
    for it in range(1, max_iter + 1):
        limit = max(0.0625, min(1.0, _db_to_lin(ceiling)))
        af = (
            f"volume={gain:.4f}dB,aresample={up},"
            f"alimiter=limit={limit:.6f}:attack=5:release=50:level=0:latency=1,"
            f"aresample={sample_rate}"
        )
        ff.ffmpeg("-y", "-i", str(premix), "-af", af, "-c:a", "pcm_f32le", str(out))
        m = measure_loudness(out)
        result = MasterResult(out, m.integrated, m.true_peak, gain, ceiling, it)
        if m.integrated is None:
            break
        ok_i = abs(m.integrated - target_lufs) <= 0.2
        ok_tp = m.true_peak is None or m.true_peak <= true_peak_db - headroom_db + 0.05
        if ok_i and ok_tp:
            break
        gain += target_lufs - m.integrated
        if not ok_tp:
            ceiling -= (m.true_peak - (true_peak_db - headroom_db)) + 0.05
    assert result is not None
    return result


def loudness_db_window(path: Path, start: float, duration: float) -> float | None:
    """구간 RMS(dBFS). 테스트·QA용."""
    return measure_rms(path, start=start, duration=duration)


def summarize_clips(clips: list[PreparedClip]) -> list[dict]:
    return [
        {
            "id": pc.clip.id,
            "key": pc.key,
            "role": pc.clip.role,
            "start": round(pc.timeline_start, 4),
            "duration": round(pc.duration, 4),
            "measured_lufs": pc.measured_lufs,
            "match_gain_db": pc.match_gain_db,
            "user_gain_db": pc.clip.gain_db,
            "cache": "HIT" if pc.cache_hit else "MISS",
        }
        for pc in clips
    ]

