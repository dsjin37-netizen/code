# AGENTS.md — VideoGen v2 작업 지시서 (Codex·Claude Code 등 코딩 에이전트용)

이 폴더(`video/videogen/`)에서 작업하는 에이전트가 따를 규칙이다. 사용 설명은 `README.md`.

## 실행 환경

```bash
cd video/videogen
uv venv && uv pip sync requirements.lock && uv pip install --no-deps -e .
.venv/bin/pytest -q                       # 반드시 전부 통과한 상태로 끝낸다(현재 36개, 약 50초)
.venv/bin/python tests/generate_fixtures.py demo && .venv/bin/videogen render demo/manifest.json
```

- 필요한 것: Python ≥ 3.11, FFmpeg ≥ 6.1(`ffmpeg`, `ffprobe`가 PATH에). 네트워크는 필요 없다.
- 의존성을 바꿀 때: `pyproject.toml`을 고친 뒤 `uv pip compile pyproject.toml --extra dev --generate-hashes -o requirements.lock`. 새 패키지는 이유를 커밋 메시지에 적는다. ffmpeg 외부 바이너리 말고 미디어 처리 파이썬 패키지(moviepy 등)는 들이지 않는다.
- 사용자에게 보이는 문구(로그·오류·문서)는 한국어, 코드 식별자·JSON 키·파일명은 영어.

## 고정 규칙 (어기면 테스트나 리뷰에서 막는다)

1. ffmpeg는 `videogen.ffmpeg.ffmpeg()`/`run()`으로만 부른다. 인자는 리스트, `shell=True` 금지.
2. 필터 그래프 안에 경로를 넣을 때는 `escape_ffmpeg_filter_path()`, 옵션 값 문자열은 `escape_ffmpeg_filter_value()`. 직접 따옴표를 붙이지 않는다.
3. 오버레이는 `eof_action=pass`. `shortest=1` 금지(오버레이 끝에서 영상 전체가 끝난다).
4. 오버레이(자막·로고·HyperFrames 투명 렌더)는 글로벌 그레이드 **뒤**에 합성한다.
5. 그레인은 `noise=c0s=..:c0_seed=..`(휘도만). `alls`/`allf` 금지.
6. 음량은 측정 → 정적 이득 → 오버샘플 리미터. `loudnorm` 1패스(동적) 금지. `alimiter`에는 `level=0:latency=1`.
7. RGB가 필요한 필터 앞뒤에는 `lumetri_pass.TO_RGB*`/`TO_YUV444`로 bt709 행렬을 명시한다. 자동 변환에 맡기지 않는다.
8. 씬 렌더 결과에 영향을 주는 값을 추가하면 `pipeline.scene_payload()`에 넣는다. 렌더 방식 자체를 바꾸면 `SCENE_RECIPE`(오디오는 `AUDIO_RECIPE`) 버전을 올린다. 안 그러면 낡은 캐시가 그대로 쓰인다.
9. 캐시 쓰기는 `ArtifactCache.tmp_path()` → `commit()`(임시 파일 후 `os.replace`). 캐시 폴더에 직접 쓰지 않는다.
10. 결과는 결정적이어야 한다. 시각·난수·딕셔너리 순서·스레드 수에 따라 바이트가 달라지는 것을 넣지 않는다(`test_render_is_deterministic`).
11. 매니페스트 모델은 `extra="forbid"`를 유지한다. 필드를 추가하면 README의 필드 표와 `examples/manifest.example.json`도 고친다.
12. 투명 WebM 입력은 `ffmpeg.alpha_decoder_args()`로 libvpx 디코더를 지정한다(기본 VP9 디코더는 알파를 버린다).
13. FCP7 XML에서 `<file>`은 문서 순서상 처음 나오는 곳에서 전체 정의, 그 뒤로는 `<file id=".."/>` 참조만. 트랙은 V1 씬·V2 오버레이·A1~A4 역할 순서를 바꾸지 않는다.
14. 거래·업로드·외부 전송 기능은 넣지 않는다. 렌더는 로컬에서만 한다.

## 완료 조건 (모든 작업 공통)

