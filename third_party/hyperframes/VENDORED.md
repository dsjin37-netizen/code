# HyperFrames 스킬 (vendored)

| 항목 | 값 |
|---|---|
| 출처 | https://github.com/heygen-com/hyperframes |
| 태그 | `v0.8.206` (2026-10-26) |
| 커밋 | `85fdc9aa888b4d26c8150fd09acae7b23fb392f5` |
| 라이선스 | Apache License 2.0 (`LICENSE`) |
| CLI | npm `hyperframes@0.8.206` — `video/package-lock.json`로 하위 의존성까지 고정 |

## 복사한 스킬

`skills/<이름>/` → `.claude/skills/<이름>/`

- `hyperframes` — 영상 제작 계약·작업 순서·장르별 레퍼런스 (먼저 읽는 스킬)
- `hyperframes-cli` — 초기화·검사·스냅샷·미리보기·렌더 명령
- `hyperframes-registry` — 전환·자막·차트·키네틱 타이포·3D 등 블록 약 450개
- `media-use` — 내레이션(TTS)·배경음·효과음·이미지·자막용 전사·색보정

## 원본과 다른 점

- 테스트 파일(`*.test.mjs`, `*.test.js`, `*.test.ts`, `*_test.py`)와 효과음 `media-use/audio/assets/sfx/*.mp3`(19개)를 뺐다. 나머지 파일은 원본과 바이트 단위로 같다.
- 스킬 본문은 고치지 않았다. 대신 `npx hyperframes` 대신 `video/hf` 래퍼를 쓰도록 `CLAUDE.md`와 `.claude/settings.json` 권한 규칙으로 안내한다.

## 무결성 확인

효과음까지 확인하려면 먼저 `video/hf --version`을 한 번 실행한다(빠진 mp3를 채운다).

```bash
cd .claude/skills && sha256sum -c --quiet ../../third_party/hyperframes/SHA256SUMS && echo OK
```

## 효과음

`media-use/audio/assets/sfx/*.mp3`는 Pixabay Content License 음원이다(`CREDITS.md` 참고). 영상 안에 넣어 쓰는 것은 상업적 용도까지 허용되지만, 음원 파일만 따로 배포하는 것은 금지되어 있다. 그래서 공개 저장소에는 넣지 않고(`.gitignore`), `video/hf`가 `video/package-lock.json`으로 고정한 npm 패키지에서 같은 파일을 복사한다. 해시는 `SHA256SUMS`에 있다.

## 업데이트 절차

`docs/skill_policy.md`의 "HyperFrames 업데이트" 항목을 따른다.
