# 스킬 설치·검증 정책

## 원칙

- 스킬은 이 시스템의 업무(한국 주식 리서치 보고서 작성)에 직접 쓰이는 것만 설치한다.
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
| hyperframes | 제외 | HTML 영상 제작용. 업무와 무관 |
| humanizer (blader/humanizer) | 제외 | 영어 "Signs of AI writing" 패턴 기반이라 한국어 규칙이 없음. 보고서 문장을 다시 쓰는 과정에서 수치나 면책 문구가 바뀔 위험이 있음 |
| book-to-skill | 보류 | 특정 투자 서적을 스킬로 만들 계획이 생기면 다시 검토 |
| prompt-master | 제외 | 역할별 프롬프트(`prompts/`, `.claude/agents/`)가 이미 정비되어 있음 |

ui-ux-pro-max-skill, impeccable, hyperframes, book-to-skill, prompt-master는 용도가 맞지 않아 코드 검토 전에 제외했다.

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
