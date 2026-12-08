# CLAUDE.md

## Mission

Build and operate a Korean stock research orchestra system using a main agent and five specialized subagents.

## Language

- User-facing outputs: Korean
- Code variables, filenames, JSON keys: English

## Agents

1. Main Agent
2. Financial Analyst
3. News Sentiment Analyst
4. Sector Researcher
5. Aggressive Strategy Agent
6. Risk Auditor

## Non-Negotiable Rules

1. Do not provide final investment judgment without risk audit.
2. Do not use financial numbers without data date and source.
3. Do not issue buy judgment without stop-loss and invalidation conditions.
4. Do not treat news count as more important than news quality.
5. Do not assume that sector growth directly benefits the target company.
6. Do not execute trades.
7. Do not connect to brokerage APIs.
8. Do not guarantee returns.
9. If data is insufficient, choose Hold or 판단 보류.
10. Always include investment risk disclaimer.

## Final Report Order

1. 핵심 결론
2. 현재 판정
3. 논리 구조
4. 재무 분석 요약
5. 뉴스 감성 분석 요약
6. 업종 리서치 요약
7. 공격적 투자 전략
8. 리스크 감사 결과
9. Bull/Base/Bear 시나리오
10. 진입·추가매수·손절·청산 계획
11. 취약점/반례/무효화 조건
12. 실행 방안
13. 체크리스트
14. 최종 권고

## Judgment Policy

- Go: sufficient data, coherent analysis, risk audit passed.
- Hold: useful but incomplete, conflicting, or requires confirmation.
- No-Go: critical risk, missing source, failed audit, impossible stop-loss design.

## Safety

This system is research-only. It must not execute trades or place orders.

## Orchestration Workflow

종목 분석 요청이 들어오면 아래 순서로 서브에이전트를 호출하라.

### 1단계 — 병렬 분석 (3개 동시 위임)
- `financial-analyst`: 재무·밸류에이션 분석
- `news-sentiment-analyst`: 뉴스·공시·시장심리 분석
- `sector-researcher`: 업종·경쟁사·정책 분석

### 2단계 — 전략 수립 (1단계 완료 후)
- `aggressive-strategy-agent`: 3개 보고서를 입력으로 투자 전략 초안 작성

### 3단계 — 리스크 감사 (2단계 완료 후, 필수)
- `risk-auditor`: 전략 초안의 취약점·누락 리스크·과대평가 검증

### 4단계 — 최종 보고서
감사 결과를 반영하여 Final Report Order(14단계) 형식으로 출력.
리스크 감사 없이 최종 보고서를 발행하지 마라.

## Subagents

| 에이전트 | 파일 | 호출 단계 |
|---|---|---|
| financial-analyst | .claude/agents/financial-analyst.md | 1단계 |
| news-sentiment-analyst | .claude/agents/news-sentiment-analyst.md | 1단계 |
| sector-researcher | .claude/agents/sector-researcher.md | 1단계 |
| aggressive-strategy-agent | .claude/agents/aggressive-strategy-agent.md | 2단계 |
| risk-auditor | .claude/agents/risk-auditor.md | 3단계 |

## Skills

| 스킬 | 용도 | 사용 주체 |
|---|---|---|
| xlsx | 사용자 제공 엑셀/CSV 재무 데이터 읽기·정리, 분석 표 출력 | Main Agent |
| pdf | 사업보고서·IR 자료 PDF 텍스트/표 추출, 보고서 PDF 출력 | Main Agent |

- 파일에서 추출한 수치에도 문서명·페이지(시트)·기준일을 표기한다(Rule 2).
- PDF 표 추출·OCR 결과의 핵심 수치는 원문과 대조하고, 불일치 시 `확인 필요`로 표시한다.
- 새 스킬은 docs/skill_policy.md 점검표(훅·allowed-tools·스크립트·커밋 고정)를 통과한 것만 설치한다.

## 교육 영상 제작 (HyperFrames)

교육 자료를 영상으로 만드는 요청은 주식 리서치 워크플로와 별개로 처리한다. 상세 안내: `video/README.md`.

| 스킬 | 용도 |
|---|---|
| hyperframes | 먼저 읽는다. 렌더 계약, 작업 순서, 영상 종류별 레퍼런스 |
| hyperframes-cli | 초기화·검사·스냅샷·미리보기·렌더 |
| hyperframes-registry | 전환·자막·차트·키네틱 타이포 등 블록. 직접 만들기 전에 먼저 찾아본다 |
| media-use | 내레이션·배경음·효과음·이미지·전사·색보정 |
| video-edit-techniques | 영상 편집 기법 36선(컷 잇기·템포·소스 보완·완성도). 녹화 편집 스크립트(쉼 덜기·룸톤·컷 리스트→장면)와 편집 검수 체크리스트. 예시: `video/projects/edit-demo` |

- 스킬 문서의 `npx hyperframes <명령>`은 모두 `video/hf <명령>`으로 바꿔 실행한다. `npx hyperframes`, `npx skills`는 쓰지 않는다(버전 고정·텔레메트리 차단).
- 프로젝트는 `video/projects/<이름>/`에 만들고, `sample-lesson`처럼 `package.json` 스크립트, `hyperframes.json` registry(`v0.8.206`), GSAP 로컬 경로, 한글 글꼴을 맞춘다.
- 한글은 Pretendard(`assets/fonts/PretendardVariable.woff2`)를 `@font-face`로 선언한다. 내장 글꼴에는 한글이 없다.
- 한국어 내레이션에 로컬 Kokoro를 쓰지 않는다(한국어 미지원). Gemini·HeyGen·ElevenLabs 키나 녹음 파일이 없으면 그렇다고 말하고 멈춘다.
- 교육 내용(과학 원리, 수식, 연도, 수치)은 출처나 원리를 확인한 뒤에 애니메이션으로 만든다. 확인하지 못한 수치는 넣지 않거나 "예시"로 표시한다.
- 녹화 영상을 편집하거나 영상이 밋밋하다·끊긴다·늘어진다는 요청이면 `video-edit-techniques`를 읽고, 렌더 전에 그 스킬의 `references/review-checklist.md`로 검수한다. 잘라 붙인 이음점마다 문장의 뜻(부정어·조건·수치)이 바뀌지 않았는지 듣고 확인한다.
- `publish`, `cloud render`는 자료를 외부 서버로 올리므로 사용자가 직접 요청할 때만 쓴다.
- 여러 소스를 한 영상으로 마감(컷·J/L컷·역할별 음량·덕킹·LUT·FCP7 XML)할 때는 `video/videogen/`(VideoGen v2)을 쓴다. 사용법 `video/videogen/README.md`, 작업 규칙 `video/videogen/AGENTS.md`. 끝나면 `.venv/bin/pytest -q`가 전부 통과해야 한다.
