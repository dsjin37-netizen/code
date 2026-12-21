"""타임라인 매니페스트(Canonical Manifest) 스키마.

영상 한 편을 JSON 하나로 기술한다. 렌더(MP4)와 FCP7 XML은 모두 이 파일에서 나온다.

시간 규칙
- 모든 시간은 초 단위 실수다. 화면(씬) 길이는 프레임 경계에 맞아야 한다.
- 씬(V1)은 빈틈·겹침 없이 이어진다. start를 적으면 계산값과 맞는지 검사하고, 비우면 자동 계산한다.
- 오디오 클립은 씬에 고정(anchor)한다. 타임라인 시작 = 씬 시작 + offset.
  offset < 0 이면 J컷(소리가 화면보다 먼저), 씬 끝을 넘어 길게 두면 L컷(소리가 다음 화면까지 이어짐).
  J/L은 이 한 가지 방식으로만 표현한다. 씬 쪽에 따로 J/L 값을 두지 않으므로 두 번 적용될 일이 없다.
- scene을 비우면 offset은 타임라인 0초 기준 절대 시각이다(배경음악처럼 씬과 무관한 소리).
"""

from __future__ import annotations

import json
import math
from fractions import Fraction
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator, model_validator

Role = Literal["dialogue", "music", "sfx", "ambience"]
ROLES: tuple[Role, ...] = ("dialogue", "music", "sfx", "ambience")
ROLE_LABELS = {"dialogue": "대화", "music": "음악", "sfx": "효과음", "ambience": "환경음"}

# 지원 프레임레이트 → 정확한 분수
_FPS_TABLE = {
    23.976: Fraction(24000, 1001),
    24.0: Fraction(24, 1),
    25.0: Fraction(25, 1),
    29.97: Fraction(30000, 1001),
    30.0: Fraction(30, 1),
    50.0: Fraction(50, 1),
    59.94: Fraction(60000, 1001),
    60.0: Fraction(60, 1),
}

_ID_PATTERN = r"^[A-Za-z0-9_\-]+$"
_FRAME_TOL = 1e-3  # 프레임 경계 허용 오차(프레임 단위)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class ProjectConfig(_Strict):
    name: str = Field(min_length=1)
    width: int = Field(1920, ge=16, le=7680)
    height: int = Field(1080, ge=16, le=4320)
    fps: float = 30.0
    sample_rate: Literal[44100, 48000] = 48000
    output: str = "output/final.mp4"
    cache_dir: str = ".videogen_cache"
    audio_bitrate: str = "256k"

    @field_validator("width", "height")
    @classmethod
    def _even(cls, v: int) -> int:
        if v % 2:
            raise ValueError("yuv420p 출력이므로 가로·세로는 짝수여야 합니다")
        return v

    @field_validator("fps")
    @classmethod
    def _fps(cls, v: float) -> float:
        for known in _FPS_TABLE:
            if abs(v - known) < 0.005:
                return known
        raise ValueError(f"지원하지 않는 fps: {v} (가능: {', '.join(str(k) for k in _FPS_TABLE)})")

    @property
    def fps_fraction(self) -> Fraction:
        return _FPS_TABLE[self.fps]

    @property
    def timebase(self) -> int:
        """FCP7 XML의 <timebase> (정수). 29.97 → 30."""
        return round(float(self.fps_fraction))

    @property
    def ntsc(self) -> bool:
        return self.fps_fraction.denominator == 1001

    def frames(self, seconds: float) -> int:
        return round(seconds * self.fps_fraction)

    def seconds(self, frames: int) -> float:
        return float(Fraction(frames) / self.fps_fraction)


