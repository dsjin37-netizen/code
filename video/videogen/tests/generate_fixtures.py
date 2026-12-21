"""테스트용 합성 소스와 매니페스트를 만든다(ffmpeg lavfi만 사용, 외부 파일 없음).

    python tests/generate_fixtures.py <출력 폴더>

만드는 것
- media/scene_a.mp4      6s, 테스트 패턴 + 말소리 대용(1.3s 소리 / 0.7s 쉼) → 씬 원본 소리를 대화로 사용
- media/scene_b.mp4      5s, 소리 없음
- media/사진 01.png      한글·공백 파일명(경로 이스케이프·pathurl 검사)
- media/scene_c.mp4      4s
- audio/narration.wav    J컷 내레이션(소리 구간: 시작 후 0–1.3s, 2–3.3s, …)
- audio/music.wav        20s 화음(배경음악 대용)
- audio/whoosh.wav       0.35s 효과음
- audio/room.wav         환경음(브라운 노이즈)
- overlays/title.png     전체 화면 알파 PNG(하단 자막 띠)
- overlays/lower third.mov  알파 MOV(qtrle, HyperFrames 투명 렌더 대용)
- overlays/badge.webm    알파 WebM(VP9)
- luts/warm.cube, luts/invert.cube  시험용 LUT(직접 계산해 만든 것)
- manifest.json
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

W, H, FPS = 640, 360, 30
SR = 48000


def _ff(*args: str) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y", *args], check=True)


def write_cube(path: Path, fn, size: int = 17, title: str = "videogen test") -> None:
    lines = [f'TITLE "{title}"', f"LUT_3D_SIZE {size}"]
    for b in range(size):
        for g in range(size):
            for r in range(size):
                rr, gg, bb = fn(r / (size - 1), g / (size - 1), b / (size - 1))
                lines.append(f"{min(1, max(0, rr)):.6f} {min(1, max(0, gg)):.6f} {min(1, max(0, bb)):.6f}")
    path.write_text("\n".join(lines) + "\n", encoding="ascii")


def speechlike(expr_gate: str) -> str:
    # 220 Hz 기음 + 배음, 4 Hz 떨림. 소리 구간만 켠다(gate)
    return (
        f"(0.35*sin(2*PI*220*t)+0.15*sin(2*PI*440*t)+0.08*sin(2*PI*660*t))"
        f"*(0.75+0.25*sin(2*PI*4*t))*({expr_gate})"
    )


def generate(dest: Path) -> Path:
    dest = Path(dest)
    for sub in ("media", "audio", "overlays", "luts"):
        (dest / sub).mkdir(parents=True, exist_ok=True)

    gate = "lt(mod(t,2),1.3)"
    _ff("-f", "lavfi", "-i", f"testsrc2=size={W}x{H}:rate={FPS}:duration=6",
        "-f", "lavfi", "-i", f"aevalsrc='{speechlike(gate)}|{speechlike(gate)}':s={SR}:d=6",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-shortest", str(dest / "media/scene_a.mp4"))
    _ff("-f", "lavfi", "-i", f"testsrc=size={W}x{H}:rate={FPS}:duration=5",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", str(dest / "media/scene_b.mp4"))
    _ff("-f", "lavfi", "-i", f"mandelbrot=size={W}x{H}:rate=1", "-frames:v", "1", str(dest / "media/사진 01.png"))
    _ff("-f", "lavfi", "-i", f"smptehdbars=size={W}x{H}:rate={FPS}:duration=4",
        "-vf", "hue=H=2*PI*t/4", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
        str(dest / "media/scene_c.mp4"))

    _ff("-f", "lavfi", "-i", f"aevalsrc='{speechlike(gate)}':s={SR}:d=6", "-c:a", "pcm_s16le", str(dest / "audio/narration.wav"))
    chord = "0.2*sin(2*PI*261.63*t)+0.2*sin(2*PI*329.63*t)+0.2*sin(2*PI*392.0*t)"
    _ff("-f", "lavfi", "-i", f"aevalsrc='{chord}|{chord}':s={SR}:d=20", "-c:a", "pcm_s16le", str(dest / "audio/music.wav"))
    _ff("-f", "lavfi", "-i", f"anoisesrc=d=0.35:c=pink:a=0.5:r={SR}:seed=3",
        "-af", "afade=t=in:d=0.1,afade=t=out:st=0.15:d=0.2", "-c:a", "pcm_s16le", str(dest / "audio/whoosh.wav"))
    _ff("-f", "lavfi", "-i", f"anoisesrc=d=14:c=brown:a=0.05:r={SR}:seed=5", "-c:a", "pcm_s16le", str(dest / "audio/room.wav"))

    _ff("-f", "lavfi", "-i", f"color=c=black@0.0:s={W}x{H}:r=1,format=rgba",
        "-vf", "drawbox=x=40:y=280:w=560:h=50:color=white@0.85:t=fill:replace=1,drawbox=x=40:y=280:w=12:h=50:color=0xE8A33D@1:t=fill:replace=1",
        "-frames:v", "1", str(dest / "overlays/title.png"))
    _ff("-f", "lavfi", "-i", f"color=c=black@0.0:s={W}x{H}:r={FPS}:d=2,format=argb",
        "-vf", "drawbox=x=20:y=20:w=200:h=40:color=0x3DA0E8@0.9:t=fill:replace=1",
        "-c:v", "qtrle", "-pix_fmt", "argb", str(dest / "overlays/lower third.mov"))

    # 투명 WebM(VP9 알파). ffmpeg 기본 디코더는 알파를 버리므로 VideoGen이 libvpx-vp9 디코더를 지정해야 한다
    _ff("-f", "lavfi", "-i", f"color=c=black@0.0:s={W}x{H}:r={FPS}:d=1,format=rgba",
        "-vf", "drawbox=x=440:y=20:w=180:h=60:color=0xE84A3D@1:t=fill:replace=1",
        "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-b:v", "500k", str(dest / "overlays/badge.webm"))

    write_cube(dest / "luts/warm.cube", lambda r, g, b: (r * 1.08 + 0.04, g * 1.0 + 0.01, b * 0.85), title="videogen warm (test)")
    write_cube(dest / "luts/invert.cube", lambda r, g, b: (1 - r, 1 - g, 1 - b), title="videogen invert (test)")

    manifest = {
        "schema_version": "2.0",
        "project": {"name": "fixture 데모", "width": W, "height": H, "fps": FPS, "output": "output/final.mp4"},
        "color": {"lut": "luts/warm.cube", "lut_intensity": 0.6, "vignette": 0.3, "grain": {"strength": 4, "seed": 7}},
        "audio": {"target_lufs": -14.0, "true_peak_db": -1.0, "presets": "audio_presets.json"},
        "scenes": [
            {"id": "s01", "source": "media/scene_a.mp4", "source_in": 0.5, "duration": 4.0, "audio_role": "dialogue", "fade_in": 0.5},
            {"id": "s02", "source": "media/scene_b.mp4", "duration": 3.0, "color_override": {"exposure": 0.3, "saturation": 1.2}},
            {"id": "s03", "source": "media/사진 01.png", "duration": 2.5},
            {"id": "s04", "source": "media/scene_c.mp4", "duration": 2.5, "fade_out": 0.5},
        ],
        "audio_clips": [
            {"id": "nar2", "role": "dialogue", "source": "audio/narration.wav", "scene": "s03", "offset": -1.0, "duration": 4.0},
            {"id": "bgm", "role": "music", "source": "audio/music.wav", "fade_out": 1.0},
            {"id": "whoosh", "role": "sfx", "source": "audio/whoosh.wav", "scene": "s02", "offset": -0.2},
            {"id": "room", "role": "ambience", "source": "audio/room.wav", "duration": 12.0, "fade_in": 0.3, "fade_out": 0.5},
        ],
        "overlays": [
            {"id": "title", "source": "overlays/title.png", "start": 0.5, "duration": 3.0, "fade_in": 0.3, "fade_out": 0.3},
            {"id": "lower_third", "source": "overlays/lower third.mov", "start": 7.5, "duration": 2.0},
        ],
    }
    (dest / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    presets_src = Path(__file__).resolve().parents[1] / "config" / "audio_presets.json"
    (dest / "audio_presets.json").write_text(presets_src.read_text(encoding="utf-8"), encoding="utf-8")
    return dest / "manifest.json"


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    print(generate(Path(sys.argv[1])))
