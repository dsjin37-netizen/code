# 편집 기법 데모 — 강의 녹화 편집 (19.6초)

`video-edit-techniques` 스킬(영상 편집 기법 36선)을 실제로 적용해 본 프로젝트다. 실제 강의 녹화 대신 ffmpeg로 만든 합성 소스를 쓰므로, 화면 내용이 아니라 **편집 방법**을 보는 용도다. 새 녹화 편집 프로젝트를 만들 때 `build.sh`, `edits.json`, `index.html` 구조를 출발점으로 쓴다.

- 스킬: `/hyperframes`를 먼저 읽고, 편집 기법은 `/video-edit-techniques`, 명령은 `/hyperframes-cli`.
- 명령: 스킬 문서의 `npx hyperframes <명령>`은 모두 `../../hf <명령>`으로 바꿔 실행한다.
- 한글 글꼴: `assets/fonts/PretendardVariable.woff2` (장면 파일마다 `@font-face`).

## 만들기

```bash
./build.sh         # 합성 소스 생성(처음 한 번) → 쉼 덜기 → edits.json 합치기 → 룸톤 → A롤 장면 → 검사
npm run render     # output/video.mp4 (클라우드 컨테이너에서 약 4분)
```

`assets/generated/`(합성 소스·룸톤)와 `output/`은 커밋하지 않는다. 같은 명령이면 같은 파일이 나온다(두 번 빌드해 `cutlist.json`, `compositions/aroll.html`, 소스 파일 해시가 같음을 확인).

## 파일

| 파일 | 하는 일 |
|---|---|
| `make-media.sh` | 합성 소스 생성: 강의 녹화 대용(일부러 어둡게, 1.3초 소리·0.7초 쉼 반복, 잔잡음), B롤 대용(생명 게임 패턴), 사진 대용(만델브로트) |
| `edits.json` | 사람이 정한 편집. B롤 덮기 위치, 구간 s10 배율 1 |
| `grading.json` | 노출 보정값. `media-treatment --analyze`로 정했다 |
| `build.sh` | 위 파일과 스킬 스크립트로 `cutlist.json`, `compositions/aroll.html`을 만든다 |
| `cutlist.json`, `compositions/aroll.html` | 빌드 결과(예시로 커밋). 직접 고치지 말고 `edits.json`·`grading.json`을 고친 뒤 다시 빌드한다 |
| `compositions/keycard.html` | 이음점을 덮는 키워드 카드 |
| `compositions/photo.html` | 사진 움직임 + 정리 문장 |
| `index.html` | 장면 배치, 펀치 인/아웃, 팬 전환, 룸톤, 효과음 |

## 적용한 기법과 확인 결과

| 시각 | 기법 | 구현 | 렌더에서 확인한 것 |
|---|---|---|---|
| 전체 | 10 쉼 덜기 · 12 말끝 · 36 끝 | `silence-cuts.mjs` | 20초 → 15.4초, 쉼 0.7초 → 약 0.23초, 끝 0.4초 |
| 이음점마다 | 02 확대로 컷 가리기 | `cutlist-to-scene.mjs` 1.12배 교대 | 1.0/1.12배가 번갈아 나옴 |
| 이음점마다 | 06 J컷 | `--split` 기본 0.12초 | 그림 이음점이 소리 이음점보다 0.133초(4프레임) 늦음 |
| 5.3–7.3초 | 01 B롤 덮기 | `edits.json` overlays (이음점 s05 0.8초 앞부터 2초) | 이음점 6.1초가 B롤에 가려짐, 강의 소리는 이어짐 |
| 0–15.4초 | 23 노출 보정 | `grading.json` → 모든 A롤 구간에 같은 값 | 평균 밝기(Y) 107 → 128 (어둡게 만들기 전 원본 126) |
| 10.3–12.3초 | 03 글자로 가리기 · 31 강조 · 32 한 메시지 | `keycard.html` | 이음점 10.7·12.23초를 덮음, "말끝"만 색 강조 |
| 12.6–13.77초 | 15 펀치 인 · 16 펀치 아웃 | `#stage` 래퍼 1.18배 → 이음점 s10에서 1.0 | 합친 배율 1.18(1080p 한도 1.2 이내) |
| 15.1–15.4초 | 35 팬과 블러 · 28 효과음 | 래퍼 이동 0.3초 + 사진의 media-treatment blur 0.6 → 0, `whoosh-short` 정점 15.283초 | 효과음 소리 크기 정점이 15.2–15.3초 구간, 들어오는 사진이 흐렸다가 선명해짐 |
| 15.1–19.6초 | 19 사진 움직임 · 36 끝맺음 | 1.00 → 1.08, 4.5초, `sine.inOut` | 정리 문장 3초 이상 보인 뒤 끝 |
| 0–19.6초 | 08·29·30 룸톤 | 루트에 룸톤 한 줄(A롤이 끝난 뒤에도 이어짐) | −60 dB 아래 0.3초 이상 무음 없음 |

## 검사 결과 메모 (2026-12-07)

`check` 통과(오류 0). 남은 경고는 컨테이너의 소프트웨어 GPU가 내는 `console_warning`(GL Driver Message)뿐이다.

알게 된 점:
- 루트의 `data-motion-blur="on"`은 화면 전체 크기로 움직이는 래퍼를 흐리지 않는다(`motion_blur_no_movers`, 렌더에서도 흐림 없음). 그래서 35의 흐림은 media-treatment blur 애니메이션으로 했다.
- 레지스트리 `whip-pan` 블록은 정지 장면을 한 번 찍어 섞는 방식이라 재생 중인 영상에는 맞지 않는다.
- 이 녹음은 쉼이 0.7초라 룸톤 창 기본값(1.5초)에 소리가 섞였다. `roomtone.mjs`가 경고했고, `--window 0.5`로 해결했다.
