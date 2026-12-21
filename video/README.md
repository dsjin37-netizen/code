# 교육 영상 제작 (HyperFrames)

교육 자료(강의안, 개념 설명, 공식, 도표, 과정)를 HTML·CSS 애니메이션으로 짜서 MP4로 렌더한다. HeyGen이 만든 오픈소스 [HyperFrames](https://github.com/heygen-com/hyperframes)(Apache-2.0)를 쓴다.

## 구성

| 경로 | 내용 |
|---|---|
| `video/hf` | CLI 래퍼. 고정 버전 실행, 텔레메트리·자동 업데이트 끄기, GSAP 오프라인 사본 준비 |
| `video/package.json`, `package-lock.json` | `hyperframes@0.8.206`과 하위 의존성까지 고정 |
| `video/fonts/` | 한글 글꼴 Pretendard(OFL-1.1) |
| `video/projects/` | 영상 프로젝트 폴더. 프로젝트 하나에 영상 하나 |
| `video/projects/sample-lesson/` | 설치 확인용 샘플(광합성, 12초) |
| `video/projects/edit-demo/` | 편집 기법 적용 예시(강의 녹화 편집, 합성 소스, 19.6초) |
| `.claude/skills/hyperframes*`, `media-use` | Claude가 읽는 HyperFrames 공식 스킬 4개 (v0.8.206 커밋 고정) |
| `.claude/skills/video-edit-techniques/` | 영상 편집 기법 36선 스킬(이 저장소에서 작성). 기법별 적용법, 녹화 편집 스크립트 4개, 검수 체크리스트 |
| `video/videogen/` | VideoGen v2(Python). 매니페스트 JSON → 씬 캐시 렌더·역할별 오디오·글로벌 컬러 → MP4 + FCP7 XML + QA. HyperFrames 렌더를 씬·투명 오버레이로 받는다 |

## 처음 한 번

필요한 것: Node.js 22 이상, FFmpeg, Chrome(또는 Chromium).

```bash
video/hf doctor            # 처음 실행하면 package-lock.json 기준으로 CLI를 설치한다
video/hf browser ensure    # 로컬 PC에서 Chrome이 없다고 나올 때만
```

클라우드 세션(claude.ai/code)에는 FFmpeg와 Chromium이 이미 있어서 `video/hf`가 알아서 찾아 쓴다.

## Claude에게 요청하는 법

예시:

```text
video/projects/ 아래에 "세포 분열" 교육 영상을 만들어줘.
중학생 대상, 60초, 1920x1080, 한국어 내레이션과 자막, 잔잔한 배경음.
체세포 분열 4단계를 하나의 그림이 자라나는 방식으로 보여 줘.
```

Claude는 `/hyperframes` 스킬을 읽고 아래 순서로 작업한다.

1. 영상 종류에 맞는 레퍼런스를 읽는다. 설명형은 `references/types/explainer.md`, 수치·도표는 `types/data.md`.
2. 15초가 넘는 영상은 이야기 구성안 3개를 먼저 글로 제안한다. 고르면 `SPEC.md`(장면별 시간·색·동작)를 쓴다.
3. 장면을 만든 뒤 `video/hf check`, `video/hf snapshot`으로 검사하고 화면을 눈으로 확인한다.
4. 미리보기를 보고 승인하면 렌더한다.

## 자주 쓰는 명령

새 프로젝트는 `video/projects/`에서 만든다.

```bash
cd video/projects && ../hf init my-lesson --example blank --non-interactive
```

나머지 명령은 프로젝트 폴더(`video/projects/my-lesson/`) 안에서 실행한다.

```bash
../../hf check --json                 # 규칙·레이아웃·대비·동작 검사
../../hf snapshot --at 1,5,10         # 해당 초의 화면 PNG
../../hf preview --background         # 브라우저 미리보기 (편집 가능)
../../hf render --quality draft -o output/draft.mp4      # 빠른 확인용
../../hf render --quality delivery -o output/final.mp4   # 최종본
```

스킬 문서에 나오는 `npx hyperframes <명령>`은 모두 `video/hf <명령>`과 같다. `npx hyperframes`는 고정되지 않은 최신 버전을 내려받을 수 있어서 `.claude/settings.json`에서 막아 두었다.

### 새 프로젝트를 만든 뒤 할 일

`init`이 만든 파일 중 아래 세 가지를 샘플(`sample-lesson`)처럼 고친다.

1. `package.json`의 `npx --yes hyperframes@…` 스크립트를 `../../hf …`로 바꾼다.
2. `hyperframes.json`의 `registry` 주소에서 `main`을 `v0.8.206`으로 바꾼다. 블록을 받을 때 검토한 버전을 쓰기 위해서다.
3. `index.html`의 GSAP `<script>` 주소를 `assets/vendor/gsap/gsap.min.js`로 바꾸고, `video/fonts/PretendardVariable.woff2`를 `assets/fonts/`에 복사한다.

## 한국어 영상에서 주의할 점

### 글꼴

HyperFrames에 들어 있는 글꼴에는 한글이 없다. 한글을 쓰는 장면 파일마다 아래처럼 선언한다.

```css
@font-face {
  font-family: "Pretendard";
  src: url("assets/fonts/PretendardVariable.woff2") format("woff2");
  font-weight: 100 900;
}
```

### 내레이션(TTS)

HyperFrames에 내장된 로컬 음성 Kokoro는 한국어를 지원하지 않는다. 한국어 내레이션에는 아래 중 하나가 필요하다.

| 방법 | 필요한 것 | 클라우드 세션에서 |
|---|---|---|
| Gemini TTS (`provider: "gemini"`) | `GEMINI_API_KEY` | API 주소에 접속 가능. 키만 넣으면 됨 |
| HeyGen | HeyGen 로그인 또는 `HEYGEN_API_KEY` | `api.heygen.com`이 네트워크 정책에서 막혀 있음 |
| ElevenLabs | `ELEVENLABS_API_KEY` | `api.elevenlabs.io`가 막혀 있음 |
| 직접 녹음 | 녹음 파일(`assets/voice/*.wav`) | 가능. 자막은 전사로 생성 |

API 키는 채팅창에 붙여 넣지 말고, 클라우드 환경 설정(세션 제목 옆 환경 메뉴 → Edit)의 환경 변수나 로컬 셸의 `export`로 넣는다.

### 배경음·효과음

- 효과음: `media-use`의 효과음 19개(whoosh, pop, chime, riser 등)는 `video/hf`를 처음 실행할 때 npm 패키지에서 채워지고, 그 뒤로는 네트워크 없이 쓸 수 있다. Pixabay 라이선스라 영상 안에서는 상업적 사용도 되지만, 음원 파일을 이 공개 저장소에 커밋하지 않는다.
- 배경음: HeyGen 음악 카탈로그(로그인), Google Lyria(`GEMINI_API_KEY`), 직접 준비한 음원(`assets/music/`) 중에서 쓴다.

## 녹화 영상 편집 (영상 편집 기법 36선)

강의·발표 녹화를 다듬을 때는 `video-edit-techniques` 스킬이 쓰인다. 사용자가 준 "영상 편집 기법 36선" 카드(컷 잇기, 편집 템포, 소스 보완, 완성도 각 9개)를 HyperFrames 적용법으로 옮긴 것이다.

```text
video/projects/ 아래에 assets/lecture.mp4 강의 녹화를 편집해줘.
쉼은 줄이고, 점프컷은 확대와 판서 클로즈업(assets/broll/board.mp4)으로 가리고,
노출과 색을 맞춘 뒤 핵심어 카드를 넣어 줘. 편집 검수 체크리스트로 확인해 줘.
```

스크립트(`.claude/skills/video-edit-techniques/scripts/`, Node 22 + FFmpeg, 네트워크 없음):

| 스크립트 | 하는 일 |
|---|---|
| `silence-cuts.mjs` | 무음을 찾아 남길 구간(컷 리스트)을 만든다 |
| `merge-edits.mjs` | 사람이 정한 편집(`edits.json`: B롤, 구간별 배율, 구간 빼기)을 컷 리스트에 합친다 |
| `roomtone.mjs` | 녹음에서 가장 조용한 구간으로 끊김 없는 룸톤을 만든다 |
| `cutlist-to-scene.mjs` | 컷 리스트를 장면으로 바꾼다(확대 교대, J/L컷, 소리 교차 페이드, B롤 덮기, 색 보정 일괄 적용) |

전체 흐름은 `video/projects/edit-demo/build.sh`에 있다. 원본 녹화는 고치지 않고, 흔들림 보정·프레임 보간처럼 새 파일이 필요한 처리만 `assets/derived/`에 만든다.

## 하면 안 되는 것

- `video/hf skills …`, `npx skills add …`: 스킬은 커밋으로 고정했다. 업데이트는 `docs/skill_policy.md` 절차를 따른다.
- `video/hf publish`, `cloud render`: 영상이 HeyGen 서버로 올라간다. 공개해도 되는 자료일 때만, 사용자가 직접 요청한 경우에만 쓴다.
- 렌더 결과물(`*.mp4`, `output/`)과 `.hyperframes/` 캐시는 커밋하지 않는다(`.gitignore` 처리됨).

## 마감 파이프라인: VideoGen v2

HyperFrames로 만든 장면, 녹화 영상, 사진, 내레이션, 배경음을 한 타임라인으로 묶어 마감할 때 쓴다. Premiere Pro의 렌더 캐시·Essential Sound·Lumetri·FCP7 XML 내보내기 구조를 ffmpeg 위에 옮긴 것이다. 설치와 사용법은 `video/videogen/README.md`, 다른 에이전트(Codex 등)에게 일을 맡길 때의 규칙과 다음 작업 목록은 `video/videogen/AGENTS.md`.

```bash
cd video/videogen
uv venv && uv pip sync requirements.lock && uv pip install --no-deps -e .
.venv/bin/videogen render 매니페스트.json      # MP4 + final.xml + QA
```

자막·타이틀은 `video/hf render --format mov`(투명 ProRes 4444)로 렌더해 매니페스트의 `overlays`에 넣는다.
