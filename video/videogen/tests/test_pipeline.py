"""렌더 전체(E2E): 캐시 HIT/MISS, QA, 덕킹, J컷, 음량, XML, 빈 역할, 검은 화면, 결정성."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from conftest import FAST, write_variant
from typer.testing import CliRunner

from videogen.audio.essential_sound import measure_loudness, measure_rms
from videogen.cli import app
from videogen.ffmpeg import select_encoder, nvenc_available, FFmpegError
from videogen.pipeline import RenderOptions, render, run_qa
from videogen.schema.manifest import load_manifest

runner = CliRunner()


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _framemd5(path: Path, stream: str = "v") -> str:
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", f"0:{stream}", "-f", "framemd5", "-"],
                         capture_output=True, text=True, check=True).stdout
    return hashlib.sha256("\n".join(l for l in out.splitlines() if not l.startswith("#")).encode()).hexdigest()


# --------------------------------------------------------------------- 캐시


def test_first_render_all_miss_and_qa_pass(first_render):
    manifest, result, logs = first_render
    hits, misses = result.cache.counts("scene")
    assert (hits, misses) == (0, 4)
    assert result.cache.counts("audio") == (0, 5)
    assert result.qa is not None and result.qa.passed, "\n".join(result.qa.lines())
    assert result.output.exists() and result.xml and result.xml.exists()


def test_verify_cli_pass(project, first_render):
    r = runner.invoke(app, ["verify", str(project)])
    assert r.exit_code == 0, r.output
    assert "[PASS]" in r.output and "FAIL " not in r.output


def test_second_render_all_hit(project, first_render):
    result = render(load_manifest(project), RenderOptions(**FAST), log=lambda s: None)
    assert result.cache.counts("scene") == (4, 0)
    assert result.cache.counts("audio") == (5, 0)
    assert result.qa.passed


def test_one_color_override_change_is_exactly_one_miss(project, first_render):
    def mutate(d):
        d["scenes"][1]["color_override"]["saturation"] = 0.6

    v = write_variant(project, "color_change", mutate)
    result = render(load_manifest(v), RenderOptions(**FAST), log=lambda s: None)
    events = {e.item_id: e.hit for e in result.cache.of("scene")}
    assert events == {"s01": True, "s02": False, "s03": True, "s04": True}
    assert result.cache.counts("audio") == (5, 0)  # 화면 보정은 오디오 캐시에 영향 없음


def test_reorder_scenes_keeps_cache(project, first_render):
    def mutate(d):
        d["scenes"][1], d["scenes"][2] = d["scenes"][2], d["scenes"][1]
        d["audio_clips"] = [c for c in d["audio_clips"] if c["id"] != "whoosh"]

    v = write_variant(project, "reorder", mutate)
    result = render(load_manifest(v), RenderOptions(**FAST, run_qa=False, export_xml=False), log=lambda s: None)
    assert result.cache.counts("scene") == (4, 0)


def test_cache_stats_cli(project, first_render):
    r = runner.invoke(app, ["cache-stats", str(project)])
    assert r.exit_code == 0, r.output
    assert "씬:" in r.output and "HIT" in r.output


# --------------------------------------------------------------------- 오디오


def test_master_loudness_and_true_peak(first_render):
    manifest, result, _ = first_render
    final = measure_loudness(result.output)
    assert abs(final.integrated - (-14.0)) <= 0.5
    assert final.true_peak <= -1.0


def test_music_is_ducked_under_dialogue(first_render):
    manifest, result, _ = first_render
    music = result.output.parent / f"{result.output.stem}_work" / "stems" / "music.wav"
    during = measure_rms(music, start=6.2, duration=1.0)    # 내레이션 소리 구간(6.0–7.3s)
    free = measure_rms(music, start=10.4, duration=0.5)     # 대화 없음(내레이션 10.0s 끝, 해제 0.4s 뒤)
    assert free - during >= 6.0, (during, free)


def test_jcut_dialogue_starts_before_scene(first_render):
    manifest, result, _ = first_render
    dlg = result.output.parent / f"{result.output.stem}_work" / "stems" / "dialogue.wav"
    err = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(dlg), "-af", "silencedetect=noise=-50dB:d=0.5",
                          "-f", "null", "-"], capture_output=True, text=True).stderr
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", err)]
    # 씬 s01 소리는 4.0s에 끝나고, s03(7.0s 시작)에 고정한 내레이션이 1.0s 먼저(6.0s) 들어온다
    onset = next(e for e in ends if e > 4.5)
    assert abs(onset - 6.0) <= 0.05, ends
    assert manifest.scene_by_id("s03").start == pytest.approx(7.0)


# --------------------------------------------------------------------- XML


def test_export_xml_cli_and_structure(project, first_render):
    r = runner.invoke(app, ["export-xml", str(project)])
    assert r.exit_code == 0, r.output
    xml_path = project.parent / "output" / "final.xml"
    raw = xml_path.read_text(encoding="utf-8")
    root = ET.fromstring(raw)
    seq = root.find("sequence")
    assert len(seq.findall("media/video/track")) == 2
    assert len(seq.findall("media/audio/track")) == 4
    starts = {ci.findtext("name"): int(ci.findtext("start")) for ci in seq.iter("clipitem")}
    assert starts["nar2"] == 180 and starts["s03"] == 210  # J컷: 소리가 화면보다 30프레임 먼저
    assert starts["whoosh"] == 114                          # s02(120) − 0.2s
    assert "%EC%82%AC%EC%A7%84%2001.png" in raw             # '사진 01.png'
    levels = [float(p.findtext("value")) for p in seq.iter("parameter") if p.findtext("parameterid") == "level"]
    assert levels and all(0 < v <= 3.98109 for v in levels)
    links = seq.findall(".//clipitem/link")
    assert links, "씬 원본 소리(s01__src)는 영상과 링크돼야 한다"


def _xml_levels(path: Path) -> dict[str, float]:
    root = ET.fromstring(path.read_text(encoding="utf-8"))
    return {
        ci.findtext("name"): float(p.findtext("value"))
        for ci in root.find("sequence").iter("clipitem")
        for p in ci.iter("parameter") if p.findtext("parameterid") == "level"
    }


def test_export_xml_uses_current_gain_not_report_gain(project, first_render, tmp_path):
    """렌더 뒤 gain_db를 바꾸고 XML만 다시 만들면: 음량 맞춤 이득은 재사용, gain_db는 지금 값."""
    before = tmp_path / "before.xml"
    assert runner.invoke(app, ["export-xml", str(project), "-o", str(before)]).exit_code == 0
    v = write_variant(project, "gain_change", lambda d: next(
        c for c in d["audio_clips"] if c["id"] == "nar2").update(gain_db=-6.0))
    # 변형 매니페스트가 원본의 렌더 보고서를 보게 한다(같은 매니페스트를 고친 상황)
    old_gain = next(c for c in load_manifest(project).audio_clips if c.id == "nar2").gain_db
    d = json.loads(v.read_text(encoding="utf-8"))
    d["project"]["output"] = json.loads(project.read_text(encoding="utf-8"))["project"]["output"]
    v.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    after = tmp_path / "after.xml"
    r = runner.invoke(app, ["export-xml", str(v), "-o", str(after)])
    assert r.exit_code == 0, r.output
    a, b = _xml_levels(before), _xml_levels(after)
    assert b["nar2"] / a["nar2"] == pytest.approx(10 ** ((-6.0 - old_gain) / 20), rel=1e-3)
    assert {k: x for k, x in a.items() if k != "nar2"} == {k: x for k, x in b.items() if k != "nar2"}


def test_export_xml_ignores_match_gain_of_changed_source(project, first_render, tmp_path):
    """같은 id로 다른 원본을 쓰면 예전 원본의 음량 맞춤 이득을 쓰지 않고 알려 준다."""
    d = json.loads(project.read_text(encoding="utf-8"))
    clips = {c["id"]: c for c in d["audio_clips"]}
    clips["nar2"].update(source=clips["whoosh"]["source"], gain_db=-3.0)
    clips["nar2"].pop("duration", None)
    clips["nar2"].pop("source_in", None)
    v = project.parent / "source_change.json"
    v.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "changed.xml"
    r = runner.invoke(app, ["export-xml", str(v), "-o", str(out)])
    assert r.exit_code == 0, r.output
    assert _xml_levels(out)["nar2"] == pytest.approx(10 ** (-3.0 / 20), rel=1e-3)
    assert "nar2" in r.output and "다시 렌더" in r.output


# --------------------------------------------------------------------- 빈 역할·오버레이·검은 화면


def test_empty_roles_render(project, first_render):
    def no_audio(d):
        d["audio_clips"] = []
        d["scenes"][0].pop("audio_role")

    v = write_variant(project, "no_audio", no_audio)
    res = render(load_manifest(v), RenderOptions(**FAST), log=lambda s: None)
    assert res.qa.passed, "\n".join(res.qa.lines())
    assert res.master.integrated is None
    root = ET.parse(res.xml).getroot()
    tracks = root.findall("sequence/media/audio/track")
    assert len(tracks) == 4 and all(not t.findall("clipitem") for t in tracks)

    def dialogue_only(d):
        d["audio_clips"] = [c for c in d["audio_clips"] if c["role"] == "dialogue"]

    v2 = write_variant(project, "dialogue_only", dialogue_only)
    res2 = render(load_manifest(v2), RenderOptions(**FAST), log=lambda s: None)
    assert res2.qa.passed and json.loads(res2.report_path.read_text())["audio"]["ducked"] == []


def test_overlay_is_composited_after_grade(project, tmp_path):
    base = project.parent
    box = base / "overlays" / "opaque_box.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black@0.0:s=640x360:r=1,format=rgba",
                    "-vf", "drawbox=x=200:y=100:w=240:h=160:color=white@1:t=fill:replace=1", "-frames:v", "1", str(box)],
                   check=True)

    def mutate(d):
        d["scenes"] = [{"id": "p", "source": "media/사진 01.png", "duration": 1.0}]
        d["audio_clips"] = []
        d["color"] = {"lut": "luts/invert.cube", "lut_intensity": 1.0}
        d["overlays"] = [{"id": "box", "source": "overlays/opaque_box.png", "start": 0.0, "duration": 1.0}]

    v = write_variant(project, "overlay_after_grade", mutate)
    res = render(load_manifest(v), RenderOptions(**FAST, run_qa=False), log=lambda s: None)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(res.output), "-vf", "extractplanes=y", "-frames:v", "1",
                          "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    y_box = raw[180 * 640 + 320]
    assert y_box >= 230, y_box  # 흰 상자가 반전되지 않고 흰색(235 근처)으로 남아야 한다


def test_webm_alpha_overlay_keeps_background(project):
    def mutate(d):
        d["scenes"] = [{"id": "p", "source": "media/사진 01.png", "duration": 1.0}]
        d["audio_clips"] = []
        d["color"] = {}
        d["overlays"] = [{"id": "badge", "source": "overlays/badge.webm", "start": 0.0, "duration": 1.0}]

    v = write_variant(project, "webm_alpha", mutate)
    res = render(load_manifest(v), RenderOptions(**FAST, run_qa=False), log=lambda s: None)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "0.5", "-i", str(res.output), "-vf", "extractplanes=y",
                          "-frames:v", "1", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    outside = raw[200 * 640 + 100]   # 상자 밖: 사진이 보여야 한다(알파를 버리면 검게 덮임)
    inside = raw[50 * 640 + 530]     # 상자 안: 빨간 상자
    assert outside > 60, outside
    assert abs(inside - 90) < 25, inside  # 0xE84A3D의 BT.709 휘도 ≈ 90
    xml = res.xml.read_text(encoding="utf-8")
    assert "<alphatype>straight</alphatype>" in xml


def test_unintended_black_fails_and_allowlist_passes(project, first_render):
    black = project.parent / "media" / "black.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=640x360:r=30:d=2",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(black)], check=True)

    def mutate(d):
        d["scenes"] = [d["scenes"][1], {"id": "blk", "source": "media/black.mp4", "duration": 1.5}, d["scenes"][3]]
        d["audio_clips"] = [c for c in d["audio_clips"] if c["id"] in ("bgm", "room")]
        d["overlays"] = []

    v = write_variant(project, "black", mutate)
    res = render(load_manifest(v), RenderOptions(**FAST), log=lambda s: None)
    bad = [c for c in res.qa.checks if c.status == "FAIL"]
    assert [c.name for c in bad] == ["검은 화면"], "\n".join(res.qa.lines())

    m = load_manifest(v)
    m.qa.allow_black = [(3.0, 4.5)]
    assert run_qa(m, res.output).passed


# --------------------------------------------------------------------- 결정성·인코더


def test_render_is_deterministic(project, first_render):
    manifest, first, _ = first_render
    scenes_dir = manifest.cache_root / "scenes"
    before = {p.name: _sha(p) for p in scenes_dir.glob("*.mp4")}
    v = write_variant(project, "determinism", lambda d: None)
    again = render(load_manifest(v), RenderOptions(**FAST, use_cache=False, run_qa=False, export_xml=False), log=lambda s: None)
    after = {p.name: _sha(p) for p in scenes_dir.glob("*.mp4") if p.name in before}
    assert before == after  # 씬을 처음부터 다시 그려도 바이트까지 같다
    assert _framemd5(first.output, "v") == _framemd5(again.output, "v")
    w1 = first.output.parent / f"{first.output.stem}_work" / "master.wav"
    w2 = again.output.parent / f"{again.output.stem}_work" / "master.wav"
    assert _sha(w1) == _sha(w2)


def test_encoder_selection_falls_back():
    enc = select_encoder("auto")
    if nvenc_available():  # pragma: no cover - GPU가 있는 환경
        assert enc.name == "h264_nvenc"
    else:
        assert enc.name == "libx264" and "-crf" in enc.args
        with pytest.raises(FFmpegError):
            select_encoder("nvenc")