- `.venv/bin/pytest -q` 전부 통과. 새 기능에는 실제 ffmpeg를 돌려 측정하는 테스트를 붙인다(모킹으로 대신하지 않는다). 버그를 고쳤으면 그 버그에서 실패하는 테스트를 먼저 만든다.
- `videogen render demo/manifest.json`이 `QA PASS`로 끝난다.
- 바뀐 동작은 README에 적는다. 확인하지 못한 것은 "확인하지 못한 것"에 적는다.
- 측정 없이 "된다"고 보고하지 않는다. 보고에는 명령과 실제 출력 숫자를 붙인다.

## 다음 작업 목록

우선순위 순. 하나씩 별도 커밋으로.

### T1. Premiere·Resolve 가져오기 확인 (사람과 함께)
- 사용자 PC에서 `demo/output/final.xml`을 Premiere Pro와 DaVinci Resolve로 가져오게 하고 결과를 받는다: 오프라인 클립, 빠진 클립, 트랙 배치, Audio Levels 값, 링크된 씬 소리.
- 문제가 나오면 그 XML 조각을 `tests/data/`에 넣고 `qa_xml`이 그 문제를 잡도록 테스트를 추가한 뒤 고친다.
- 완료: 두 프로그램에서 클립 11개가 모두 온라인으로 열린다는 사용자 확인.

### T2. NVENC 실측
- GPU PC에서 `videogen render demo/manifest.json --encoder nvenc`. 씬 캐시끼리 이어 붙인 결과의 프레임 수, QA, 화질(SSIM, 아래 T5 도구)과 시간을 libx264와 비교해 README에 표로 적는다.
- NVENC로 만든 씬과 x264로 만든 씬이 한 캐시에 섞이지 않는지(`Encoder.cache_id`가 키에 들어감) 테스트로 확인한다.

### T3. 씬 사이 전환(크로스 디졸브)
- `SceneItem.transition_in: {"type": "dissolve", "duration": s}`. 앞 씬과 겹치는 만큼 타임라인 길이가 줄어든다(규칙을 매니페스트 검증에 넣는다).
- 캐시를 깨지 않는 방법: 씬은 지금처럼 따로 렌더하고, 전환 구간만 짧은 클립으로 따로 렌더해 캐시한다(키 = 앞뒤 씬 키 + 전환 길이). concat은 [씬A 앞부분][전환][씬B 뒷부분] 순서.
- XML: FCP7 `<transitionitem>`(Cross Dissolve)을 V1에 넣는다. Premiere 확인은 T1과 같은 방식.
- 테스트: 전환 가운데 프레임의 밝기가 두 씬 평균에 가까움, 프레임 수, 전환 하나만 바꾸면 전환 캐시 1개만 MISS.

### T4. 자막(SRT) 번인
- `subtitles: {"source": "x.srt", "style": {...}}`. ffmpeg `subtitles` 필터(libass)로 그레이드 뒤, 오버레이 앞에 그린다. 한글 글꼴은 `video/fonts/PretendardVariable.woff2` 경로를 `fontsdir`로 넘긴다.
- XML: 자막은 넣지 않고 SRT를 출력 폴더에 복사한다(Premiere는 SRT를 따로 가져올 수 있다).
- 테스트: 자막이 있는 시각과 없는 시각의 하단 영역 휘도 차이, 경로에 한글·공백이 있을 때 이스케이프.

### T5. 화질 QA
- `qa_video`에 선택 항목 추가: 씬 캐시 파일과 최종 출력의 같은 프레임을 비교한 SSIM(`ssim` 필터)이 0.95 이상인지(그레이드 없는 매니페스트에서). 정지 화면이 의도치 않게 길게 이어지는지(`freezedetect`, 이미지 씬 구간은 허용).

### T6. 오디오 클립 키프레임
- `AudioClipItem.automation: [[t, gain_db], ...]` → `volume` 필터의 `eval=frame` 식으로 구현. XML에는 Audio Levels `<keyframe>`으로 넣는다.
- 테스트: 키프레임 사이 구간의 RMS가 선형 보간 값과 0.5dB 이내.

### T7. 병렬 씬 렌더
- MISS 씬을 `concurrent.futures`로 동시에 렌더(`--jobs N`, 기본 CPU 수의 절반). 로그 순서와 결과 바이트는 직렬과 같아야 한다(결정성 테스트를 `--jobs 4`로도 돌린다).
