# 스킬 설치·검증 정책

## 원칙

- 스킬은 이 저장소의 업무(한국 주식 리서치 보고서 작성, 교육 자료 영상화)에 직접 쓰이는 것만 설치한다.
- GitHub 별 수는 "많이 쓰인다"는 신호일 뿐 "설치해도 안전하다"는 신호가 아니다.
- 설치 전 반드시 훅(hooks), `allowed-tools`, 동봉 스크립트를 직접 열어 본다.
- 브랜치(main)가 아니라 40자 커밋 SHA로 고정한다. 커밋을 올릴 때는 이전 SHA와의 diff를 다시 검토한다.
- 매매 실행, 주문, 증권사 API 연결 기능이 있는 스킬은 설치하지 않는다(Non-Negotiable Rules 6·7).

## 설치된 스킬

| 스킬 | 출처 | 고정 커밋 | 용도 |
|---|---|---|---|
| `xlsx` | [anthropics/skills](https://github.com/anthropics/skills) `skills/xlsx` | `dbd4588f9e1033efb41dad4bef2f7947c8993d44` (2026-10-09) | 재무제표·시세 엑셀/CSV 읽기, 비교표 정리, 분석 결과 엑셀 출력 |
| `pdf` | [anthropics/skills](https://github.com/anthropics/skills) `skills/pdf` | `dbd4588f9e1033efb41dad4bef2f7947c8993d44` (2026-10-09) | 사업보고서·분기보고서·IR 자료 PDF의 텍스트/표 추출, 보고서 PDF 출력 |

설정 위치: `.claude/settings.json`의 `extraKnownMarketplaces.stock-research-skills`.
`git-subdir` 소스로 필요한 스킬 폴더만 받아오므로 저장소 루트에 훅이 추가되더라도 함께 설치되지 않는다.

anthropics/skills의 `xlsx`·`pdf`는 Proprietary 라이선스(복제·재배포 금지)라서 파일을 이 저장소에 복사하지 않고, 커밋 SHA로 참조만 한다.

### 교육 영상 스킬 (HyperFrames, 2026-11-03 추가)

| 스킬 | 출처 | 고정 | 용도 |
|---|---|---|---|
| `hyperframes` | [heygen-com/hyperframes](https://github.com/heygen-com/hyperframes) `skills/hyperframes` | 태그 `v0.8.206`, 커밋 `85fdc9aa888b4d26c8150fd09acae7b23fb392f5` (2026-10-26) | 렌더 계약·작업 순서·영상 종류별 레퍼런스 |
| `hyperframes-cli` | 같은 저장소 `skills/hyperframes-cli` | 같음 | 초기화·검사·스냅샷·미리보기·렌더 명령 |
| `hyperframes-registry` | 같은 저장소 `skills/hyperframes-registry` | 같음 | 전환·자막·차트·3D 등 블록 약 450개 |
| `media-use` | 같은 저장소 `skills/media-use` | 같음 | 내레이션·배경음·효과음·이미지·전사·색보정 |

- Apache-2.0이라 `.claude/skills/`에 파일을 복사(vendoring)했다. 클라우드 세션에서도 그대로 로드된다. 원본 정보·라이선스·체크섬은 `third_party/hyperframes/`에 있다.
- CLI는 npm `hyperframes@0.8.206`을 `video/package-lock.json`으로 하위 의존성까지 고정하고, `video/hf` 래퍼로만 실행한다.
- 최신 릴리스(0.9.8, 2026-11-03)가 아니라 약 1주 전 릴리스를 골랐다. 하루에도 여러 번 배포되는 저장소라서, 공개된 지 얼마 안 된 버전을 바로 들이지 않기 위해서다.

### 자체 작성 스킬 (2026-12-07 추가)

| 스킬 | 출처 | 용도 |
|---|---|---|
| `video-edit-techniques` | 이 저장소에서 작성. 사용자가 제공한 "영상 편집 기법 36선" 카드(일본어 원본의 한국어 번역)를 정리 | 컷 잇기·편집 템포·소스 보완·완성도 36개 기법의 HyperFrames 적용법, 녹화 편집 스크립트 4개, 편집 검수 체크리스트 |

- 외부 저장소에서 받은 것이 아니므로 커밋 고정·라이선스 항목은 해당하지 않는다. 기법 이름과 카드의 한 줄 설명을 쓰고, 나머지(적용법·기준값·스크립트)는 이 저장소에서 쓰고 실측한 내용이다.
- 점검표 결과: 훅·MCP 선언 없음, `allowed-tools` 없음. 스크립트는 `ffmpeg`·`ffprobe`만 실행(`spawnSync`)하고 네트워크 호출·`eval`·환경 변수·홈 디렉터리 접근이 없다.
- 동작 확인: `video/projects/edit-demo`를 처음부터 두 번 빌드해 결과가 같음을 확인했고, 렌더 결과에서 이음점 프레임·소리·밝기를 실측했다(자세한 값은 그 프로젝트의 `CLAUDE.md`).

## 설치 방법

### 로컬 Claude Code (터미널·데스크톱)

1. 저장소 폴더에서 `claude`를 실행하고 워크스페이스 신뢰(trust) 창을 승인한다.
   → 마켓플레이스 `stock-research-skills`가 자동 등록된다.
2. 아래 명령으로 이 저장소에서만 활성화되도록 설치한다.

   ```bash
   claude plugin install xlsx@stock-research-skills --scope local
   claude plugin install pdf@stock-research-skills --scope local
   ```

3. 실행 중인 세션에서는 `/reload-plugins`를 실행하거나 세션을 다시 시작한다.
4. 확인: `claude plugin list`에서 Version이 `dbd4588f9e10-…`로 표시되고, 세션에서 `xlsx:xlsx`, `pdf:pdf` 스킬이 보이면 정상이다.

Claude Code는 프로젝트 설정에만 켜져 있는 외부 소스 플러그인을 자동으로 내려받지 않는다. 2단계는 각 사용자가 내용을 보고 직접 동의해 설치하라는 의미이며, 의도된 동작이다.

### 클라우드 세션 (claude.ai/code)

클라우드 세션은 저장소의 `extraKnownMarketplaces`를 불러오지 않는다. 대신 계정에 동기화된 Anthropic 기본 스킬(`anthropic-skills:xlsx`, `anthropic-skills:pdf`)을 쓰면 되며, 따로 설치하지 않아도 된다.

### 사용 중지

```bash
claude plugin disable xlsx@stock-research-skills --scope local
claude plugin disable pdf@stock-research-skills --scope local
```

## 오케스트라 안에서의 사용 규칙

- 사용자가 제공한 엑셀/CSV/PDF 파일은 메인 에이전트가 스킬로 전처리하고, 추출 결과를 텍스트로 정리해 서브에이전트에 넘긴다. 서브에이전트의 도구 목록은 바꾸지 않는다.
- 파일에서 추출한 수치에도 Non-Negotiable Rule 2를 그대로 적용한다. 문서명(예: 2025년 사업보고서), 페이지 또는 시트, 데이터 기준일을 함께 적는다.
- PDF 표 추출과 스캔본 OCR 결과는 틀릴 수 있다. 핵심 수치(매출, 영업이익, 부채비율 등)는 원문과 대조하고, 일치하지 않으면 `확인 필요`로 표시한다.
- 스킬을 썼다고 해서 최종 보고서 형식(Final Report Order 14단계)이나 리스크 감사 절차를 생략하거나 바꾸지 않는다.

## 검토 후 제외한 스킬

2026-10-10, 「클로드 코드 스킬 깃허브 스타 순」 목록을 이 저장소 기준으로 검토한 결과다.

| 스킬 | 판단 | 사유 |
|---|---|---|
| superpowers (obra/superpowers) | 제외 | 코딩 워크플로(TDD·디버깅·브랜치 관리) 중심이라 프롬프트·스키마 위주인 이 저장소와 맞지 않음. `hooks/hooks.json`에 SessionStart 훅이 있어 세션 시작·`/clear`·압축 때마다 셸 스크립트가 실행됨 |
| anthropics/skills | 일부 채택 | `xlsx`, `pdf`만 설치. `docx`·`pptx`는 필요해지면 같은 방식으로 추가. 나머지 예제 스킬(디자인·아트·Slack GIF 등)은 업무와 무관. `discernment-nudge`는 답변 끝에 질문을 덧붙여 최종 보고서 형식과 충돌 |
| ui-ux-pro-max-skill | 제외 | UI 디자인 시스템용. 이 시스템에는 UI가 없음 |
| impeccable | 제외 | 프론트엔드 디자인 품질용. UI가 없음 |
| awesome-claude-skills | 제외 | 스킬 1000여 개 모음집. 통째로 설치하면 검증할 수 없는 코드가 늘어남. 필요한 개별 스킬만 이 정책으로 검증해서 들일 것 |
| hyperframes | 2026-11-03 채택 | 교육 자료 영상화 요청으로 다시 검토해 4개 스킬 설치 (아래 "교육 영상 스킬 검토") |
| humanizer (blader/humanizer) | 제외 | 영어 "Signs of AI writing" 패턴 기반이라 한국어 규칙이 없음. 보고서 문장을 다시 쓰는 과정에서 수치나 면책 문구가 바뀔 위험이 있음 |
| book-to-skill | 보류 | 특정 투자 서적을 스킬로 만들 계획이 생기면 다시 검토 |
| prompt-master | 제외 | 역할별 프롬프트(`prompts/`, `.claude/agents/`)가 이미 정비되어 있음 |

ui-ux-pro-max-skill, impeccable, hyperframes, book-to-skill, prompt-master는 용도가 맞지 않아 코드 검토 전에 제외했다.

## 교육 영상 스킬 검토 (2026-11-03)

| 후보 | 판단 | 사유 |
|---|---|---|
| HyperFrames `hyperframes`·`hyperframes-cli`·`hyperframes-registry`·`media-use` | 채택 | Apache-2.0. HTML·CSS로 장면을 짜서 프레임 단위로 렌더하므로 같은 입력이면 항상 같은 영상이 나온다. 도표·수식·과정 설명에 맞고, 한국어 글꼴을 직접 넣을 수 있다 |
| HyperFrames `slideshow` | 보류 | 발표용 슬라이드(실시간 진행). 영상이 아니라서 이번에는 제외. 강의 발표가 필요해지면 같은 커밋에서 추가 |
| HyperFrames `figma`, `remotion-to-hyperframes` | 제외 | Figma 연동, Remotion 코드 이식용. 지금 쓸 일이 없음 |
| Remotion 공식 스킬 (remotion-dev/remotion) | 제외 | 기능이 HyperFrames와 겹치고, 두 프레임워크의 지침이 동시에 로드되면 서로 충돌함. Remotion은 일정 규모 이상 회사에 유료 라이선스가 필요함. 코드 검토는 하지 않음 |
| Manim 계열 스킬 | 제외 | 관리되는 공식 Claude 스킬을 찾지 못함 |

### 검증 기록 — heygen-com/hyperframes @ `v0.8.206`

- 훅: Claude Code용 훅 없음. `.codex/hooks.json`은 Codex 전용이고 복사하지 않았다.
- `allowed-tools`: 4개 스킬 모두 없음
- MCP/LSP 서버 선언: 없음
- 셸 스크립트: 없음. 동봉 Node·Python 스크립트의 외부 통신 대상은 HeyGen API, Google Gemini API, Openverse(효과음 검색), jsDelivr(GSAP), 지도 타일, PostHog(사용 통계)
- 사용 통계(PostHog): `DO_NOT_TRACK=1`, `HYPERFRAMES_NO_TELEMETRY=1`로 끈다(`.claude/settings.json` env와 `video/hf`)
- 자동 업데이트: CLI가 스킬을 GitHub 최신본으로 덮어쓰거나 최신 CLI를 받는 경로가 있다. `HYPERFRAMES_SKIP_SKILLS=1`, `HYPERFRAMES_NO_UPDATE_CHECK=1`과 `npx hyperframes*`, `npx skills*` 실행 차단 규칙(`permissions.deny`)으로 막는다
- npm 패키지: `hyperframes@0.8.206` (Apache-2.0). 설치 스크립트는 하위 의존성 `esbuild`의 postinstall 하나뿐이며 `--ignore-scripts`로 실행하지 않는다
- 복사본 확인: 테스트 파일과 효과음 mp3(재배포 제한, `video/hf`가 npm 패키지에서 채움)만 빼고 원본과 바이트 단위로 같음(`third_party/hyperframes/SHA256SUMS`)
- 동작 확인(클라우드 세션): `doctor` 필수 항목 통과(Node 22, FFmpeg 6.1, Chromium headless shell). 한국어 샘플 `video/projects/sample-lesson`의 `check` 결과 ok, 1920×1080·30fps·12초 MP4 렌더 성공, 디코딩한 프레임에서 한글 글꼴 정상
- 상시 컨텍스트 비용: 스킬 설명 4개(약 300토큰). 본문과 레퍼런스는 영상 작업 때만 읽는다

### HyperFrames 업데이트

1. 새 태그를 받아 4개 스킬 폴더를 `git diff v0.8.206 <새 태그> -- skills/<이름>`으로 검토한다. 훅·`allowed-tools`·새 통신 대상·새 실행 파일을 위 점검표대로 본다.
2. `.claude/skills/<이름>/`을 새 태그 내용으로 바꾸고(테스트 파일 제외) `third_party/hyperframes/SHA256SUMS`를 다시 만든다.
3. `video/package.json`의 `hyperframes` 버전을 같은 값으로 바꾸고 `npm install --ignore-scripts --save-exact`로 lockfile을 갱신한다.
4. `.claude/settings.json` env의 `HYPERFRAMES_PLUGIN_VERSION`, `HYPERFRAMES_SKILL_PKG_VERSION`, 각 프로젝트 `hyperframes.json`의 registry 태그를 같은 버전으로 바꾼다.
5. `video/projects/sample-lesson`에서 `npm run check`와 `npm run render`가 통과하는지 확인한다.

## 새 스킬 추가·커밋 갱신 전 점검표

1. **훅**: `hooks/hooks.json`, `plugin.json`의 `hooks`, 마켓플레이스 항목의 `hooks`를 확인한다. 설치 화면은 훅이 있다는 사실만 보여 주므로, 훅이 실행하는 스크립트까지 열어 본다.
2. **allowed-tools**: 모든 `SKILL.md` 앞부분(frontmatter)의 `allowed-tools`를 확인한다. `Bash`를 명령 제한 없이 사전 승인(`Bash`, `Bash(*)`)하는 스킬은 설치하지 않는다.
3. **스크립트**: 동봉 스크립트에서 네트워크 호출(`curl`, `wget`, `requests`, `urllib`, `socket`), 외부 다운로드, `eval`/`exec`, 홈 디렉터리·자격 증명 파일 접근을 찾아본다.
4. **MCP/LSP 서버**: `.mcp.json`, `mcpServers`, `lspServers` 선언이 있는지 확인한다.
5. **커밋 고정**: `sha`에 40자 커밋 SHA를 적는다. 갱신할 때는 `git diff <이전 SHA> <새 SHA> -- <스킬 경로>`를 검토한 뒤에만 SHA를 바꾼다.
6. **라이선스**: 저장소에 파일을 복사해도 되는 라이선스인지 확인한다. 복사할 수 없으면 참조만 둔다.
7. **범위**: 필요한 스킬 폴더만 `git-subdir`로 설치한다. 모음집이나 플러그인 묶음을 통째로 설치하지 않는다.
8. **설치 후 확인**: `claude plugin details <이름>@stock-research-skills`에서 Hooks 0, MCP servers 0인지 확인한다.

점검 명령 예시:

```bash
git clone https://github.com/anthropics/skills.git /tmp/skill-vet
cd /tmp/skill-vet && git checkout <SHA>
find . -name 'hooks*.json' -not -path './.git/*'
grep -rn 'allowed-tools' --include=SKILL.md skills/xlsx skills/pdf
grep -rnE 'curl |wget |requests\.|urllib|socket|eval\(|exec\(|subprocess' skills/xlsx skills/pdf
```

## 검증 기록

### 2026-10-10 — anthropics/skills @ `dbd4588f`

- 훅: 없음 (저장소 전체에 `hooks*.json` 없음)
- `allowed-tools`: 없음. 사전 승인 도구가 없으므로 스킬이 Bash를 쓸 때도 평소 권한 확인을 거친다.
- MCP/LSP 서버: 없음
- 스크립트
  - `pdf`: 외부 프로세스 실행과 네트워크 호출 없음
  - `xlsx`: 외부 네트워크 호출 없음. `subprocess`는 LibreOffice(`soffice`) 수식 재계산과, 소켓이 막힌 환경에서 LibreOffice를 돌리기 위한 shim 컴파일(`gcc`)에만 쓰임
- 필요한 패키지: `openpyxl`, `pandas`, `markitdown`, `pypdf`, `pdfplumber`, (수식 재계산 시) LibreOffice
- 설치 테스트(격리 환경): 설치 성공, `claude plugin details` 결과 Skills 1 / Hooks 0 / MCP 0, 설치본이 검토본과 파일 단위로 동일, 세션에서 `xlsx:xlsx`, `pdf:pdf`로 인식
- 상시 컨텍스트 비용: 약 330토큰(xlsx) + 약 170토큰(pdf)
