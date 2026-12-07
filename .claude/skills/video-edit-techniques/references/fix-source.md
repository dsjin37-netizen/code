# 19–27 아쉬운 소스 보완하기

교육 자료는 촬영 조건을 고를 수 없는 경우가 많다. 교실 형광등 아래 휴대폰 녹화, 오래된 사진, 손으로 들고 찍은 실험 장면 같은 소스다. 이 장은 그런 소스를 원본은 그대로 두고 HyperFrames 속성으로 고치는 방법이다.

원칙:
- 원본 파일은 덮어쓰지 않는다. 새 파일이 꼭 필요한 처리(흔들림 보정 21, 프레임 보간 26)만 `assets/derived/`에 만든다.
- 색·노출·그레인은 `video/hf media-treatment`로 한다. CSS `filter`는 쓰지 않는다(`/hyperframes` 계약).
- 확대·이동·자르기는 매체가 아닌 래퍼에 준다.
- 보정은 "자연스럽게 보이는 것"까지만 한다. 교육 자료(실험 결과의 색, 표본 사진)의 색을 바꾸면 내용이 바뀐다.

---

## 19 사진에 움직임 주기

**카드**: 정지 사진을 확대·이동해 움직이는 화면처럼 보이게 한다.

**교육 영상에서**: 역사 사료, 인물 사진, 현미경 사진, 지도처럼 영상이 없는 자료에 쓴다. 움직임의 방향이 시선을 이끈다. 인물 사진은 얼굴 쪽으로 다가가고, 지도는 설명하는 지역 쪽으로 이동한다.

**기준**
- 4~8초 동안 1.00 → 1.08(`/hyperframes` film.md). 1.15를 넘으면 흐려지고 어지럽다.
- 이동은 화면 폭의 2~4%. 확대와 이동 중 하나만 크게 쓴다.
- 일정한 속도(`ease: "none"` 또는 `"sine.inOut"`). 빠르게 시작하는 easing은 카메라가 흔들린 것처럼 보인다.
- 사진 여러 장이 이어지면 방향을 바꾼다(확대 → 축소 → 왼쪽 이동).

**HyperFrames 구현**
```html
<div id="photo-wrap" style="position:absolute; inset:0; overflow:hidden">
  <div id="photo-move" style="position:absolute; inset:0">
    <img id="photo" src="assets/photos/sejong.jpg" style="width:100%; height:100%; object-fit:cover">
  </div>
</div>
```
```js
tl.fromTo("#photo-move", { scale: 1.0, xPercent: 0 }, { scale: 1.08, xPercent: -2, transformOrigin: "60% 35%", duration: 6, ease: "sine.inOut" }, 0);
```
- 사진 해상도는 출력 해상도 × 1.1 이상이어야 한다. 작은 사진은 확대하지 말고 배경을 흐리게 깐 액자 구성으로 쓴다.
- 위 GSAP 두 줄이면 충분하다. 확대와 함께 화면 전환이 필요하면 `video/hf catalog --query "zoom" --json`에서 블록을 찾는다.

**주의**: 사료·작품 사진은 출처를 화면 구석이나 끝 자막에 적는다.

---

## 20 구도 조정

**카드**: 위치와 크기를 조정해 균형 잡힌 구도로 만든다.

**교육 영상에서**: 강사가 화면 한가운데에 있어서 설명 자료를 띄울 공간이 없을 때 쓴다. 인물을 1/3 선으로 옮기고 반대쪽에 도표나 키워드를 둔다. 시선이 향한 쪽을 비운다(09).

**기준**
- 3분할: 눈높이는 위에서 1/3 선, 얼굴은 좌우 1/3 선 근처에 둔다.
- 머리 위 여백(헤드룸)은 화면 높이의 5~10%. 너무 크면 인물이 가라앉아 보인다.
- 옮긴 뒤 빈 가장자리가 생기지 않게 확대를 함께 준다. `x`를 화면 폭의 10% 옮기면 최소 1.1배 확대가 필요하다(1 + 2×이동 비율).

