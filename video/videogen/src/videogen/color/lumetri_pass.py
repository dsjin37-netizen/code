"""컬러 처리(Premiere Lumetri 구조를 옮긴 것).

- 씬별 기본 교정(color_override): 씬 렌더 안에서 적용하고 씬 캐시에 들어간다.
- 글로벌 패스: 이어 붙인 타임라인 전체에 한 번만 건다.
  순서는 Lumetri와 같다: Creative(LUT + 강도) → 조정(대비·채도 등) → 비네트 → 그레인.
- 오버레이(자막·타이틀·HyperFrames 알파 MOV)는 그레이드가 **끝난 뒤** 합성한다.
  글자에 LUT·비네트·그레인이 묻지 않게 하기 위해서다.

색 공간: 중간 파일은 모두 BT.709 limited(tv) 범위 yuv420p로 태그한다.
RGB가 필요한 단계(LUT·노출·색온도)로 들어가고 나올 때는 행렬을 bt709로 명시한다.
"""

from __future__ import annotations

import math
from pathlib import Path

from .. import ffmpeg as ff
from ..schema.manifest import ColorAdjust, GlobalColorConfig, OverlayItem

TO_RGB = "scale=in_color_matrix=bt709:in_range=tv,format=gbrp16le"
TO_RGB_FLOAT = "scale=in_color_matrix=bt709:in_range=tv,format=gbrpf32le"
TO_YUV444 = "scale=out_color_matrix=bt709:out_range=tv,format=yuv444p"
OUTPUT_TAGS = ("-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv")

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}


def is_image(path: Path) -> bool:
    return Path(path).suffix.lower() in IMAGE_EXTS


def adjust_filters(adj: ColorAdjust | None) -> list[str]:
    """기본 교정 필터. 입력·출력 모두 YUV(BT.709 tv). 기본값이면 빈 목록."""
    if adj is None or adj.is_identity():
        return []
    out: list[str] = []
    if adj.exposure != 0.0 or adj.temperature is not None:
        out.append(TO_RGB_FLOAT)
        if adj.exposure != 0.0:
            out.append(f"exposure=exposure={adj.exposure:.4f}")
        if adj.temperature is not None:
            out.append(f"colortemperature=temperature={adj.temperature:.1f}")
        out.append(TO_YUV444)
    eq = []
    if adj.contrast != 1.0:
        eq.append(f"contrast={adj.contrast:.4f}")
    if adj.brightness != 0.0:
        eq.append(f"brightness={adj.brightness:.4f}")
    if adj.saturation != 1.0:
        eq.append(f"saturation={adj.saturation:.4f}")
    if adj.gamma != 1.0:
        eq.append(f"gamma={adj.gamma:.4f}")
    if eq:
        out.append("eq=" + ":".join(eq))
    return out


def lut_blend_graph(lut: Path, intensity: float, src: str, dst: str) -> str:
    """LUT을 강도(0~1)만큼 섞는 그래프 조각. src → dst 라벨.

    out = LUT결과 × 강도 + 원본 × (1 − 강도). blend의 normal 모드는 top×opacity + bottom×(1−opacity)이므로
    LUT 결과를 첫째(top) 입력으로 넣는다.
    """
    path = ff.escape_ffmpeg_filter_path(Path(lut).resolve())
    lut_f = f"lut3d=file={path}:interp=tetrahedral"
    if intensity >= 1.0:
        return f"{src}{TO_RGB},{lut_f},{TO_YUV444}{dst}"
    return (
        f"{src}{TO_RGB},split=2[lut_base][lut_in];"
        f"[lut_in]{lut_f}[lut_out];"
        f"[lut_out][lut_base]blend=all_mode=normal:all_opacity={intensity:.4f},{TO_YUV444}{dst}"
    )


def grade_tail_filters(color: GlobalColorConfig) -> list[str]:
    """LUT 뒤에 이어지는 조정 → 비네트 → 그레인."""
    out = adjust_filters(color.adjust)
    if color.vignette > 0:
        angle = color.vignette * math.pi / 2
        out.append(f"vignette=angle={angle:.5f}:mode=forward:eval=init")
    g = color.grain
    if g.strength > 0:
        flags = ":c0f=t" if g.temporal else ""
        # 휘도(c0)에만 준다. alls를 쓰면 색 채널에도 들어가 색 노이즈가 된다.
        out.append(f"noise=c0s={g.strength}:c0_seed={g.seed}{flags}")
    return out


def global_grade_graph(color: GlobalColorConfig, lut_path: Path | None, src: str = "[0:v]", dst: str = "[graded]") -> str:
    """글로벌 그레이드 전체를 filter_complex 조각으로. 아무것도 없으면 src를 그대로 dst로 넘긴다."""
    tail = grade_tail_filters(color)
    parts: list[str] = []
    cur = src
    if lut_path is not None and color.lut_intensity > 0:
        parts.append(lut_blend_graph(lut_path, color.lut_intensity, cur, "[lut_done]"))
        cur = "[lut_done]"
    chain = tail + ["format=yuv420p"]
    parts.append(f"{cur}{','.join(chain)}{dst}")
    return ";".join(parts)


# ---------------------------------------------------------------------------
# 오버레이
# ---------------------------------------------------------------------------


def overlay_input_args(ov: OverlayItem, src: Path, fps: str) -> list[str]:
    if is_image(src):
        return ["-loop", "1", "-framerate", fps, "-t", f"{ov.duration:.6f}", "-i", str(src)]
    dec = ff.alpha_decoder_args(ff.probe(src))  # 투명 WebM: 기본 디코더는 알파를 버린다
    return [*dec, "-ss", f"{ov.source_in:.6f}", "-t", f"{ov.duration:.6f}", "-i", str(src)]


def overlay_graph(ov: OverlayItem, input_idx: int, base: str, dst: str, start: float, fps: str) -> str:
    """오버레이 하나를 base 위에 얹는다. start는 base 스트림 기준 시각(초).

    eof_action=pass: 오버레이가 끝나면 바탕 화면이 그대로 이어진다.
    (shortest=1을 쓰면 오버레이가 끝나는 순간 전체 출력이 끝나 버린다.)
    """
    chain = [f"fps={fps}", "setpts=PTS-STARTPTS", "format=rgba"]
    if ov.width:
        chain.append(f"scale={ov.width}:-2:flags=lanczos")
    if ov.fade_in > 0:
        chain.append(f"fade=t=in:st=0:d={ov.fade_in:.4f}:alpha=1")
    if ov.fade_out > 0:
        chain.append(f"fade=t=out:st={ov.duration - ov.fade_out:.4f}:d={ov.fade_out:.4f}:alpha=1")
    # RGB → YUV 변환을 자동 삽입에 맡기면 BT.601 행렬이 쓰여 글자 색이 조금 틀어진다. bt709로 명시한다.
    chain.append("scale=out_color_matrix=bt709:out_range=tv,format=yuva420p")
    chain.append(f"setpts=PTS+{start:.6f}/TB")
    lbl = f"[ov{input_idx}]"
    return (
        f"[{input_idx}:v]{','.join(chain)}{lbl};"
        f"{base}{lbl}overlay=x={ov.x}:y={ov.y}:eof_action=pass:format=auto{dst}"
    )
