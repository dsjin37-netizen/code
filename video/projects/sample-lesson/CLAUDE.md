# 샘플 교육 영상 — 광합성 (12초)

HyperFrames 설치 확인용 샘플이자 새 교육 영상의 출발점이다. 작업 규칙은 저장소 루트 `CLAUDE.md`의 "교육 영상 제작" 절과 `video/README.md`를 따른다.

- 스킬: `/hyperframes`를 먼저 읽고, 명령은 `/hyperframes-cli`, 블록은 `/hyperframes-registry`, 내레이션·음악·효과음은 `/media-use`.
- 명령: 스킬 문서의 `npx hyperframes <명령>`은 모두 `../../hf <명령>`으로 바꿔 실행한다.
- 한글 글꼴: `assets/fonts/PretendardVariable.woff2`. 장면 파일마다 `@font-face`를 선언한다(`compositions/*.html` 참고).
- GSAP: `assets/vendor/gsap/gsap.min.js`를 쓴다. `../../hf`를 처음 실행할 때 자동으로 복사된다.

## 구성

| 장면 | 파일 | 시간 | 내용 |
|---|---|---|---|
| question | `compositions/question.html` | 0–3.6초 | 질문으로 시작: "식물은 무엇을 먹고 자랄까?" |
| diagram | `compositions/diagram.html` | 3.6–8.6초 | 잎 그림에 햇빛·이산화탄소·물이 들어가고 산소·포도당이 나오는 과정을 하나씩 추가 |
| equation | `compositions/equation.html` | 8.6–12초 | 화학식과 한 줄 요약 |

## 명령

```bash
npm run check      # 검사 (오류 0이어야 함)
npm run snapshot -- --at 1,5,10   # 해당 초의 화면을 PNG로 확인
npm run dev        # 브라우저 미리보기
npm run render     # output/video.mp4
```

## 검사 결과 메모 (2026-11-03)

`check` 결과 ok. 남은 경고 `connector_detached`/`connector_orphan`은 화살표 끝이 HTML 요소가 아니라 SVG 도형(해, 잎)에 닿아 있어서 생긴다. 스냅샷과 렌더 결과에서 화살표가 도형에 붙어 있는 것을 눈으로 확인했다.
