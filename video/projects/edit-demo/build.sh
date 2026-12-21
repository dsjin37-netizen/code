#!/usr/bin/env bash
# 데모 빌드: 소스 → 컷 리스트 → 룸톤 → A롤 장면 → 검사.
# 기법 번호는 .claude/skills/video-edit-techniques/ 의 카드 번호다.
set -euo pipefail
cd "$(dirname "$0")"
T=../../../.claude/skills/video-edit-techniques/scripts
G=assets/generated

[ -f "$G/lecture.mp4" ] || ./make-media.sh

# 28 전환 효과음: 라이선스 때문에 커밋하지 않는다. video/hf가 npm 패키지에서 채운 파일을 복사한다.
../../hf --version >/dev/null
mkdir -p assets/sfx
cp ../../../.claude/skills/media-use/audio/assets/sfx/whoosh-short.mp3 assets/sfx/

# 10 쉼 덜기 · 12 말끝 자르기 · 36 마지막 1초 덜기
node "$T/silence-cuts.mjs" "$G/lecture.mp4" --src "$G/lecture.mp4" --out cutlist.json
# 사람이 정한 편집(01 B롤 덮기, 구간별 배율)을 합친다. 컷 리스트를 다시 만들어도 edits.json은 남는다.
node "$T/merge-edits.mjs" cutlist.json edits.json

# 08 룸톤 (이 녹음은 쉼이 0.7초라 창을 0.5초로 준다)
node "$T/roomtone.mjs" "$G/lecture.mp4" --out "$G/roomtone.wav" --length 25 --window 0.5

# 02 확대 교대 · 06 J컷 · 01 B롤 · 23 노출 보정 (grading.json은 media-treatment --analyze로 정한 값)
node "$T/cutlist-to-scene.mjs" cutlist.json --out compositions/aroll.html --grading "$(cat grading.json)"

../../hf check