**HyperFrames 구현**: A롤 장면이면 루트에서 장면 호스트를 감싼 래퍼에, 단독 영상이면 영상의 래퍼에 `tl.set`으로 준다.
```js
tl.set("#stage", { scale: 1.15, xPercent: -7, transformOrigin: "50% 40%" }, 0);
```
확인은 `../../hf snapshot --at <시각>`으로 하고, 가장자리에 검은 띠가 없는지 본다.

---

## 21 흔들림 보정

**카드**: 손떨림을 줄여 보기 편한 화면으로 만든다.

**교육 영상에서**: 손에 들고 찍은 실험·현장 영상, 휴대폰으로 찍은 판서에 쓴다. 의도한 카메라 이동(따라가기)은 보정하지 않는다.

**구현**: HyperFrames에는 흔들림 보정 기능이 없다. 렌더 전에 ffmpeg로 새 파일을 만든다.
```bash
mkdir -p assets/derived
# 이 컨테이너의 ffmpeg: deshake만 있다(빠르고 약함)
ffmpeg -i assets/lab.mp4 -vf "deshake=rx=32:ry=32,crop=iw*0.92:ih*0.92,scale=1920:1080" -c:a copy assets/derived/lab-stable.mp4
# vidstab이 있는 ffmpeg(로컬 PC 등)는 두 단계로 더 강하게 보정한다
ffmpeg -i assets/lab.mp4 -vf vidstabdetect=shakiness=6:result=assets/derived/lab.trf -f null -
ffmpeg -i assets/lab.mp4 -vf "vidstabtransform=input=assets/derived/lab.trf:smoothing=20:zoom=4,unsharp=5:5:0.6" -c:a copy assets/derived/lab-stable.mp4
```
- vidstab 지원 여부: `ffmpeg -hide_banner -filters | grep vidstab`.
- 보정하면 가장자리가 잘려서 화면이 4~8% 확대된다. 확대로 컷 가리기(02)와 겹치면 너무 커지니 `--punch`를 1.08 정도로 낮춘다.
- 원본과 보정본을 나란히 snapshot으로 비교하고, 물결처럼 휘는 왜곡(젤로 현상)이 생기면 `smoothing`을 낮춘다.

---

## 22 불필요한 부분 자르기

**카드**: 화면 가장자리에 비친 불필요한 것을 잘라 낸다.

**교육 영상에서**: 화면 녹화의 작업 표시줄·브라우저 탭·알림, 교실 녹화 구석의 학생 얼굴, 칠판 옆 게시물을 잘라 낸다. 개인 정보(이름표, 메신저 알림, 이메일 주소)는 반드시 처리한다.

**HyperFrames 구현**
- 확대해서 밀어내기: 20과 같이 래퍼에 `scale`과 `xPercent`/`yPercent`를 준다. 가장 간단하다.
- 일부만 가리기(화면 녹화의 한 영역 강조): 안쪽 래퍼에 `clip-path: inset(top right bottom left)`를 주고 바깥에 배경을 깐다.
  ```html
  <div id="rec-wrap" style="position:absolute; inset:0; background:#111">
    <div id="rec-crop" style="position:absolute; inset:0; clip-path: inset(6% 0 8% 0)">
      <video id="rec" class="clip" ...></video>
    </div>
  </div>
  ```
- 개인 정보가 잠깐만 나오면 그 구간에만 단색 상자(`<div class="clip">`, 배경색은 주변과 비슷하게)를 위에 올려 덮는다. `media-treatment`의 블러·픽셀화는 영상 전체에 걸리므로 일부 영역 가리기에는 맞지 않는다. 덮은 뒤 snapshot으로 글자가 완전히 안 보이는지 확인한다.

**주의**: 잘라 낸 뒤 해상도가 출력보다 낮아지면(1080p 원본을 1.3배 이상) 글자가 뭉개진다. 화면 녹화는 처음부터 녹화 영역을 좁혀 찍는 편이 낫다.

---

## 23 노출 보정

**카드**: 어둡거나 밝은 영상을 보기 좋은 밝기로 맞춘다.

**교육 영상에서**: 창을 등진 강사(역광), 형광등 아래 어두운 교실, 하얗게 날아간 화이트보드.

