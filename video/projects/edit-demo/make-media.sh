#!/usr/bin/env bash
# 데모용 합성 소스를 만든다. 네트워크를 쓰지 않고 ffmpeg만 쓴다.
# 실제 강의 녹화 대신 쓰는 시험용 화면·소리이므로 커밋하지 않는다(assets/generated/).
set -euo pipefail
cd "$(dirname "$0")"
G=assets/generated
mkdir -p "$G"

# 1) 강의 녹화 대용 (20초, 1920x1080, 30fps)
#    - 화면: 시험 패턴을 일부러 어둡고 붉게 만든다 → 23 노출·24 화이트 밸런스 보정 대상
#    - 소리: 말 대신 1.3초 소리 + 0.7초 쉼 반복 → 10 쉼 덜기·12 말끝 자르기
#    - 잔잔한 잡음(분홍 잡음) → 08·30 룸톤
ffmpeg -v error -y \
  -f lavfi -i "testsrc2=size=1920x1080:rate=30:duration=20" \
  -f lavfi -i "aevalsrc='0.4*sin(2*PI*(220+40*floor(t/2))*t)*(lt(mod(t,2.0),1.3))':s=48000:d=20" \
  -f lavfi -i "anoisesrc=color=pink:amplitude=0.012:d=20:r=48000:seed=7" \
  -filter_complex "[0:v]eq=brightness=-0.08:gamma=0.82,colorbalance=rs=0.10:gs=-0.02:bs=-0.10[v];[1:a][2:a]amix=inputs=2:normalize=0[a]" \
  -map "[v]" -map "[a]" -c:v libx264 -pix_fmt yuv420p -preset veryfast -g 30 \
  -c:a aac -b:a 128k -shortest "$G/lecture.mp4"

# 2) B롤 대용 (6초): 현미경 관찰처럼 보이는 생명 게임 패턴 → 01 B롤 덮기
ffmpeg -v error -y \
  -f lavfi -i "life=size=480x270:rate=30:ratio=0.12:seed=3:mold=8:life_color=#cfe8ff:death_color=#0d1b2a:mold_color=#3a5a7a" \
  -t 6 -vf "scale=1920:1080:flags=neighbor" -c:v libx264 -pix_fmt yuv420p -preset veryfast "$G/board.mp4"

# 3) 정지 사진 대용 (2400x1350): 19 사진에 움직임 주기
ffmpeg -v error -y -f lavfi -i "mandelbrot=size=2400x1350:rate=1:start_scale=2.5:inner=mincol" \
  -vf "hue=s=0.45,eq=gamma=0.92" -frames:v 1 "$G/photo.png"

ls -la "$G"
