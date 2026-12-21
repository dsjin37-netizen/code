"""글로벌 컬러 패스: LUT 강도, 휘도 전용 그레인, 그레이드 뒤 오버레이 합성."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from generate_fixtures import write_cube

from videogen.color.lumetri_pass import TO_RGB, global_grade_graph, grade_tail_filters
from videogen.schema.manifest import GlobalColorConfig, GrainConfig


def _bt709_clip(path: Path, color: str) -> None:
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c={color}:s=64x64:r=30:d=0.1",
         "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
         "-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv420p",
         "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv", str(path)],
        check=True,
    )


def _center_rgb(src: Path, graph: str) -> tuple[float, float, float]:
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(src), "-filter_complex", f"{graph};[graded]{TO_RGB},format=rgb24[o]",
         "-map", "[o]", "-frames:v", "1", "-f", "rawvideo", "-"],
        capture_output=True, check=True,
    )
    data = proc.stdout
    i = (32 * 64 + 32) * 3
    return data[i], data[i + 1], data[i + 2]


@pytest.mark.parametrize("intensity", [0.0, 0.25, 0.5, 1.0])
def test_lut_intensity_is_linear_mix(tmp_path, intensity):
    lut = tmp_path / "invert.cube"
    write_cube(lut, lambda r, g, b: (1 - r, 1 - g, 1 - b))
    clip = tmp_path / "c.mp4"
    _bt709_clip(clip, "0xC86432")  # (200, 100, 50)
    base = _center_rgb(clip, "[0:v]null[graded]")
    cfg = GlobalColorConfig(lut=str(lut), lut_intensity=intensity)
    got = _center_rgb(clip, global_grade_graph(cfg, lut, "[0:v]", "[graded]"))
    for b, g in zip(base, got):
        expect = intensity * (255 - b) + (1 - intensity) * b
        assert abs(g - expect) <= 4, (intensity, base, got)


def test_grain_is_luma_only_and_seeded(tmp_path):
    clip = tmp_path / "gray.mp4"
    _bt709_clip(clip, "gray")
    cfg = GlobalColorConfig(grain=GrainConfig(strength=20, seed=11))
    chain = ",".join(grade_tail_filters(cfg))

    def stats() -> str:
        return subprocess.run(
            ["ffmpeg", "-hide_banner", "-i", str(clip), "-vf",
             f"{chain},signalstats,metadata=mode=print:file=-", "-frames:v", "2", "-f", "null", "-"],
            capture_output=True, text=True, check=True,
        ).stdout

    s1, s2 = stats(), stats()
    assert s1 == s2  # 같은 seed면 같은 결과
    vals = dict(line.split("=", 1) for line in s1.splitlines() if line.startswith("lavfi.signalstats."))
    assert float(vals["lavfi.signalstats.YMAX"]) - float(vals["lavfi.signalstats.YMIN"]) > 10  # 휘도에는 결이 생김
    assert vals["lavfi.signalstats.UMIN"] == vals["lavfi.signalstats.UMAX"]  # 색 채널은 그대로
    assert vals["lavfi.signalstats.VMIN"] == vals["lavfi.signalstats.VMAX"]