**HyperFrames 구현**: 먼저 잰다.
```bash
../../hf media-treatment --selector '#aroll-v1' --file compositions/aroll.html --analyze --json
```
- 결과의 `measured.yAvg`(평균 밝기, 0~255), `shadowClipRisk`·`highlightClipRisk`(잘림 위험), `diagnosis`, `suggestedPatch`를 본다. 얼굴이 주인공인 영상은 평균보다 얼굴 밝기가 중요하므로 snapshot으로 함께 본다.
- 적용은 `exposure`(−2~2) 하나로 시작하고, 얼굴만 어두운 역광이면 `shadows`를 올리고 `highlights`를 내린다.
  ```bash
  ../../hf media-treatment --selector '#aroll-v1' --file compositions/aroll.html \
    --grading '{"adjust":{"exposure":0.12,"shadows":0.10,"highlights":-0.08}}' --dry-run
  ```
  `--dry-run`으로 확인한 뒤 `--apply`.
- 컷 리스트로 만든 장면은 모든 구간에 같은 값이 들어가야 한다. 하나씩 적용하지 말고 `cutlist-to-scene.mjs --grading '<같은 JSON>'`으로 다시 만든다.
- 사람 얼굴이 나오면 `media-use`의 media-treatment-recipes.md "Natural Portrait" 범위(exposure −0.06~0.14 등)를 넘지 않는다.

**주의**: 노출을 올리면 잡음도 커진다. 어두운 영상을 0.3 이상 올려야 하면 화면을 다시 찍는 편이 낫다고 사용자에게 알린다.

---

## 24 화이트 밸런스

**카드**: 색이 치우친 영상을 자연스러운 색으로 맞춘다.

**교육 영상에서**: 형광등의 초록 기운, 백열등의 주황 기운, 창가의 파란 기운. 하얀 칠판·종이가 하얗게 보이면 맞은 것이다.

**HyperFrames 구현**
- `--analyze`의 `measured.uAvg`(파랑-노랑 축)와 `vAvg`(빨강-초록 축)를 본다. 0~255 단위이고 128이 중립이다. 하얀 물체가 많이 보이는 장면에서 잰 값이 128에서 벗어난 만큼 치우친 것이다(`uAvg`가 크면 파랑, `vAvg`가 크면 빨강 쪽). 화면 전체 평균이라 피사체 색에도 영향을 받으므로 `diagnosis`와 snapshot을 함께 본다.
- `temperature`로 파랑↔노랑을, `tint`로 초록↔자홍을 조절한다. 보통 ±0.05~0.15 범위다.
- 화면 속 흰 물체(칠판, 종이, 흰 셔츠)를 snapshot으로 확대해 보고, 회색에 가까운지 확인한다.

**주의**: 실험 결과 색(리트머스, 불꽃 반응, 염색 표본)이 내용인 장면은 흰색 기준으로만 맞추고 그 색을 따로 조절하지 않는다. 색을 바꾸면 사실이 바뀐다.

---

## 25 컷 사이 색감 맞추기

**카드**: 앞뒤 컷의 밝기와 색감을 맞춘다.

**교육 영상에서**: 카메라 두 대(정면·측면), 다른 날 찍은 녹화, 휴대폰 B롤과 카메라 A롤을 이을 때 색이 튀면 다른 장소처럼 보인다.

**HyperFrames 구현**
1. 기준 클립 하나를 정하고(보통 A롤), 각 클립을 `--analyze`로 잰다.
2. `yAvg` 차이는 `exposure`로, `uAvg`·`vAvg` 차이는 `temperature`·`tint`로, `satAvg` 차이는 `saturation`으로 줄인다. 한 번에 다 맞추지 말고 밝기 → 색 → 채도 순서로 한 번씩 조절하고 다시 잰다.
3. B롤은 `cutlist-to-scene.mjs`의 `--grading`이 적용되지 않는다(원본이 다르기 때문). 생성된 장면에서 B롤 `<video>`에 따로 적용한다.
   ```bash
   ../../hf media-treatment --selector '#aroll-b1' --file compositions/aroll.html --grading '{"adjust":{"exposure":-0.05,"temperature":0.06}}' --apply
   ```
   장면을 다시 생성하면 이 값이 사라지므로, 생성 → B롤 보정 순서를 지킨다.