class ColorAdjust(_Strict):
    """Lumetri 기본 교정(Basic Correction)에 해당하는 값. 기본값이면 필터를 넣지 않는다."""

    exposure: float = Field(0.0, ge=-3.0, le=3.0, description="노출(스톱). exposure 필터")
    contrast: float = Field(1.0, ge=0.0, le=2.0, description="대비. eq contrast")
    brightness: float = Field(0.0, ge=-0.5, le=0.5, description="밝기 오프셋. eq brightness")
    saturation: float = Field(1.0, ge=0.0, le=3.0, description="채도. eq saturation")
    gamma: float = Field(1.0, ge=0.1, le=3.0, description="감마. eq gamma")
    temperature: Optional[float] = Field(None, ge=1000, le=40000, description="색온도(K). 6500이 중립")

    def is_identity(self) -> bool:
        return (
            self.exposure == 0.0
            and self.contrast == 1.0
            and self.brightness == 0.0
            and self.saturation == 1.0
            and self.gamma == 1.0
            and self.temperature is None
        )


class GrainConfig(_Strict):
    strength: int = Field(0, ge=0, le=100, description="0이면 끔. 휘도(Y)에만 준다")
    seed: int = Field(1234, ge=0, le=2**31 - 1)
    temporal: bool = True


class GlobalColorConfig(_Strict):
    """타임라인 전체에 한 번 거는 컬러 패스(Lumetri Creative + Vignette + 그레인)."""

    lut: Optional[str] = Field(None, description=".cube 경로(매니페스트 기준 상대 경로 가능)")
    lut_intensity: float = Field(1.0, ge=0.0, le=1.0)
    adjust: ColorAdjust = Field(default_factory=ColorAdjust)
    vignette: float = Field(0.0, ge=0.0, le=1.0, description="0이면 끔. 1이면 가장 강함")
    grain: GrainConfig = Field(default_factory=GrainConfig)


class DuckingConfig(_Strict):
    enabled: bool = True
    targets: list[Role] = Field(default_factory=lambda: ["music", "ambience"])
    threshold_db: float = Field(-30.0, ge=-60.0, le=0.0)
    ratio: float = Field(6.0, ge=1.0, le=20.0)
    attack_ms: float = Field(20.0, ge=0.01, le=2000.0)
    release_ms: float = Field(400.0, ge=0.01, le=9000.0)

    @field_validator("targets")
    @classmethod
    def _no_dialogue(cls, v: list[Role]) -> list[Role]:
        if "dialogue" in v:
            raise ValueError("대화(dialogue)는 덕킹의 기준이므로 대상이 될 수 없습니다")
        return list(dict.fromkeys(v))


class GlobalAudioConfig(_Strict):
    target_lufs: float = Field(-14.0, ge=-31.0, le=-8.0)
    true_peak_db: float = Field(-1.0, ge=-9.0, le=0.0)
    presets: Optional[str] = Field(None, description="audio_presets.json 경로. 비우면 내장 기본값")
    ducking: DuckingConfig = Field(default_factory=DuckingConfig)


class OverlayItem(_Strict):
    """그레이드 뒤에 합성하는 그래픽(자막·타이틀·HyperFrames 알파 MOV).

    전역 overlays에서는 start가 타임라인 절대 시각, 씬의 baked_overlays에서는 씬 시작 기준이다.
    """

    id: str = Field(pattern=_ID_PATTERN)
    source: str
    start: float = Field(ge=0.0)
    duration: float = Field(gt=0.0)
    source_in: float = Field(0.0, ge=0.0)
    x: int = 0
    y: int = 0
    width: Optional[int] = Field(None, ge=2, description="이 너비로 비율 유지 축소/확대")
    fade_in: float = Field(0.0, ge=0.0)
    fade_out: float = Field(0.0, ge=0.0)

    @model_validator(mode="after")
    def _fades(self) -> "OverlayItem":
        if self.fade_in + self.fade_out > self.duration + 1e-9:
            raise ValueError(f"오버레이 {self.id}: fade_in + fade_out이 길이보다 깁니다")
        return self

    @property
    def end(self) -> float:
        return self.start + self.duration


