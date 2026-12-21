# VideoGen v2 — 코드 기반 영상 마감 파이프라인

JSON 매니페스트 하나로 영상 한 편을 기술하면, 컷 편집·역할별 오디오 처리·전체 컬러 보정을 거쳐 MP4를 만들고, Premiere Pro·DaVinci Resolve에서 다시 열 수 있는 FCP7 XML과 자동 QA 보고서를 함께 낸다.

Premiere Pro의 작업 구조 네 가지를 ffmpeg 위에 옮겼다. Premiere의 코드나 파일을 쓰지 않았고, 같은 **역할 분담과 순서**를 따랐다.

| Premiere Pro | VideoGen | 같은 점 | 다른 점 |
|---|---|---|---|
| 렌더 미리보기 파일 | 씬 해시 캐시 | 바뀐 구간만 다시 렌더 | 씬 단위. 키는 원본 파일 **내용**의 해시라 파일을 옮겨도 유지 |
| Essential Sound | 역할 4개(대화·음악·효과음·환경음) | 역할별 기본 처리, 음량 자동 일치, 대화 아래 음악 자동 덕킹 | 프리셋은 ffmpeg 필터(JSON으로 수정) |
| 내보내기 음량 정규화 | 마스터링 | 목표 LUFS·트루 피크 | 측정 → 정적 이득 → 4배 오버샘플 리미터를 최대 4번 반복 |
| Lumetri(기본 교정 → Creative → 비네트) | 씬 보정 + 글로벌 패스 | 같은 순서, LUT 강도(Intensity) | Lumetri와 같은 색이 나오지는 않는다. LUT은 .cube 파일 |
| FCP7 XML 내보내기 | `export-xml` | 컷·J/L컷·클립 음량 | 컬러·덕킹·페이드는 MP4에만 들어간다 |

```
manifest.json ─┬─ 씬 렌더(해시 캐시) ─ 이어 붙이기 ─ 글로벌 컬러 패스 ─ 오버레이 합성 ─┐
               └─ 클립 준비(해시 캐시) ─ 역할별 버스·덕킹 ─ 마스터링 ─────────────────┴─ final.mp4
                                                                              ├─ final.xml (FCP7)
                                                                              ├─ final.qa.json
                                                                              └─ final_work/stems/*.wav
```

## 설치