4. 이음점 앞뒤를 snapshot으로 나란히 보고 판단한다. 숫자가 같아도 피사체가 다르면 다르게 보일 수 있다.

**기준**: `yAvg` 차이 8 이하, `uAvg`/`vAvg` 차이 3 이하(0~255 단위)면 대체로 자연스럽다. 경험값이므로 장면에 따라 눈으로 최종 판단한다.

---

## 26 슬로모션 연출

**카드**: 결정적 순간을 천천히 보여 준다.

**교육 영상에서**: 물방울이 떨어지는 순간, 화학 반응의 시작, 운동 동작의 핵심 자세, 공이 튀는 순간처럼 실제 속도로는 보이지 않는 현상을 보여 준다. 교육 영상에서 슬로모션은 효과가 아니라 관찰 도구다.

**기준**
- 원본이 60fps 이상이면 0.5배(30fps 출력), 120fps면 0.25배까지 자연스럽다.
- 30fps 원본을 0.5배로 늦추면 같은 프레임이 두 번씩 나와서 뚝뚝 끊긴다. 이때는 프레임 보간으로 새 파일을 만든다.
- 핵심 순간 앞뒤 0.5초만 늦추고, 14 스피드 램프로 들어가고 나온다.

**HyperFrames 구현**
```html
<video id="drop" class="clip" src="assets/drop-120fps.mp4" muted playsinline
  data-start="20" data-duration="4" data-media-start="1.5" data-playback-rate="0.25"></video>
```
- 일정한 슬로모션은 `data-playback-rate`, 들어가고 나오는 슬로모션은 `data-automation`의 `rate` 레인(14)을 쓴다.
- 30fps 원본의 프레임 보간(느리다. 짧은 구간만):
  ```bash
  ffmpeg -ss 1.5 -t 1.2 -i assets/drop.mp4 -vf "minterpolate=fps=120:mi_mode=mci:mc_mode=aobmc:vsbmc=1" -an assets/derived/drop-120.mp4
  ```
  보간 결과는 빠르게 움직이는 가장자리가 녹아내린 것처럼 깨질 수 있다. snapshot으로 확인하고, 깨지면 보간 없이 0.5배로 쓰거나 다시 찍는다.
- 늦춘 구간의 원래 소리는 낮고 늘어지므로 `muted`로 두고 효과음(28)이나 음악으로 채운다.

**주의**: 슬로모션 구간에는 화면 구석에 "0.25배속" 같은 표시를 넣으면 학습자가 실제 속도를 오해하지 않는다.

---

## 27 질감 덧입히기

**카드**: 노이즈나 필름 질감을 더해 깊이를 준다.

**교육 영상에서**: 역사 단원의 옛 기록 느낌, 회상 장면, 여러 출처의 소스를 하나의 분위기로 묶을 때 쓴다. 너무 매끈한 모션그래픽에 약한 그레인을 깔면 화면이 덜 인공적으로 보인다.

**HyperFrames 구현**
- 영상·사진 자체에: `media-treatment`의 `details`.
  ```bash
  ../../hf media-treatment --selector '#archive' --file compositions/history.html \
    --grading '{"details":{"grain":0.10,"grainSize":0.2,"grainRoughness":0.6,"vignette":0.10}}' --apply
  ```
  필름 느낌 범위는 grain 0.08~0.16, vignette 0.08~0.16(`media-use` media-treatment-recipes.md). 자연스러운 보정만 원하면 grain은 0.
- 화면 전체 위에: 레지스트리 블록 `grain-overlay`(필름 그레인), `light-leak`(빛 번짐). 설치는 `../../hf add <블록>`, 찾기는 `../../hf catalog --query "grain" --json`.

**주의**
- 그레인은 압축하면 뭉개지거나 용량을 크게 늘린다. 유튜브용이면 grain 0.12 이하로 쓰고 렌더 결과를 직접 확인한다.
- 글자·도표 위에는 질감을 얹지 않는다. 읽기 어려워진다. 질감은 영상·사진 레이어에만 준다.