class SceneItem(_Strict):
    id: str = Field(pattern=_ID_PATTERN)
    source: str
    source_in: float = Field(0.0, ge=0.0)
    duration: float = Field(gt=0.0)
    start: Optional[float] = Field(None, ge=0.0, description="비우면 앞 씬 끝에서 자동 계산")
    audio_role: Optional[Role] = Field(None, description="원본에 든 소리를 이 역할로 쓴다. 비우면 원본 소리는 쓰지 않는다")
    audio_gain_db: float = Field(0.0, ge=-60.0, le=24.0)
    color_override: Optional[ColorAdjust] = None
    fade_in: float = Field(0.0, ge=0.0, description="검은 화면에서 밝아짐(초)")
    fade_out: float = Field(0.0, ge=0.0, description="검은 화면으로 어두워짐(초)")
    baked_overlays: list[OverlayItem] = Field(default_factory=list, description="씬과 함께 보정·캐시되는 합성 소스")
    label: Optional[str] = None

    @model_validator(mode="after")
    def _check(self) -> "SceneItem":
        if self.fade_in + self.fade_out > self.duration + 1e-9:
            raise ValueError(f"씬 {self.id}: fade_in + fade_out이 길이보다 깁니다")
        for ov in self.baked_overlays:
            if ov.end > self.duration + 1e-6:
                raise ValueError(f"씬 {self.id}의 baked overlay {ov.id}가 씬 길이({self.duration}s)를 넘습니다")
        return self


class AudioClipItem(_Strict):
    id: str = Field(pattern=_ID_PATTERN)
    role: Role
    source: str
    scene: Optional[str] = Field(None, description="고정할 씬 id. 비우면 offset이 타임라인 절대 시각")
    offset: float = Field(0.0, description="씬 시작 기준(초). 음수면 J컷")
    source_in: float = Field(0.0, ge=0.0)
    duration: Optional[float] = Field(None, gt=0.0, description="비우면 원본 끝까지(타임라인 끝에서 자름)")
    gain_db: float = Field(0.0, ge=-60.0, le=24.0, description="음량 맞춤 뒤 추가 조정")
    fade_in: float = Field(0.0, ge=0.0)
    fade_out: float = Field(0.0, ge=0.0)
    loudness_match: bool = Field(True, description="역할별 목표 음량으로 정적 이득을 맞춘다")
    embedded: bool = Field(False, description="내부용: 씬 원본에 든 소리에서 만든 클립")


class QAConfig(_Strict):
    allow_black: list[tuple[float, float]] = Field(default_factory=list, description="의도한 검은 화면 구간 [시작, 끝]")
    black_min_duration: float = Field(0.5, gt=0.0)
    black_pixel_threshold: float = Field(0.10, gt=0.0, lt=1.0)
    loudness_tolerance_lu: float = Field(1.0, gt=0.0)
    true_peak_tolerance_db: float = Field(0.3, ge=0.0)

    @field_validator("allow_black")
    @classmethod
    def _ranges(cls, v: list[tuple[float, float]]) -> list[tuple[float, float]]:
        for a, b in v:
            if b <= a:
                raise ValueError(f"allow_black 구간 [{a}, {b}]의 끝이 시작보다 앞입니다")
        return v


class SceneSlot(BaseModel):
    """계산된 씬 배치."""

    model_config = ConfigDict(frozen=True)
    scene: SceneItem
    index: int
    start: float
    start_frame: int
    frames: int

    @property
    def end_frame(self) -> int:
        return self.start_frame + self.frames


