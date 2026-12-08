"""FCP7 XML QA: 구조·시간 일관성·파일 참조를 편집기에 넣기 전에 검사한다.

Premiere·Resolve는 XML이 조금만 어긋나도 "일부 클립을 가져오지 못했습니다"만 띄우고 넘어가므로,
여기서 먼저 잡는다.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from ..export.fcp7_xml import LEVEL_MAX, pathurl_to_path
from ..schema.manifest import ROLES, TimelineManifest
from . import QAReport


def _int(el: ET.Element | None, tag: str) -> int | None:
    if el is None:
        return None
    child = el.find(tag)
    if child is None or child.text is None:
        return None
    try:
        return int(child.text.strip())
    except ValueError:
        return None


def check_xml(manifest: TimelineManifest, xml_path: Path, *, check_files: bool = True) -> QAReport:
    rep = QAReport(f"XML QA: {Path(xml_path).name}")
    p = manifest.project
    try:
        raw = Path(xml_path).read_text(encoding="utf-8")
        root = ET.fromstring(raw)
    except (OSError, ET.ParseError) as exc:
        rep.add("XML 파싱", "FAIL", str(exc))
        return rep
    rep.add("XML 파싱", "PASS", "UTF-8 XML로 읽힘")

    ok_root = root.tag == "xmeml" and root.get("version") == "4" and "<!DOCTYPE xmeml>" in raw
    rep.add("루트", "PASS" if ok_root else "FAIL", f"<{root.tag} version={root.get('version')}>, DOCTYPE {'있음' if '<!DOCTYPE xmeml>' in raw else '없음'}")

    seqs = root.findall("sequence")
    if len(seqs) != 1:
        rep.add("시퀀스", "FAIL", f"sequence가 {len(seqs)}개입니다(1개여야 함)")
        return rep
    seq = seqs[0]
    tb = _int(seq.find("rate"), "timebase")
    ntsc = (seq.findtext("rate/ntsc") or "").strip().upper() == "TRUE"
    rate_ok = tb == p.timebase and ntsc == p.ntsc
    rep.add("프레임레이트", "PASS" if rate_ok else "FAIL", f"timebase {tb}, ntsc {ntsc} (기대 {p.timebase}, {p.ntsc})")
    dur = _int(seq, "duration")
    rep.add("시퀀스 길이", "PASS" if dur == manifest.total_frames else "FAIL", f"{dur}프레임 (기대 {manifest.total_frames})", dur, manifest.total_frames)

    vtracks = seq.findall("media/video/track")
    atracks = seq.findall("media/audio/track")
    vt_ok = len(vtracks) >= 2
    at_ok = len(atracks) >= len(ROLES)
    rep.add("트랙 구성", "PASS" if vt_ok and at_ok else "FAIL",
            f"영상 V{len(vtracks)} / 오디오 A{len(atracks)} (기본 V2 / A{len(ROLES)}: V1 씬, V2 오버레이, "
            + ", ".join(f"A{i + 1} {r}" for i, r in enumerate(ROLES)) + ")",
            {"video": len(vtracks), "audio": len(atracks)}, {"video": 2, "audio": len(ROLES)})

    # 클립 시간
    bad_time: list[str] = []
    all_ids: set[str] = set()
    for track in vtracks + atracks:
        prev_end = None
        for ci in track.findall("clipitem"):
            cid = ci.get("id") or "?"
            if cid in all_ids:
                bad_time.append(f"{cid}: id 중복")
            all_ids.add(cid)
            s, e, i, o = (_int(ci, t) for t in ("start", "end", "in", "out"))
            if None in (s, e, i, o):
                bad_time.append(f"{cid}: start/end/in/out 누락")
                continue
            if not (0 <= s < e <= (dur or 0)):
                bad_time.append(f"{cid}: start {s}, end {e}가 시퀀스 범위를 벗어남")
            if o - i != e - s or i < 0:
                bad_time.append(f"{cid}: out−in({o - i}) ≠ end−start({e - s})")
            if prev_end is not None and s < prev_end:
                bad_time.append(f"{cid}: 같은 트랙의 앞 클립과 겹침")
            prev_end = e
    rep.add("클립 시간", "FAIL" if bad_time else "PASS", "; ".join(bad_time[:6]) or f"클립 {len(all_ids)}개 모두 일관됨")

    # V1 씬: 0부터 끝까지 빈틈 없이
    v1 = vtracks[0].findall("clipitem") if vtracks else []
    cursor, v1_bad = 0, []
    for ci in v1:
        s, e = _int(ci, "start"), _int(ci, "end")
        if s != cursor:
            v1_bad.append(f"{ci.get('id')}: start {s} (기대 {cursor})")
        cursor = e or cursor
    if cursor != dur:
        v1_bad.append(f"V1 끝 {cursor} ≠ 시퀀스 길이 {dur}")
    if len(v1) != len(manifest.scenes):
        v1_bad.append(f"V1 클립 {len(v1)}개 ≠ 씬 {len(manifest.scenes)}개")
    rep.add("V1 연속성", "FAIL" if v1_bad else "PASS", "; ".join(v1_bad) or "씬이 빈틈·겹침 없이 이어짐")

    # 파일 정의·참조
    defined: set[str] = set()
    file_bad: list[str] = []
    missing: list[str] = []
    for f in root.iter("file"):
        fid = f.get("id")
        if fid is None:
            file_bad.append("id 없는 file")
            continue
        url = f.findtext("pathurl")
        if url is not None:
            if fid in defined:
                file_bad.append(f"{fid}: 두 번 정의됨")
            defined.add(fid)
            if check_files:
                try:
                    if not Path(pathurl_to_path(url.strip())).exists():
                        missing.append(url.strip())
                except ValueError as exc:
                    file_bad.append(str(exc))
        elif fid not in defined:
            file_bad.append(f"{fid}: 정의보다 참조가 먼저 나옴(Premiere는 첫 등장에서 전체 정의를 요구)")
    rep.add("파일 정의 순서", "FAIL" if file_bad else "PASS", "; ".join(file_bad[:5]) or f"파일 {len(defined)}개, 첫 등장에서 정의")
    if check_files:
        rep.add("파일 경로", "FAIL" if missing else "PASS",
                ("없는 파일: " + ", ".join(missing[:3])) if missing else "모든 pathurl이 실제 파일을 가리킴")

    # 오디오 클립 위치(매니페스트와 1프레임 이내)
    expected = {c.id: p.frames(manifest.clip_start(c)) for c in manifest.effective_audio_clips()}
    pos_bad = []
    found = 0
    for track in atracks:
        for ci in track.findall("clipitem"):
            name = ci.findtext("name")
            if name in expected:
                found += 1
                s = _int(ci, "start")
                if s is None or abs(s - expected[name]) > 1:
                    pos_bad.append(f"{name}: {s} (기대 {expected[name]})")
    rep.add("오디오 위치(J/L컷)", "FAIL" if pos_bad else "PASS",
            "; ".join(pos_bad) or f"오디오 클립 {found}개가 매니페스트 위치와 일치")

    lv_bad = []
    for prm in root.iter("parameter"):
        if (prm.findtext("parameterid") or "") == "level":
            try:
                v = float(prm.findtext("value") or "nan")
            except ValueError:
                v = float("nan")
            if not (0 <= v <= LEVEL_MAX + 1e-6):
                lv_bad.append(str(v))
    rep.add("Audio Levels 범위", "FAIL" if lv_bad else "PASS", ("범위 밖: " + ", ".join(lv_bad)) if lv_bad else f"0~{LEVEL_MAX}")

    link_bad = [ln.findtext("linkclipref") for ln in root.iter("link") if ln.findtext("linkclipref") not in all_ids]
    rep.add("링크", "FAIL" if link_bad else "PASS", ("없는 clipitem 참조: " + ", ".join(link_bad)) if link_bad else "씬 영상·원본 소리 링크가 모두 유효")
    return rep
