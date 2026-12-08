"""FCP7 XML(xmeml v4) 내보내기.

Premiere Pro(파일 > 가져오기)와 DaVinci Resolve(파일 > 가져오기 > 타임라인)가 읽는 형식이다.
원본 소스를 그대로 가리키므로 편집기에서 컷을 다시 다듬을 수 있다.

트랙 배치(고정)
- V1: 씬(빈틈 없이 이어짐)        V2: 오버레이(그레이드 뒤 합성하는 그래픽)
- A1: 대화  A2: 음악  A3: 효과음  A4: 환경음   (Essential Sound 역할과 같은 순서)

옮겨 가는 것: 컷 위치·in/out, J/L컷 위치, 클립 음량(음량 맞춤 이득 + gain_db → Audio Levels).
옮겨 가지 않는 것: 컬러(LUT·보정·그레인), 덕킹·리미터, 페이드, 오버레이 위치·크기.
이것들은 MP4 렌더에만 들어간다(XML로 정확히 표현할 표준 방법이 없음).
"""

from __future__ import annotations

import math
import os
import re
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from urllib.parse import quote, unquote

from .. import ffmpeg as ff
from ..color.lumetri_pass import is_image
from ..schema.manifest import ROLES, TimelineManifest, frames_to_timecode

LEVEL_MAX = 3.98109  # Premiere Audio Levels 최대값(+12 dB)
VIDEO_TRACKS = 2
AUDIO_TRACKS = len(ROLES)

_WIN_DRIVE = re.compile(r"^[A-Za-z]:[\\/]")


def path_to_pathurl(path: str | os.PathLike) -> str:
    """절대 경로 → file://localhost/... (UTF-8 퍼센트 인코딩).

    POSIX: /home/a b/한글.mp4 → file://localhost/home/a%20b/%ED%95%9C%EA%B8%80.mp4
    Windows: C:\\영상\\a b.mp4 → file://localhost/C:/%EC%98%81%EC%83%81/a%20b.mp4
    """
    text = os.fspath(path)
    if _WIN_DRIVE.match(text):
        posix = PureWindowsPath(text).as_posix()        # C:/영상/a b.mp4
        drive, rest = posix[:2], posix[2:]
        return "file://localhost/" + drive + quote(rest, safe="/")
    p = PurePosixPath(Path(text).resolve().as_posix())
    return "file://localhost" + quote(str(p), safe="/")


def pathurl_to_path(url: str) -> str:
    prefix = "file://localhost"
    if url.startswith(prefix):
        rest = url[len(prefix):]
    elif url.startswith("file://"):
        rest = url[len("file://"):]
    else:
        raise ValueError(f"file:// URL이 아닙니다: {url}")
    rest = unquote(rest)
    if re.match(r"^/[A-Za-z]:/", rest):
        return rest[1:]
    return rest


def db_to_level(db: float) -> float:
    return min(LEVEL_MAX, 10 ** (db / 20.0))


@dataclass
class _FileRec:
    id: str
    path: Path
    info: ff.MediaInfo
    defined: bool = False


def _sub(parent: ET.Element, tag: str, text: str | int | float | None = None, **attrs) -> ET.Element:
    el = ET.SubElement(parent, tag, {k: str(v) for k, v in attrs.items()})
    if text is not None:
        el.text = str(text)
    return el