class TimelineManifest(_Strict):
    schema_version: Literal["2.0"] = "2.0"
    project: ProjectConfig
    color: GlobalColorConfig = Field(default_factory=GlobalColorConfig)
    audio: GlobalAudioConfig = Field(default_factory=GlobalAudioConfig)
    scenes: list[SceneItem] = Field(min_length=1)
    audio_clips: list[AudioClipItem] = Field(default_factory=list)
    overlays: list[OverlayItem] = Field(default_factory=list)
    qa: QAConfig = Field(default_factory=QAConfig)

    _base_dir: Path = PrivateAttr(default_factory=Path.cwd)
    _source_path: Optional[Path] = PrivateAttr(default=None)

    # ------------------------------------------------------------------ 검증

    @model_validator(mode="after")
    def _validate_timeline(self) -> "TimelineManifest":
        p = self.project
        ids: set[str] = set()
        named = [("씬", it) for it in self.scenes]
        named += [(f"씬 {sc.id}의 baked overlay", ov) for sc in self.scenes for ov in sc.baked_overlays]
        named += [("오디오 클립", it) for it in self.audio_clips]
        named += [("오버레이", it) for it in self.overlays]
        for kind, it in named:
            if it.id in ids or it.id.endswith("__src"):
                raise ValueError(f"id가 겹치거나 예약어(__src)로 끝납니다: {it.id} ({kind})")
            ids.add(it.id)

        # 씬 길이는 프레임 경계, 씬 배치는 빈틈·겹침 없이
        cursor = 0
        for sc in self.scenes:
            exact = sc.duration * p.fps_fraction
            if abs(float(exact) - round(exact)) > _FRAME_TOL:
                raise ValueError(
                    f"씬 {sc.id}: 길이 {sc.duration}s가 {p.fps}fps 프레임 경계에 맞지 않습니다 "
                    f"({float(exact):.3f}프레임). {p.seconds(round(exact)):.6f}s처럼 맞추세요"
                )
            if sc.start is not None:
                given = sc.start * p.fps_fraction
                if abs(float(given) - round(given)) > _FRAME_TOL:
                    raise ValueError(f"씬 {sc.id}: start {sc.start}s가 프레임 경계에 맞지 않습니다")
                gf = round(given)
                if gf < cursor:
                    raise ValueError(
                        f"씬 {sc.id}: 앞 씬과 겹칩니다 (start {sc.start}s, 앞 씬 끝 {p.seconds(cursor):.6f}s)"
                    )
                if gf > cursor:
                    raise ValueError(
                        f"씬 {sc.id}: 앞 씬과의 사이에 빈틈이 있습니다 (start {sc.start}s, 앞 씬 끝 {p.seconds(cursor):.6f}s). "
                        "검은 화면이 필요하면 검은 씬을 넣고 qa.allow_black에 적으세요"
                    )
            cursor += round(exact)
        total = cursor
        total_s = p.seconds(total)

        scene_start = {}
        f = 0
        for sc in self.scenes:
            scene_start[sc.id] = p.seconds(f)
            f += p.frames(sc.duration)

        for clip in self.audio_clips:
            if clip.embedded:
                raise ValueError(f"오디오 클립 {clip.id}: embedded는 내부용입니다. 씬의 audio_role을 쓰세요")
            if clip.scene is not None and clip.scene not in scene_start:
                raise ValueError(f"오디오 클립 {clip.id}: 없는 씬 {clip.scene}에 고정했습니다")
            start = (scene_start[clip.scene] if clip.scene else 0.0) + clip.offset
            if start < -1e-9:
                raise ValueError(
                    f"오디오 클립 {clip.id}: 타임라인 시작({start:.3f}s)이 0보다 앞입니다. J컷 offset을 줄이세요"
                )
            if start >= total_s:
                raise ValueError(f"오디오 클립 {clip.id}: 타임라인 끝({total_s:.3f}s) 뒤에서 시작합니다")
            if clip.duration is not None and clip.fade_in + clip.fade_out > clip.duration + 1e-9:
                raise ValueError(f"오디오 클립 {clip.id}: fade_in + fade_out이 길이보다 깁니다")

        for ov in self.overlays:
            if ov.end > total_s + 1e-6:
                raise ValueError(f"오버레이 {ov.id}: 타임라인 끝({total_s:.3f}s)을 넘습니다")

        if self.color.lut is None and self.color.lut_intensity != 1.0:
            pass  # LUT 없이 강도만 적은 것은 무시한다(무해)
        return self

    # ------------------------------------------------------------------ 경로

    @property
    def base_dir(self) -> Path:
        return self._base_dir

    def set_base_dir(self, base: Path) -> None:
        self._base_dir = Path(base).resolve()

    def resolve(self, rel: str | Path) -> Path:
        p = Path(rel)
        return p if p.is_absolute() else (self._base_dir / p).resolve()

    @property
    def output_path(self) -> Path:
        return self.resolve(self.project.output)

    @property
    def cache_root(self) -> Path:
        return self.resolve(self.project.cache_dir)

    # ------------------------------------------------------------------ 타임라인 계산

    def scene_slots(self) -> list[SceneSlot]:
        out = []
        f = 0
        for i, sc in enumerate(self.scenes):
            n = self.project.frames(sc.duration)
            out.append(SceneSlot(scene=sc, index=i, start=self.project.seconds(f), start_frame=f, frames=n))
            f += n
        return out

    @property
    def total_frames(self) -> int:
        return sum(self.project.frames(sc.duration) for sc in self.scenes)

    @property
    def total_duration(self) -> float:
        return self.project.seconds(self.total_frames)

    def scene_by_id(self, scene_id: str) -> SceneSlot:
        for slot in self.scene_slots():
            if slot.scene.id == scene_id:
                return slot
        raise KeyError(scene_id)

    def clip_start(self, clip: AudioClipItem) -> float:
        """오디오 클립의 타임라인 절대 시작(초)."""
        base = self.scene_by_id(clip.scene).start if clip.scene else 0.0
        return base + clip.offset

    def effective_audio_clips(self) -> list[AudioClipItem]:
        """씬 원본 소리(audio_role)를 오디오 클립으로 바꿔 사용자 클립 앞에 붙인 목록."""
        clips: list[AudioClipItem] = []
        for sc in self.scenes:
            if sc.audio_role:
                clips.append(
                    AudioClipItem(
                        id=f"{sc.id}__src",
                        role=sc.audio_role,
                        source=sc.source,
                        scene=sc.id,
                        offset=0.0,
                        source_in=sc.source_in,
                        duration=sc.duration,
                        gain_db=sc.audio_gain_db,
                        embedded=True,
                    )
                )
        clips.extend(self.audio_clips)
        return clips

    def allowed_black_ranges(self) -> list[tuple[float, float]]:
        """의도한 검은 화면: 씬 fade 구간 + qa.allow_black."""
        out = list(self.qa.allow_black)
        for slot in self.scene_slots():
            sc = slot.scene
            end = slot.start + sc.duration
            if sc.fade_in > 0:
                out.append((slot.start, slot.start + sc.fade_in))
            if sc.fade_out > 0:
                out.append((end - sc.fade_out, end))
        return sorted(out)


def load_manifest(path: str | Path) -> TimelineManifest:
    """JSON 매니페스트를 읽고 검증한다. 상대 경로는 매니페스트 파일이 있는 폴더 기준이다."""
    path = Path(path)
    with path.open(encoding="utf-8") as fh:
        data = json.load(fh)
    manifest = TimelineManifest.model_validate(data)
    manifest.set_base_dir(path.resolve().parent)
    manifest._source_path = path.resolve()
    return manifest


def frames_to_timecode(frames: int, timebase: int) -> str:
    """NDF 타임코드 문자열."""
    ff = frames % timebase
    total_s = frames // timebase
    return f"{total_s // 3600:02d}:{(total_s // 60) % 60:02d}:{total_s % 60:02d}:{ff:02d}"


def is_close(a: float, b: float, tol: float = 1e-6) -> bool:
    return math.isclose(a, b, abs_tol=tol)
