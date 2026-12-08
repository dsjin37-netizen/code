"""매니페스트 스키마·타임라인 규칙(렌더 없이 빠르게)."""

from __future__ import annotations

import copy

import pytest
from pydantic import ValidationError

from videogen.schema.manifest import TimelineManifest

BASE = {
    "project": {"name": "t", "width": 640, "height": 360, "fps": 30},
    "scenes": [
        {"id": "a", "source": "a.mp4", "duration": 2.0},
        {"id": "b", "source": "b.mp4", "duration": 1.5},
    ],
}


def make(**patch) -> dict:
    d = copy.deepcopy(BASE)
    for k, v in patch.items():
        d[k] = v
    return d


def test_contiguous_start_is_computed():
    m = TimelineManifest.model_validate(BASE)
    slots = m.scene_slots()
    assert [s.start_frame for s in slots] == [0, 60]
    assert m.total_frames == 105
    assert m.total_duration == pytest.approx(3.5)


def test_overlap_and_gap_are_errors():
    d = make()
    d["scenes"][1]["start"] = 1.9
    with pytest.raises(ValidationError, match="겹칩니다"):
        TimelineManifest.model_validate(d)
    d["scenes"][1]["start"] = 2.1
    with pytest.raises(ValidationError, match="빈틈"):
        TimelineManifest.model_validate(d)
    d["scenes"][1]["start"] = 2.0
    TimelineManifest.model_validate(d)


def test_duration_must_be_on_frame_boundary():
    d = make()
    d["scenes"][0]["duration"] = 2.01  # 60.3프레임
    with pytest.raises(ValidationError, match="프레임 경계"):
        TimelineManifest.model_validate(d)


def test_ntsc_rate():
    d = make()
    d["project"]["fps"] = 29.97
    d["scenes"] = [{"id": "a", "source": "a.mp4", "duration": 1001 / 30000 * 90}]
    m = TimelineManifest.model_validate(d)
    assert m.total_frames == 90 and m.project.ntsc and m.project.timebase == 30


def test_jcut_is_anchored_once():
    d = make(audio_clips=[{"id": "n", "role": "dialogue", "source": "n.wav", "scene": "b", "offset": -0.5}])
    m = TimelineManifest.model_validate(d)
    assert m.clip_start(m.audio_clips[0]) == pytest.approx(1.5)  # 씬 b 시작 2.0 − 0.5


def test_jcut_before_zero_is_error():
    d = make(audio_clips=[{"id": "n", "role": "dialogue", "source": "n.wav", "scene": "a", "offset": -0.1}])
    with pytest.raises(ValidationError, match="0보다 앞"):
        TimelineManifest.model_validate(d)


def test_unknown_anchor_and_role():
    d = make(audio_clips=[{"id": "n", "role": "dialogue", "source": "n.wav", "scene": "zzz"}])
    with pytest.raises(ValidationError, match="없는 씬"):
        TimelineManifest.model_validate(d)
    d = make(audio_clips=[{"id": "n", "role": "voice", "source": "n.wav"}])
    with pytest.raises(ValidationError):
        TimelineManifest.model_validate(d)


def test_duplicate_ids_and_reserved_suffix():
    d = make(audio_clips=[{"id": "a", "role": "music", "source": "m.wav"}])
    with pytest.raises(ValidationError, match="id가 겹치"):
        TimelineManifest.model_validate(d)
    d = make(audio_clips=[{"id": "x__src", "role": "music", "source": "m.wav"}])
    with pytest.raises(ValidationError, match="예약어"):
        TimelineManifest.model_validate(d)


def test_dialogue_cannot_be_ducked():
    d = make(audio={"ducking": {"targets": ["dialogue"]}})
    with pytest.raises(ValidationError, match="덕킹"):
        TimelineManifest.model_validate(d)


def test_unknown_field_is_rejected():
    d = make()
    d["scenes"][0]["colour"] = {}
    with pytest.raises(ValidationError):
        TimelineManifest.model_validate(d)


def test_embedded_audio_becomes_clip_and_black_allowlist(tmp_path):
    d = make()
    d["scenes"][0].update(audio_role="dialogue", fade_in=0.5)
    d["scenes"][1].update(fade_out=0.25)
    d["qa"] = {"allow_black": [[0.0, 0.1]]}
    m = TimelineManifest.model_validate(d)
    m.set_base_dir(tmp_path)
    clips = m.effective_audio_clips()
    assert clips[0].id == "a__src" and clips[0].embedded and clips[0].duration == 2.0
    assert m.allowed_black_ranges() == [(0.0, 0.1), (0.0, 0.5), (3.25, 3.5)]
    assert m.resolve("media/x.mp4") == (tmp_path / "media/x.mp4").resolve()