class Fcp7Writer:
    def __init__(self, manifest: TimelineManifest, clip_gains_db: dict[str, float] | None = None):
        self.m = manifest
        self.p = manifest.project
        self.gains = clip_gains_db or {}
        self.files: dict[str, _FileRec] = {}
        self.clip_counter = 0
        self.warnings: list[str] = []

    # -------------------------------------------------------------- 공통 조각

    def _rate(self, parent: ET.Element) -> None:
        r = _sub(parent, "rate")
        _sub(r, "timebase", self.p.timebase)
        _sub(r, "ntsc", "TRUE" if self.p.ntsc else "FALSE")

    def _file_rec(self, src: Path) -> _FileRec:
        key = str(src.resolve())
        if key not in self.files:
            info = ff.probe(src)
            self.files[key] = _FileRec(id=f"file-{len(self.files) + 1}", path=src.resolve(), info=info)
        return self.files[key]

    def _file_frames(self, rec: _FileRec, fallback: int) -> int:
        if is_image(rec.path):
            return max(fallback, 1)
        return max(1, self.p.frames(rec.info.duration_s))

    def _file_el(self, parent: ET.Element, rec: _FileRec, fallback_frames: int) -> None:
        if rec.defined:
            _sub(parent, "file", id=rec.id)
            return
        rec.defined = True
        f = _sub(parent, "file", id=rec.id)
        _sub(f, "name", rec.path.name)
        _sub(f, "pathurl", path_to_pathurl(rec.path))
        self._rate(f)
        _sub(f, "duration", self._file_frames(rec, fallback_frames))
        media = _sub(f, "media")
        info = rec.info
        if info.has_video:
            v = _sub(media, "video")
            sc = _sub(v, "samplecharacteristics")
            self._rate(sc)
            _sub(sc, "width", info.width)
            _sub(sc, "height", info.height)
            _sub(sc, "anamorphic", "FALSE")
            _sub(sc, "pixelaspectratio", "square")
            _sub(sc, "fielddominance", "none")
        if info.has_audio:
            a = _sub(media, "audio")
            sc = _sub(a, "samplecharacteristics")
            _sub(sc, "depth", 16)
            _sub(sc, "samplerate", info.audio_rate or self.p.sample_rate)
            _sub(a, "channelcount", info.audio_channels or 2)

    def _clipitem(self, track: ET.Element, *, name: str, src: Path, start: int, end: int, in_f: int,
                  media: str, alpha: bool = False, level: float | None = None) -> ET.Element:
        self.clip_counter += 1
        cid = f"clipitem-{self.clip_counter}"
        rec = self._file_rec(src)
        ci = _sub(track, "clipitem", id=cid)
        _sub(ci, "name", name)
        _sub(ci, "enabled", "TRUE")
        _sub(ci, "duration", self._file_frames(rec, in_f + (end - start)))
        self._rate(ci)
        _sub(ci, "start", start)
        _sub(ci, "end", end)
        _sub(ci, "in", in_f)
        _sub(ci, "out", in_f + (end - start))
        if alpha:
            _sub(ci, "alphatype", "straight")
        self._file_el(ci, rec, in_f + (end - start))
        if media == "audio":
            st = _sub(ci, "sourcetrack")
            _sub(st, "mediatype", "audio")
            _sub(st, "trackindex", 1)
            if level is not None:
                flt = _sub(ci, "filter")
                eff = _sub(flt, "effect")
                _sub(eff, "name", "Audio Levels")
                _sub(eff, "effectid", "audiolevels")
                _sub(eff, "effectcategory", "audiolevels")
                _sub(eff, "effecttype", "audiolevels")
                _sub(eff, "mediatype", "audio")
                prm = _sub(eff, "parameter")
                _sub(prm, "parameterid", "level")
                _sub(prm, "name", "Level")
                _sub(prm, "valuemin", 0)
                _sub(prm, "valuemax", LEVEL_MAX)
                _sub(prm, "value", f"{level:.5f}")
        return ci

    # -------------------------------------------------------------- 시퀀스

    def build(self) -> ET.ElementTree:
        m, p = self.m, self.p
        root = ET.Element("xmeml", version="4")
        seq = _sub(root, "sequence", id="sequence-1")
        _sub(seq, "uuid", str(uuid.uuid5(uuid.NAMESPACE_URL, f"videogen:{p.name}")))
        _sub(seq, "name", p.name)
        _sub(seq, "duration", m.total_frames)
        self._rate(seq)
        tc = _sub(seq, "timecode")
        self._rate(tc)
        _sub(tc, "string", frames_to_timecode(0, p.timebase))
        _sub(tc, "frame", 0)
        _sub(tc, "displayformat", "NDF")
        media = _sub(seq, "media")

        video = _sub(media, "video")
        fmt = _sub(video, "format")
        sc = _sub(fmt, "samplecharacteristics")
        self._rate(sc)
        _sub(sc, "width", p.width)
        _sub(sc, "height", p.height)
        _sub(sc, "anamorphic", "FALSE")
        _sub(sc, "pixelaspectratio", "square")
        _sub(sc, "fielddominance", "none")

        v1 = _sub(video, "track")
        scene_clip_ids: dict[str, str] = {}
        for slot in m.scene_slots():
            sc_item = slot.scene
            ci = self._clipitem(
                v1, name=sc_item.label or sc_item.id, src=m.resolve(sc_item.source),
                start=slot.start_frame, end=slot.end_frame, in_f=p.frames(sc_item.source_in), media="video",
            )
            scene_clip_ids[sc_item.id] = ci.get("id")
            if sc_item.color_override is not None or sc_item.fade_in or sc_item.fade_out or sc_item.baked_overlays:
                self.warnings.append(f"씬 {sc_item.id}: 보정·페이드·baked overlay는 XML에 들어가지 않습니다(MP4에만 적용)")
        _sub(v1, "enabled", "TRUE")
        _sub(v1, "locked", "FALSE")

        # 겹치는 클립은 한 트랙에 둘 수 없으므로 다음 레인(트랙)으로 보낸다.
        # 기본 트랙(V2, A1~A4)을 먼저 두고 넘친 레인은 그 뒤에 붙인다.
        ov_items = []
        for ov in sorted(m.overlays, key=lambda o: o.start):
            s = p.frames(ov.start)
            ov_items.append((s, s + p.frames(ov.duration), ov))
        ov_lanes = _assign_lanes(ov_items)
        for lane_no, lane in enumerate(ov_lanes or [[]]):
            tr = _sub(video, "track")
            if lane_no > 0:
                self.warnings.append(f"겹치는 오버레이가 있어 V{lane_no + 2} 트랙을 더 만들었습니다")
            for s, e, ov in lane:
                src = m.resolve(ov.source)
                info = self._file_rec(src).info
                self._clipitem(tr, name=ov.id, src=src, start=s, end=e,
                               in_f=p.frames(ov.source_in), media="video", alpha=ff.has_alpha(info))
                if ov.x or ov.y or ov.width:
                    self.warnings.append(f"오버레이 {ov.id}: 위치·크기는 XML에 들어가지 않습니다(화면 가운데 원래 크기로 놓임)")
            _sub(tr, "enabled", "TRUE")
            _sub(tr, "locked", "FALSE")

        audio = _sub(media, "audio")
        _sub(audio, "numOutputChannels", 2)
        afmt = _sub(audio, "format")
        asc = _sub(afmt, "samplecharacteristics")
        _sub(asc, "depth", 16)
        _sub(asc, "samplerate", p.sample_rate)

        total = m.total_frames
        items_by_role: dict[str, list] = {r: [] for r in ROLES}
        for clip in m.effective_audio_clips():
            src = m.resolve(clip.source)
            start_s = m.clip_start(clip)
            start = p.frames(start_s)
            if abs(start_s * float(p.fps_fraction) - start) > 1e-3:
                self.warnings.append(f"오디오 {clip.id}: 시작 {start_s:.4f}s를 가장 가까운 프레임({start})으로 맞췄습니다")
            if clip.duration is not None:
                length = p.frames(clip.duration)
            else:
                length = p.frames(max(0.0, self._file_rec(src).info.duration_s - clip.source_in))
            end = min(total, start + length)
            if end > start:
                items_by_role[clip.role].append((start, end, clip))
        lanes_by_role = {r: _assign_lanes(sorted(items_by_role[r], key=lambda t: t[0])) for r in ROLES}
        order = [(r, 0) for r in ROLES]
        order += [(r, i) for r in ROLES for i in range(1, len(lanes_by_role[r]))]
        for role, lane_no in order:
            lanes = lanes_by_role[role]
            lane = lanes[lane_no] if lane_no < len(lanes) else []
            tr = _sub(audio, "track")
            if lane_no > 0:
                self.warnings.append(f"겹치는 {role} 클립이 있어 오디오 트랙을 하나 더 만들었습니다")
            for start, end, clip in lane:
                # 렌더에서 구한 최종 이득(음량 맞춤 + gain_db)이 있으면 그것을, 없으면 gain_db만 쓴다.
                gain_db = self.gains[clip.id] if clip.id in self.gains else clip.gain_db
                if gain_db > 20 * math.log10(LEVEL_MAX):
                    self.warnings.append(f"오디오 {clip.id}: 이득 {gain_db:.1f}dB가 Premiere 한도(+12dB)를 넘어 +12dB로 적었습니다")
                ci = self._clipitem(tr, name=clip.id, src=m.resolve(clip.source), start=start, end=end,
                                    in_f=p.frames(clip.source_in), media="audio", level=db_to_level(gain_db))
                if clip.embedded and clip.scene in scene_clip_ids:
                    self._link(ci, scene_clip_ids[clip.scene])
            _sub(tr, "enabled", "TRUE")
            _sub(tr, "locked", "FALSE")
        self._fill_links(root)
        return ET.ElementTree(root)

    # 씬 영상과 원본 소리를 묶는다(<link>). 위치(clipindex)는 트랙이 다 만들어진 뒤 채운다.
    def _link(self, audio_ci: ET.Element, video_id: str) -> None:
        audio_ci.set("_link_video", video_id)

    def _fill_links(self, root: ET.Element) -> None:
        position: dict[str, tuple[str, int, int]] = {}
        media = root.find("sequence/media")
        for mt in ("video", "audio"):
            for ti, track in enumerate(media.find(mt).findall("track"), start=1):
                for ci_idx, ci in enumerate(track.findall("clipitem"), start=1):
                    position[ci.get("id")] = (mt, ti, ci_idx)
        for ci in root.iter("clipitem"):
            vid = ci.attrib.pop("_link_video", None)
            if not vid:
                continue
            for target in (vid, ci.get("id")):
                mt, ti, idx = position[target]
                ln = _sub(ci, "link")
                _sub(ln, "linkclipref", target)
                _sub(ln, "mediatype", mt)
                _sub(ln, "trackindex", ti)
                _sub(ln, "clipindex", idx)
            vci = next(c for c in root.iter("clipitem") if c.get("id") == vid)
            for target in (vid, ci.get("id")):
                mt, ti, idx = position[target]
                ln = _sub(vci, "link")
                _sub(ln, "linkclipref", target)
                _sub(ln, "mediatype", mt)
                _sub(ln, "trackindex", ti)
                _sub(ln, "clipindex", idx)


def _assign_lanes(items: list[tuple[int, int, object]]) -> list[list[tuple[int, int, object]]]:
    """시작 순으로 정렬된 (start, end, item)을 겹치지 않는 레인들로 나눈다(첫 번째 맞는 레인에 넣음)."""
    lanes: list[list[tuple[int, int, object]]] = []
    for it in items:
        for lane in lanes:
            if lane[-1][1] <= it[0]:
                lane.append(it)
                break
        else:
            lanes.append([it])
    return lanes


def export_fcp7_xml(manifest: TimelineManifest, out: Path, clip_gains_db: dict[str, float] | None = None) -> list[str]:
    """XML을 쓰고 경고 목록을 돌려준다.

    clip_gains_db: 렌더에서 구한 클립별 최종 이득(음량 맞춤 + gain_db). 없으면 gain_db만 쓴다.
    """
    writer = Fcp7Writer(manifest, clip_gains_db)
    tree = writer.build()
    ET.indent(tree, space="  ")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    body = ET.tostring(tree.getroot(), encoding="unicode")
    out.write_text('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n' + body + "\n", encoding="utf-8")
    return writer.warnings