필요한 것: Python 3.11 이상, FFmpeg 6.1 이상(이 저장소에서는 6.1.1로 시험), [uv](https://docs.astral.sh/uv/).

Windows (PowerShell):

```powershell
winget install astral-sh.uv
winget install Gyan.FFmpeg          # 설치 뒤 새 터미널을 열어 ffmpeg -version 확인
cd video\videogen
uv venv
uv pip sync requirements.lock       # 해시가 고정된 의존성만 설치
uv pip install --no-deps -e .
.venv\Scripts\videogen --help
```

macOS / Linux:

```bash
cd video/videogen
uv venv && uv pip sync requirements.lock && uv pip install --no-deps -e .
.venv/bin/videogen --help
```

ffmpeg가 PATH에 없으면 `VIDEOGEN_FFMPEG`, `VIDEOGEN_FFPROBE` 환경 변수에 실행 파일 경로를 적는다.

## 빠르게 해 보기

테스트용 합성 소스(12초, 씬 4개, 오디오 5개, 오버레이 2개)로 전체 흐름을 돌려 본다. 네트워크가 필요 없다.

```bash
.venv/bin/python tests/generate_fixtures.py demo      # demo/ 는 git에 올라가지 않는다
.venv/bin/videogen render demo/manifest.json
```

처음에는 씬이 모두 `MISS`, 같은 명령을 다시 하면 모두 `HIT`이다. `demo/manifest.json`에서 씬 하나의 `color_override` 값을 바꾸고 다시 렌더하면 그 씬 하나만 `MISS`가 된다.

```
1/5 씬 렌더 (해시 캐시)
  [MISS] s01              120프레임  c2f3053f6884    0.6s
  [MISS] s02               90프레임  22598e2f472f    0.5s
  ...
  마스터: -14.0 LUFS, -1.60 dBTP (이득 +7.30 dB, 반복 2회)
...
완료: 9.8s · 씬 캐시 HIT 0 / MISS 4 · QA PASS
```

## 명령

| 명령 | 하는 일 |
|---|---|
| `videogen render M.json` | MP4 렌더 → FCP7 XML → QA. 옵션: `--encoder auto\|nvenc\|x264`, `--quality 17`, `--preset`, `--no-cache`, `--no-xml`, `--no-qa`, `-o 출력.mp4` |
| `videogen export-xml M.json` | 렌더 없이 XML만. 앞서 렌더한 보고서가 있으면 그때 구한 음량 맞춤 이득에 지금 `gain_db`를 더한다. 렌더 뒤에 원본·구간·프리셋이 바뀐 클립은 `gain_db`만 넣고 다시 렌더하라고 알려 준다 |
| `videogen verify M.json` | 이미 렌더한 MP4(와 XML)를 다시 검사. `--json`으로 기계용 출력 |
| `videogen cache-stats M.json` | 캐시 항목·용량, 마지막 렌더의 씬별 HIT/MISS. `--clear`로 비움 |
| `videogen validate M.json` | 매니페스트 규칙과 파일 존재만 확인(렌더 안 함) |

종료 코드: 0 성공, 1 QA 실패, 2 입력·실행 오류. 다른 도구나 에이전트가 결과를 판단할 때 이 값을 쓴다.

인코더: `auto`는 NVENC로 3프레임을 실제로 인코딩해 보고 성공할 때만 `h264_nvenc`를 쓰고, 아니면 `libx264`(CRF 17)로 간다. 드라이버가 없어도 목록에는 NVENC가 나오는 경우가 있어서 목록만 보지 않는다.

## 출력

`project.output`이 `output/final.mp4`라면:

| 파일 | 내용 |
|---|---|
| `output/final.mp4` | H.264 yuv420p BT.709, AAC. 업로드용 |
| `output/final.xml` | FCP7 XML(xmeml v4). Premiere·Resolve에서 다시 편집 |
| `output/final.report.json` | 캐시 HIT/MISS, 클립별 측정 음량과 적용 이득, 마스터 음량, 경고 |
| `output/final.qa.json` | QA 항목별 결과 |
| `output/final_work/stems/` | 역할별 스템 WAV(덕킹 뒤). 다른 편집기에서 소리만 다시 섞을 때 |
| `.videogen_cache/` | 씬 MP4·오디오 클립 캐시. 지워도 다시 만들어진다 |

## 매니페스트

형식 예시는 `examples/manifest.example.json`(미디어 파일은 직접 넣는다). 상대 경로는 모두 **매니페스트 파일이 있는 폴더 기준**이다. 모르는 키를 쓰면 오류로 알려 준다(오타 방지).

```json
{
  "schema_version": "2.0",
  "project": {"name": "강의 1편", "width": 1920, "height": 1080, "fps": 30, "output": "output/final.mp4"},
  "color": {"lut": "config/luts/my-look.cube", "lut_intensity": 0.6, "vignette": 0.2, "grain": {"strength": 4, "seed": 7}},
  "audio": {"target_lufs": -14, "true_peak_db": -1, "presets": "config/audio_presets.json"},
  "scenes": [
    {"id": "intro", "source": "media/intro.mp4", "duration": 4.0, "fade_in": 0.5},
    {"id": "talk", "source": "media/talk.mp4", "source_in": 12.0, "duration": 30.0, "audio_role": "dialogue",
     "color_override": {"exposure": 0.3, "temperature": 5600}}
  ],
  "audio_clips": [
    {"id": "nar", "role": "dialogue", "source": "audio/nar.wav", "scene": "talk", "offset": -0.5},
    {"id": "bgm", "role": "music", "source": "audio/bgm.mp3", "fade_out": 2.0}
  ],
  "overlays": [
    {"id": "title", "source": "overlays/title.mov", "start": 0.5, "duration": 3.0}
  ]
}
```

### 시간 규칙

- 시간은 초 단위. 씬 길이는 프레임 경계에 맞아야 한다(30fps면 1/30초 단위). 29.97fps처럼 NTSC 레이트는 `1001/30000 × 프레임 수`로 적는다.
- 씬은 V1에 빈틈·겹침 없이 이어진다. `start`를 비우면 자동 계산, 적으면 계산값과 다를 때 "겹칩니다"/"빈틈" 오류가 난다. 검은 화면이 필요하면 검은 씬을 넣고 `qa.allow_black`에 적는다.
- **J컷·L컷**: 오디오 클립을 씬에 고정한다. 시작 시각 = 씬 시작 + `offset`. `offset`이 음수면 J컷(소리가 먼저), 씬 끝을 넘겨 길게 두면 L컷. J/L을 나타내는 방법은 이것 하나뿐이라 두 번 적용될 일이 없다. `scene`을 비우면 `offset`은 타임라인 0초 기준이다.
- 씬 원본의 소리를 쓰려면 씬에 `audio_role`을 적는다. 내부에서 `<씬id>__src` 오디오 클립이 되고, XML에서는 영상과 링크된다.

### 필드

| 위치 | 필드 | 기본값 | 설명 |
|---|---|---|---|
| project | `width`, `height` | 1920, 1080 | 짝수 |
| | `fps` | 30 | 23.976, 24, 25, 29.97, 30, 50, 59.94, 60 |
| | `sample_rate` | 48000 | 44100 또는 48000 |
| | `output`, `cache_dir`, `audio_bitrate` | `output/final.mp4`, `.videogen_cache`, `256k` | |
| scenes[] | `source`, `source_in`, `duration` | | 영상 또는 이미지(png·jpg 등) |
| | `audio_role`, `audio_gain_db` | 없음, 0 | 원본 소리를 이 역할로 사용 |
| | `color_override` | 없음 | `exposure`(스톱), `contrast`, `brightness`, `saturation`, `gamma`, `temperature`(K, 6500 중립) |
| | `fade_in`, `fade_out` | 0 | 검은 화면에서/으로. QA가 자동으로 허용 구간으로 본다 |
| | `baked_overlays[]` | | 씬과 함께 보정·캐시되는 합성 소스(시각은 씬 시작 기준) |
| audio_clips[] | `role` | | `dialogue`, `music`, `sfx`, `ambience` |
| | `scene`, `offset` | 없음, 0 | 위 J/L컷 규칙 |
| | `source_in`, `duration` | 0, 원본 끝까지 | 비우면 타임라인 끝에서 자른다 |
| | `gain_db`, `fade_in`, `fade_out`, `loudness_match` | 0, 0, 0, true | `gain_db`는 음량 맞춤 뒤에 더한다 |
| overlays[] | `source`, `start`, `duration`, `source_in` | | 알파 MOV·WebM·PNG. 그레이드 **뒤**에 합성 |
| | `x`, `y`, `width`, `fade_in`, `fade_out` | 0, 0, 원래 크기 | |
| color | `lut`, `lut_intensity` | 없음, 1.0 | `.cube`. 결과 = LUT × 강도 + 원본 × (1 − 강도) |
| | `adjust` | | 위 `color_override`와 같은 항목을 전체에 |
| | `vignette` | 0 | 0~1 |
| | `grain.strength`, `grain.seed`, `grain.temporal` | 0, 1234, true | 휘도에만. 같은 seed면 같은 결과 |
| audio | `target_lufs`, `true_peak_db` | −14, −1 | 유튜브 기준 −14 LUFS |
| | `presets` | 내장값 | `config/audio_presets.json` 형식 |
| | `ducking` | 켜짐 | `targets`(music, ambience), `threshold_db` −30, `ratio` 6, `attack_ms` 20, `release_ms` 400 |
| qa | `allow_black` | [] | 의도한 검은 구간 `[[시작, 끝], ...]` |
| | `black_min_duration`, `black_pixel_threshold` | 0.5, 0.10 | blackdetect 기준 |
| | `loudness_tolerance_lu`, `true_peak_tolerance_db` | 1.0, 0.3 | |

## 오디오 처리

1. **클립 준비**: 클립마다 48kHz 스테레오로 맞추고 역할 프리셋 필터를 건다. 그 뒤 통합 음량(EBU R128)을 재서 역할 목표에 맞는 **고정 이득 하나**를 정한다. 클립 안에서 음량을 계속 바꾸는 동적 정규화(loudnorm 1패스)는 쓰지 않는다. 0.4초보다 짧아 통합 음량을 못 재는 효과음은 RMS로 대신 잰다. 무음은 키우지 않는다.

   | 역할 | 목표 | 기본 필터 |
   |---|---|---|
   | 대화 | −20 LUFS | 고역 통과 80Hz, 잡음 감소, 3kHz +2dB, 압축 3:1 |
   | 음악 | −26 LUFS | 고역 통과 30Hz |
   | 효과음 | −22 LUFS | 없음 |
   | 환경음 | −34 LUFS | 60Hz~12kHz |

   역할 사이의 상대 음량이 이 표로 정해지고, 전체 음량은 3단계에서 맞춘다. 바꾸려면 `config/audio_presets.json`을 복사해 고치고 `audio.presets`에 경로를 적는다. 필터는 허용 목록(`highpass`, `lowpass`, `equalizer`, `acompressor`, `afftdn`, `anlmdn`, `deesser`, `agate` 등) 안에서만 쓸 수 있다.
2. **버스와 덕킹**: 역할별로 클립을 합친 뒤, 음악·환경음 버스를 대화 버스로 사이드체인 압축한다. 테스트 소스에서 대화 중 음악은 −39.1 dBFS(RMS)로, 대화가 끝나고 0.4초 뒤 구간(−28.2 dBFS)보다 약 11dB 낮았다.
3. **마스터링**: 전체를 재서 목표까지 고정 이득 → 4배 업샘플 → 리미터(`alimiter`, 자동 레벨 끔, 지연 보정 켬) → 48kHz. 다시 재서 어긋나면 이득·상한을 고쳐 최대 4번 반복한다. AAC 인코딩에서 피크가 조금 올라가므로 상한을 목표보다 0.5dB 낮게 둔다.

## 컬러 처리

- **씬 보정**(`color_override`): 씬 렌더 안에서 적용되고 캐시에 들어간다. 노출·색온도는 RGB(float)에서, 대비·채도·감마는 YUV에서 처리한다.
- **글로벌 패스**: 이어 붙인 타임라인 전체에 한 번. 순서는 LUT(강도 섞기) → 조정 → 비네트 → 그레인. 그레인은 휘도에만 넣는다(색 채널에 넣으면 색 얼룩이 된다).
- **오버레이**: 그레이드가 끝난 뒤 합성한다. 자막·로고에 LUT·비네트·그레인이 묻지 않는다.
- **색 공간**: 중간 파일과 결과는 BT.709 limited 범위로 태그한다. RGB로 들어가고 나올 때 행렬을 bt709로 지정한다(자동 변환에 맡기면 BT.601 행렬이 쓰여 색이 조금 틀어진다). 태그 없는 원본은 높이 720 이상이면 BT.709, 아니면 BT.601로 본다.
- **LUT 파일**: `config/luts/`에 둔다. 이 폴더의 `.cube`는 git에 올라가지 않는다. Premiere에 들어 있는 Lumetri Look 같은 Adobe 파일은 라이선스가 Adobe에 있으므로 이 저장소에 복사하지 않는다. 직접 만들었거나 재배포가 허용된 LUT만 쓴다.

## 씬 캐시

씬을 그리는 데 영향을 주는 값만 키에 넣는다: 원본 파일 **내용** 해시, in·길이(프레임), 보정값, 페이드, baked overlay(파일 해시 포함), 해상도·fps, 인코더 설정, ffmpeg 버전, 렌더 방식 버전. 씬 id·이름·타임라인 위치는 넣지 않으므로 씬 순서를 바꿔도 다시 렌더하지 않는다. 글로벌 컬러와 오버레이는 캐시하지 않고 매번 다시 건다(전체 한 번이라 짧다).

파일 해시는 (경로, 크기, 수정 시각)으로 기억해 큰 원본을 매번 다시 읽지 않는다. 캐시는 임시 파일에 쓴 뒤 바꿔 끼우므로 중간에 멈춰도 깨진 항목이 남지 않는다.

## Premiere·Resolve로 가져가기

- Premiere Pro: 파일 > 가져오기 > `final.xml` → 프로젝트 패널에 시퀀스가 생긴다.
- DaVinci Resolve(무료판 포함): 파일 > 가져오기 > 타임라인 > `final.xml`.

트랙 배치: V1 씬, V2 오버레이, A1 대화, A2 음악, A3 효과음, A4 환경음. 같은 역할의 클립이 겹치면 트랙을 하나 더 만들고 경고한다. 클립 음량은 Audio Levels 값(음량 맞춤 이득 + `gain_db`, 최대 +12dB)으로 들어간다. 경로는 `file://localhost/...` 형식으로 한글·공백을 퍼센트 인코딩한다. Windows 경로는 `file://localhost/C:/...`로 적는다.

XML에 들어가지 않는 것: 컬러(LUT·보정·그레인), 덕킹·리미터, 페이드, 오버레이 위치·크기. 이것들은 MP4에만 있다. 편집기에서 소리만 다시 섞으려면 `final_work/stems/`의 스템을 쓴다.

## HyperFrames와 함께 쓰기

- HyperFrames로 만든 장면(`video/hf render -o scene.mp4`)을 씬 `source`로 쓴다.
- 자막·타이틀·로고는 투명 배경으로 렌더해 `overlays`에 넣는다. `video/hf render --format mov`는 ProRes 4444(yuva444p12le)를 만들고, 이 저장소에서 2초짜리 투명 MOV를 실제로 합성해 알파가 살아 있는 것을 확인했다. XML에는 `<alphatype>straight</alphatype>`로 들어간다.
- `--format webm`(VP9 알파)도 된다. ffmpeg의 기본 VP9 디코더는 알파를 버리고 불투명하게 읽기 때문에(실측), VideoGen은 WebM 알파를 보면 `libvpx-vp9` 디코더를 자동으로 지정한다. 다른 도구로 WebM을 다룰 때도 이 점을 주의한다.
- 투명 렌더 장면의 `html, body` 배경은 `transparent`여야 한다.

## QA

| 항목 | 기준 |
|---|---|
| 프레임 수·길이 | 매니페스트와 정확히 같음(길이는 1프레임 여유) |
| 해상도·fps·픽셀 형식 | 프로젝트 값, yuv420p |
| 검은 화면 | 0.5초 이상 검은 구간이 페이드·`allow_black` 밖에 있으면 실패 |
| 통합 음량 | 목표 ± 1 LU |
| 트루 피크 | 목표 + 0.3 dB 이하 |
| 오디오·영상 길이 | 0.1초 이내 |
| XML | 루트·DOCTYPE, 프레임레이트, 시퀀스 길이, 트랙 구성(V2/A4 이상), 클립 시간 일관성, V1 연속성, 파일 정의 순서(첫 등장에서 정의), pathurl이 실제 파일을 가리키는지, 오디오 위치(J/L컷), Audio Levels 범위, 링크 |

## 테스트

```bash
.venv/bin/pytest -q       # 38개, 이 컨테이너에서 약 50초
```

캐시(첫 렌더 전부 MISS → 다시 전부 HIT → 보정 하나 바꾸면 정확히 1개 MISS → 순서 바꿔도 전부 HIT), 덕킹(6dB 이상), J컷 시작 위치(±0.05초), 마스터 음량(±0.5 LU)과 트루 피크, LUT 강도 0·0.25·0.5·1의 선형 혼합, 그레인 휘도 전용·재현성, 그레이드 뒤 오버레이, 투명 WebM, 빈 역할, 검은 화면 허용 목록, 경로 이스케이프(한글·공백·`'`·`[`·`,`·`;`·`:`), pathurl, 렌더 결정성(씬 파일 바이트·프레임 해시·마스터 WAV가 같음), NVENC 폴백.

## 확인하지 못한 것

- **Premiere·Resolve에서 XML을 실제로 여는 것**: 이 컨테이너에는 두 프로그램이 없다. XML은 구조 검사(`qa_xml`)만 통과했다. 처음 쓸 때 위 "가져가기" 순서로 열어 보고, 클립이 빠지거나 오프라인이면 `final.xml`과 경고 문구를 알려 달라.
- **NVENC**: GPU가 없어 시험 인코딩이 실패하고 libx264로 갔다. NVENC 인자(`-preset p5 -rc vbr -cq 17 -b:v 0`)는 GPU가 있는 PC에서 `--encoder nvenc`로 확인해야 한다.
- **Lumetri와 같은 색**: 처리 순서와 단계만 옮겼다. 같은 숫자를 넣어도 Premiere와 같은 색이 나오지는 않는다.
- **Windows 실행**: 경로 처리(드라이브 콜론, 역슬래시, 한글)는 단위 테스트로 확인했지만 Windows에서 직접 돌리지는 않았다.

## 원래 지시서에서 바꾼 점

Gemini가 쓴 VideoGen v2 지시서를 그대로 구현하면 생기는 문제를 고쳤다.

| 원안 | 문제 | 바꾼 것 | 확인 |
|---|---|---|---|
| 오버레이에 `shortest=1` | 오버레이가 끝나는 순간 영상 전체가 끝난다 | `eof_action=pass` | 오버레이 뒤에도 프레임 수가 맞음(QA) |
| 오버레이를 그레이드 전에 합성 | 자막·로고에도 LUT·비네트·그레인이 걸린다 | 그레이드 뒤 합성 | 반전 LUT에서도 흰 상자가 흰색으로 남음 |
| 그레인 `noise=alls=...` | 색 채널에도 노이즈가 들어가 색 얼룩이 된다 | `c0s`(휘도만) + `c0_seed` 명시 | U·V 값 변화 없음. 참고: seed를 비워도 이 ffmpeg(6.1.1)에서는 같은 결과가 나왔다. 재현성 문제라기보다 seed를 바꿀 수 있게 명시한 것 |
| 버스마다 `loudnorm` 1패스 | 동적 모드로 소리 크기가 계속 바뀌고, 출력이 192kHz가 되어 `aresample`이 따로 필요하다 | 클립별 정적 이득 + 마스터 측정·이득·리미터 반복 | ±0.5 LU, 트루 피크 ≤ −1 dBTP |
| blackdetect 결과를 모두 실패로 | 의도한 페이드도 실패가 된다 | 씬 페이드 구간 + `allow_black`을 허용 목록으로 | 검은 씬만 실패, 허용하면 통과 |
| J/L컷 값을 씬과 클립 양쪽에 | 두 번 적용될 수 있다 | 씬에 고정한 `offset` 하나로만 | XML·스템에서 시작 위치 일치 |

구현하면서 따로 막은 함정: `alimiter`는 기본값이 자동 레벨(`level=1`)이라 꺼야 하고(`level=0`), 미리보기 지연만큼 소리가 밀리지 않게 `latency=1`을 켠다. `drawbox`로 투명 PNG를 만들 때는 `replace=1`이 없으면 알파가 0으로 남는다. 필터 그래프 안 경로는 두 단계 이스케이프가 필요하다(`C:\LUT 폴더\it's.cube` → `C\\:/LUT 폴더/it\\\'s.cube`).

## 파일 구조

```
video/videogen/
├── pyproject.toml, requirements.lock     의존성(해시 고정): pydantic, typer / pytest
├── config/audio_presets.json             역할 프리셋(내장 기본값과 같음)
├── config/luts/                          .cube 두는 곳(git 제외)
├── examples/manifest.example.json
├── src/videogen/
│   ├── cli.py, pipeline.py, ffmpeg.py
│   ├── schema/manifest.py                매니페스트 모델·타임라인 규칙
│   ├── cache/scene_cache.py              해시 키, 파일 지문, 원자적 쓰기
│   ├── audio/essential_sound.py          프리셋, 측정, 클립 준비, 버스·덕킹, 마스터링
│   ├── color/lumetri_pass.py             씬 보정, LUT 강도, 비네트, 그레인, 오버레이
│   ├── export/fcp7_xml.py                xmeml v4, pathurl
│   └── validators/qa_video.py, qa_audio.py, qa_xml.py
├── tests/                                generate_fixtures.py + pytest 38개
└── AGENTS.md                             Codex 등 다른 에이전트용 작업 규칙·다음 작업
```
