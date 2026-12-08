"""FFmpeg/FFprobe 호출 공통 도구.

- 모든 미디어 처리는 로컬 ffmpeg 하위 프로세스로 한다(네트워크 없음).
- 인자는 항상 리스트로 넘긴다. 셸을 거치지 않으므로 한글·공백 경로를 따로 감쌀 필요가 없다.
- 필터 그래프 안에 경로가 들어가는 경우(lut3d)만 escape_ffmpeg_filter_path로 이스케이프한다.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Sequence


class FFmpegError(RuntimeError):
    """ffmpeg/ffprobe 실행 실패."""


@lru_cache(maxsize=None)
def binary(name: str) -> str:
    """ffmpeg/ffprobe 실행 파일 경로. VIDEOGEN_FFMPEG / VIDEOGEN_FFPROBE 환경 변수로 바꿀 수 있다."""
    env = os.environ.get(f"VIDEOGEN_{name.upper()}")
    if env:
        return env
    found = shutil.which(name)
    if not found:
        raise FFmpegError(
            f"{name}을(를) 찾을 수 없습니다. FFmpeg를 설치하고 PATH에 등록하세요 "
            f"(Windows: winget install Gyan.FFmpeg, macOS: brew install ffmpeg, Ubuntu: apt install ffmpeg)."
        )
    return found


def run(args: Sequence[str | os.PathLike], *, cwd: str | os.PathLike | None = None, check: bool = True) -> subprocess.CompletedProcess:
    """명령을 실행하고 결과를 돌려준다. 실패하면 stderr 끝부분을 담아 FFmpegError를 낸다."""
    cmd = [str(a) for a in args]
    proc = subprocess.run(
        cmd,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if check and proc.returncode != 0:
        tail = proc.stderr.strip().splitlines()[-15:]
        raise FFmpegError(f"명령 실패 ({proc.returncode}): {' '.join(cmd[:6])} ...\n" + "\n".join(tail))
    return proc


def ffmpeg(*args: str | os.PathLike, cwd: str | os.PathLike | None = None, check: bool = True) -> subprocess.CompletedProcess:
    return run([binary("ffmpeg"), "-hide_banner", "-nostdin", *args], cwd=cwd, check=check)


def ffprobe_json(path: str | os.PathLike, *extra: str) -> dict:
    proc = run(
        [binary("ffprobe"), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", *extra, str(path)]
    )
    return json.loads(proc.stdout or "{}")


@dataclass
class MediaInfo:
    path: Path
    duration_s: float
    has_video: bool
    has_audio: bool
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    video_codec: str | None = None
    pix_fmt: str | None = None
    video_frames: int | None = None
    audio_rate: int | None = None
    audio_channels: int | None = None
    color_space: str | None = None
    color_range: str | None = None
    streams: list = field(default_factory=list)


def _rate(text: str | None) -> float | None:
    if not text or text in ("0/0", "0"):
        return None
    if "/" in text:
        num, den = text.split("/", 1)
        return float(num) / float(den) if float(den) else None
    return float(text)


def probe(path: str | os.PathLike, *, count_frames: bool = False) -> MediaInfo:
    """미디어 정보를 읽는다. count_frames=True면 패킷 수를 세어 정확한 프레임 수를 얻는다(파일 전체를 읽음)."""
    extra = ["-count_packets"] if count_frames else []
    data = ffprobe_json(path, *extra)
    streams = data.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = float(data.get("format", {}).get("duration") or 0.0)
    info = MediaInfo(path=Path(path), duration_s=duration, has_video=v is not None, has_audio=a is not None, streams=streams)
    if v:
        info.width = v.get("width")
        info.height = v.get("height")
        info.fps = _rate(v.get("avg_frame_rate")) or _rate(v.get("r_frame_rate"))
        info.video_codec = v.get("codec_name")
        info.pix_fmt = v.get("pix_fmt")
        info.color_space = v.get("color_space")
        info.color_range = v.get("color_range")
        if count_frames and v.get("nb_read_packets") is not None:
            info.video_frames = int(v["nb_read_packets"])
        elif v.get("nb_frames"):
            info.video_frames = int(v["nb_frames"])
    if a:
        info.audio_rate = int(a.get("sample_rate") or 0) or None
        info.audio_channels = a.get("channels")
    return info


def _video_stream(info: MediaInfo) -> dict:
    return next((s for s in info.streams if s.get("codec_type") == "video"), {})


def has_alpha(info: MediaInfo) -> bool:
    """알파 채널이 있는 영상인지. WebM(VP8/VP9)은 픽셀 형식이 yuv420p로 보여도 alpha_mode 태그로 알린다."""
    fmt = info.pix_fmt or ""
    if re.match(r"^(yuva|gbrap|ya\d|rgba|bgra|argb|abgr)", fmt):
        return True
    tags = {k.lower(): v for k, v in (_video_stream(info).get("tags") or {}).items()}
    return str(tags.get("alpha_mode", "")) == "1"


def alpha_decoder_args(info: MediaInfo) -> list[str]:
    """WebM 알파를 살리는 디코더 지정. ffmpeg 기본 vp8/vp9 디코더는 알파를 버리고 불투명하게 디코딩한다(실측)."""
    if not has_alpha(info):
        return []
    codec = info.video_codec or ""
    if codec == "vp9":
        return ["-c:v", "libvpx-vp9"]
    if codec == "vp8":
        return ["-c:v", "libvpx"]
    return []


# ---------------------------------------------------------------------------
# 필터 그래프 이스케이프
# ---------------------------------------------------------------------------

_LEVEL1 = re.compile(r"([\\':])")          # 옵션 값 단계: \ ' :
_LEVEL2 = re.compile(r"([\\'\[\],;])")     # 필터 그래프 단계: \ ' [ ] , ;


def escape_ffmpeg_filter_value(value: str) -> str:
    """필터 옵션 값으로 쓸 문자열을 FFmpeg의 두 단계 이스케이프 규칙에 맞춘다.

    FFmpeg 문서 "Notes on filtergraph escaping"의 규칙 그대로다.
    1단계(옵션 값): \\ ' : 앞에 \\
    2단계(그래프):  \\ ' [ ] , ; 앞에 \\
    """
    level1 = _LEVEL1.sub(r"\\\1", value)
    return _LEVEL2.sub(r"\\\1", level1)


def escape_ffmpeg_filter_path(path: str | os.PathLike) -> str:
    """lut3d=file=... 같은 필터 인자에 넣을 경로.

    Windows 역슬래시는 슬래시로 바꾸고(FFmpeg는 둘 다 읽는다), 드라이브 콜론·공백·작은따옴표·한글이 있어도
    파싱되도록 이스케이프한다. 예: C:\\LUT 폴더\\it's.cube → C\\\\:/LUT 폴더/it\\\\\\'s.cube
    """
    text = os.fspath(path).replace("\\", "/")
    return escape_ffmpeg_filter_value(text)


# ---------------------------------------------------------------------------
# 비디오 인코더 선택 (NVENC 자동 감지 → libx264 폴백)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Encoder:
    name: str
    args: tuple[str, ...]

    @property
    def cache_id(self) -> str:
        """캐시 키에 넣을 식별자. 인코더 설정이 바뀌면 캐시가 섞이지 않게 한다."""
        return self.name + ":" + " ".join(self.args)


@lru_cache(maxsize=None)
def nvenc_available() -> bool:
    """h264_nvenc가 목록에 있고, 실제로 짧은 인코딩이 성공할 때만 True.

    드라이버가 없거나 오래돼도 목록에는 나오므로 반드시 시험 인코딩을 해 본다.
    """
    try:
        encoders = ffmpeg("-encoders", check=False).stdout
    except FFmpegError:
        return False
    if "h264_nvenc" not in encoders:
        return False
    proc = ffmpeg(
        "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=256x256:r=30", "-frames:v", "3",
        "-c:v", "h264_nvenc", "-f", "null", "-", check=False,
    )
    return proc.returncode == 0


def select_encoder(preference: str = "auto", *, quality: int = 17, preset: str | None = None) -> Encoder:
    """인코더를 고른다. preference: auto | nvenc | x264."""
    if preference not in ("auto", "nvenc", "x264"):
        raise ValueError(f"알 수 없는 인코더 선택: {preference} (auto, nvenc, x264 중 하나)")
    if preference in ("auto", "nvenc") and nvenc_available():
        return Encoder(
            "h264_nvenc",
            ("-c:v", "h264_nvenc", "-preset", preset or "p5", "-rc", "vbr", "-cq", str(quality), "-b:v", "0",
             "-profile:v", "high", "-pix_fmt", "yuv420p"),
        )
    if preference == "nvenc":
        raise FFmpegError("h264_nvenc를 쓸 수 없습니다(GPU 드라이버·FFmpeg 빌드 확인). --encoder auto면 libx264로 자동 전환됩니다.")
    return Encoder(
        "libx264",
        ("-c:v", "libx264", "-preset", preset or "medium", "-crf", str(quality), "-profile:v", "high", "-pix_fmt", "yuv420p"),
    )
