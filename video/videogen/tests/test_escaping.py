"""필터 경로 이스케이프와 FCP7 pathurl 인코딩."""

from __future__ import annotations

import subprocess
from pathlib import Path

from generate_fixtures import write_cube

from videogen.color.lumetri_pass import lut_blend_graph
from videogen.export.fcp7_xml import path_to_pathurl, pathurl_to_path
from videogen.ffmpeg import escape_ffmpeg_filter_path


def test_windows_path_escape_text():
    # 드라이브 콜론, 공백, 한글, 작은따옴표
    got = escape_ffmpeg_filter_path(r"C:\LUT 폴더\it's.cube")
    assert got == "C\\\\:/LUT 폴더/it\\\\\\'s.cube"


def test_hostile_path_runs_in_ffmpeg(tmp_path):
    d = tmp_path / "한글 [폴더], a;b" / "it's:lut"
    d.mkdir(parents=True)
    lut = d / "warm.cube"
    write_cube(lut, lambda r, g, b: (r, g, b * 0.5), size=5)
    graph = lut_blend_graph(lut, 0.5, "[0:v]", "[out]")
    proc = subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=32x32:r=1:d=1",
         "-filter_complex", graph, "-map", "[out]", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    assert proc.returncode == 0, proc.stderr


def test_pathurl_posix_korean_space(tmp_path):
    f = tmp_path / "사진 01.png"
    f.write_bytes(b"x")
    url = path_to_pathurl(f)
    assert url.startswith("file://localhost/")
    assert " " not in url and "%20" in url and "%EC%82%AC" in url  # '사' = EC 82 AC
    assert Path(pathurl_to_path(url)) == f.resolve()


def test_pathurl_windows():
    url = path_to_pathurl(r"C:\영상 작업\a b.mp4")
    assert url == "file://localhost/C:/%EC%98%81%EC%83%81%20%EC%9E%91%EC%97%85/a%20b.mp4"
    assert pathurl_to_path(url) == "C:/영상 작업/a b.mp4"
