#!/usr/bin/env node
/**
 * 컷 리스트(JSON)를 HyperFrames 장면 파일로 바꾼다. 한 번의 녹화(강의·발표·인터뷰)를
 * 쉼 없이 이어 붙이면서, 이어 붙인 자리(점프컷)가 덜 튀게 아래 기법을 한꺼번에 적용한다.
 *
 *   기법 02 확대해 컷 가리기  : 컷마다 화면 크기를 번갈아(1.0 ↔ --punch) 바꿔 다른 컷처럼 보이게 한다.
 *   기법 06/07 J컷·L컷       : 소리 이음점과 그림 이음점을 --split 초만큼 어긋나게 둔다.
 *                              양수 = J컷(다음 소리가 먼저), 음수 = L컷(그림이 먼저 바뀜).
 *   기법 08/30 룸톤          : --roomtone 파일을 전체 길이로 깔아 컷 사이 배경 잡음이 끊기지 않게 한다.
 *   기법 10/12/36            : silence-cuts.mjs가 만든 구간을 그대로 쓴다.
 *   소리 이음점은 --fade 초씩 겹쳐 교차 페이드해 '딸깍' 소리를 없앤다.
 *
 *   node cutlist-to-scene.mjs cutlist.json --out compositions/aroll.html
 *        [--id aroll] [--src assets/lecture.mp4] [--punch 1.12] [--origin "50% 40%"]
 *        [--split 0.12] [--fade 0.012] [--roomtone assets/audio/roomtone.wav] [--roomtone-volume 1]
 *        [--grading '{"adjust":{"exposure":0.2,"temperature":-0.1}}'] [--width 1920] [--height 1080] [--json]
 *
 *   --grading  기법 23~25 노출·화이트 밸런스·색감 보정값을 A롤 구간 전부에 같은 값으로 붙인다.
 *              값은 먼저 한 구간에 `video/hf media-treatment --selector '#aroll-v1' --file <장면>
 *              --analyze --json`으로 재고 `--grading '<json>' --dry-run`으로 검증한 것을 쓴다.
 *
 * 컷 리스트 형식(사람이 고쳐도 된다):
 *   { "source": "assets/lecture.mp4", "fps": 30,
 *     "segments": [ { "id": "s01", "in": 0, "out": 4.2 },
 *                   { "id": "s02", "in": 5.1, "out": 9.0, "scale": 1.2, "split": -0.2 } ] }
 *   segment.scale  이 구간의 화면 배율(지정하면 --punch 교대 규칙보다 우선)
 *   segment.split  이 구간이 시작되는 이음점의 J/L 값(지정하면 --split보다 우선)
 *   segment.src    다른 파일에서 온 구간 = 끼워 넣는 컷(기법 04). 그림과 소리가 모두 바뀐다.
 *                  배율 교대·자동 J/L은 같은 파일끼리 이어질 때만 적용한다.
 *   segment.mute   true면 이 구간의 소리를 쓰지 않는다(룸톤이 메운다).
 *
 *   "overlays": [ { "src": "assets/broll.mp4", "seam": "s03", "dur": 2.0, "in": 0 },
 *                 { "src": "assets/chart.mp4", "at": 12.5, "dur": 3 } ]
 *   기법 01 B롤 덮기: A롤 소리는 그대로 두고 그림만 위에 덮는다(무음, 배율 영향 없음).
 *   overlay.seam   이 구간이 시작되는 그림 이음점을 덮는다. pre(기본 dur의 40%)초 전에 시작한다.
 *   overlay.at     출력 영상 기준 시작 시각(초). seam과 함께 쓰지 않는다.
 *   overlay.in     B롤 원본에서 쓸 시작 위치(초, 기본 0).
 *
 * 출력된 장면을 index.html에 올리는 태그와 이음점 시각(검수용)을 표준 오류로 알려 준다.
 */

import { readFileSync, writeFileSync, mkdirSync, realpathSync } from "node:fs";
import { dirname } from "node:path";
import { pathToFileURL } from "node:url";

function parseArgs(argv) {
  const o = {
    id: "aroll",
    out: null,
    src: null,
    punch: 1.12,
    origin: "50% 40%",
    split: 0.12,
    fade: 0.012,
    roomtone: null,
    roomtoneVolume: 1,
    grading: null,
    width: 1920,
    height: 1080,
    json: false,
  };
  const keys = {
    "--id": ["id", "s"],
    "--out": ["out", "s"],
    "--src": ["src", "s"],
    "--punch": ["punch", "n"],
    "--origin": ["origin", "s"],
    "--split": ["split", "n"],
    "--fade": ["fade", "n"],
    "--roomtone": ["roomtone", "s"],
    "--roomtone-volume": ["roomtoneVolume", "n"],
    "--grading": ["grading", "s"],
    "--width": ["width", "n"],
    "--height": ["height", "n"],
  };
  const rest = [];
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "-h" || a === "--help") { o.help = true; continue; }
    if (a === "--json") { o.json = true; continue; }
    const [flag, inline] = a.includes("=") ? a.split(/=(.*)/s, 2) : [a, undefined];
    if (keys[flag]) {
      const v = inline !== undefined ? inline : argv[++i];
      if (v === undefined) throw new Error(`${flag} 뒤에 값이 필요합니다.`);
      const [k, t] = keys[flag];
      o[k] = t === "n" ? Number(v) : v;
      if (t === "n" && !Number.isFinite(o[k])) throw new Error(`${flag} 값이 숫자가 아닙니다: ${v}`);
      continue;
    }
    rest.push(a);
  }
  o.cutlist = rest[0];
  if (o.grading) {
    let g;
    try { g = JSON.parse(o.grading); } catch { throw new Error("--grading은 JSON이어야 합니다."); }
    if (!g || typeof g !== "object" || Array.isArray(g)) throw new Error("--grading은 JSON 객체여야 합니다.");
    o.gradingAttr = JSON.stringify(g);
  }
  if (!/^[a-z][a-z0-9-]*$/.test(o.id)) throw new Error(`--id는 영문 소문자·숫자·하이픈만 씁니다: ${o.id}`);
  if (o.punch < 1 || o.punch > 2) throw new Error("--punch는 1(끔)~2 사이입니다. 1080p 원본은 1.2를 넘기면 흐려진다.");
  return o;
}

const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;");

/**
 * 이음점 계산. 모든 시각을 프레임 번호(정수)로 계산한 뒤 초로 바꾼다.
 * 소리는 빈틈없이 이어 붙이고(T_k), 그림 이음점만 split만큼 옮긴다.
 *
 * 초로 쓸 때: 시작 시각은 프레임 시각보다 아주 조금 앞(내림), 원본 위치(data-media-start)는
 * 아주 조금 뒤(올림)로 쓴다. 반올림한 1.567처럼 프레임 시각(47/30 = 1.56667)을 넘으면 그 프레임에
 * 클립이 늦게 나타나고, 2.066처럼 원본 프레임 시각(62/30)보다 앞서면 한 프레임 앞 그림을 가져온다.
 * 이 둘이 겹치면 이음점마다 2프레임씩 그림이 어긋난다(실측).
 */
export function plan(cut, o) {
  const fps = cut.fps || 30;
  const F = (t) => Math.round(t * fps); // 초 → 프레임
  const down = (f) => Math.floor((f / fps) * 1e4) / 1e4; // 프레임 → 초(내림, 4자리)
  const up = (f) => Math.ceil((f / fps) * 1e4 - 1e-9) / 1e4; // 프레임 → 초(올림, 4자리)
  const r4 = (t) => Math.round(t * 1e4) / 1e4;
  const segs = cut.segments.map((s, i) => {
    if (!(Number.isFinite(s.in) && Number.isFinite(s.out) && s.out > s.in)) throw new Error(`구간 ${s.id || i}의 in/out이 잘못됐습니다.`);
    const inF = F(s.in);
    const outF = F(s.out);
    if (outF <= inF) throw new Error(`구간 ${s.id || i}이 한 프레임보다 짧습니다.`);
    return { ...s, id: s.id || `s${i + 1}`, src: s.src || o.src || cut.source, inF, outF, dF: outF - inF };
  });
  // 소리 기준 프레임
  let tF = 0;
  for (const s of segs) {
    s.TF = tF;
    tF += s.dF;
  }
  const totalF = tF;
  // 이음점별 그림 오프셋(J>0, L<0). 원본 프레임이 겹쳐 반복되지 않도록 잘라낸 틈 안에서만 옮긴다.
  for (let k = 0; k < segs.length; k++) {
    const s = segs[k];
    if (k === 0) { s.splitF = 0; continue; }
    const prev = segs[k - 1];
    const want = F(Number.isFinite(s.split) ? s.split : o.split);
    const sameSource = prev.src === s.src;
    const half = Math.min(Math.floor(prev.dF / 2), Math.floor(s.dF / 2));
    // 다른 파일끼리는 원본 앞뒤 여유를 모르므로 자동 J/L을 하지 않는다(구간에 직접 적은 split만 쓴다).
    let allowed = sameSource ? Math.min(Math.max(0, s.inF - prev.outF), half) : Number.isFinite(s.split) ? half : 0;
    if (want < 0) allowed = Math.min(allowed, s.inF); // L컷: 원본 0초 앞으로는 갈 수 없다
    s.splitF = Math.sign(want) * Math.min(Math.abs(want), allowed);
  }
  // 배율: 같은 파일이 이어지는 점프컷마다 번갈아 바꾼다.
  let alt = false;
  for (let k = 0; k < segs.length; k++) {
    const s = segs[k];
    if (k > 0 && segs[k - 1].src === s.src) alt = !alt;
    else alt = false;
    s.scale = Number.isFinite(s.scale) ? s.scale : alt ? o.punch : 1;
  }
  const f = o.fade;
  for (let k = 0; k < segs.length; k++) {
    const s = segs[k];
    const next = segs[k + 1];
    // 그림 구간
    const vStartF = s.TF + s.splitF;
    const vEndF = next ? next.TF + next.splitF : totalF;
    s.vStart = down(vStartF);
    s.vDur = r4(down(vEndF) - s.vStart);
    s.vMedia = up(s.inF + s.splitF);
    // 소리 구간: 앞뒤로 fade만큼 늘려 이웃과 겹치게 한다(교차 페이드).
    const T = s.TF / fps;
    const head = Math.min(f, s.inF / fps, T);
    s.T = down(s.TF);
    s.split = r4(s.splitF / fps);
    s.aStart = r4(T - head);
    s.aMedia = r4(s.inF / fps - head);
    s.aDur = r4(s.dF / fps + head + (next ? f : 0));
    s.aFadeIn = r4(k === 0 ? 0 : 2 * f);
    s.aFadeOut = r4(next ? 2 * f : 0);
  }
  for (const s of segs) {
    s.vMedia += 0; // -0 → 0
    s.split += 0;
  }
  // 기법 01: B롤 덮기. 출력 시각 기준으로 프레임에 맞춰 놓는다.
  const overlays = (cut.overlays || []).map((ov, n) => {
    if (!ov.src || /^(https?:)?\/\//.test(ov.src)) throw new Error(`overlays[${n}].src는 assets/ 안의 로컬 파일이어야 합니다.`);
    if (!(Number.isFinite(ov.dur) && ov.dur > 0)) throw new Error(`overlays[${n}].dur(초)가 필요합니다.`);
    let startF;
    if (ov.seam) {
      const target = segs.find((s) => s.id === ov.seam);
      if (!target) throw new Error(`overlays[${n}].seam "${ov.seam}" 구간이 없습니다.`);
      const pre = Number.isFinite(ov.pre) ? ov.pre : ov.dur * 0.4;
      startF = target.TF + target.splitF - F(pre);
    } else if (Number.isFinite(ov.at)) startF = F(ov.at);
    else throw new Error(`overlays[${n}]에 seam 또는 at이 필요합니다.`);
    startF = Math.max(0, startF);
    const endF = Math.min(totalF, startF + F(ov.dur));
    if (endF <= startF) throw new Error(`overlays[${n}]이 영상 길이 밖에 있습니다.`);
    return {
      id: ov.id || `b${n + 1}`,
      src: ov.src,
      start: down(startF),
      dur: r4(down(endF) - down(startF)),
      media: up(F(ov.in || 0)),
    };
  });
  return { segs, overlays, total: down(totalF), fps };
}

export function renderScene(p, o) {
  const id = o.id;
  const cam = `${id}-cam`;
  const videos = p.segs
    .map(
      (s, k) =>
        `      <video id="${id}-v${k + 1}" class="clip ${id}-shot" src="${esc(s.src)}" muted playsinline\n` +
        `        data-start="${s.vStart}" data-duration="${s.vDur}" data-media-start="${s.vMedia}" data-hf-media-start-basis="local" data-track-index="1"` +
        (o.gradingAttr && s.src === p.segs[0].src ? `\n        data-color-grading="${esc(o.gradingAttr)}"` : "") +
        `></video>`,
    )
    .join("\n");
  const audios = p.segs
    .map((s, k) => [s, k])
    .filter(([s]) => !s.mute)
    .map(
      ([s, k]) =>
        `    <audio id="${id}-a${k + 1}" class="clip" src="${esc(s.src)}" data-volume="1"\n` +
        `      data-start="${s.aStart}" data-duration="${s.aDur}" data-media-start="${s.aMedia}" data-hf-media-start-basis="local"` +
        (s.aFadeIn ? ` data-fade-in="${s.aFadeIn}"` : "") +
        (s.aFadeOut ? ` data-fade-out="${s.aFadeOut}"` : "") +
        ` data-track-index="${2 + (k % 2)}"></audio>`,
    )
    .join("\n");
  const overlays = p.overlays.length
    ? `    <!-- 기법 01: B롤 덮기(A롤 소리는 계속, 그림만 덮음) -->\n` +
      p.overlays
        .map(
          (b) =>
            `    <video id="${id}-${esc(b.id)}" class="clip ${id}-shot" src="${esc(b.src)}" muted playsinline\n` +
            `      data-start="${b.start}" data-duration="${b.dur}" data-media-start="${b.media}" data-hf-media-start-basis="local" data-track-index="5"></video>`,
        )
        .join("\n") +
      "\n"
    : "";
  const room = o.roomtone
    ? `    <!-- 기법 08/30: 룸톤을 전체 길이로 깔아 컷 사이 배경 잡음을 일정하게 유지 -->\n` +
      `    <audio id="${id}-roomtone" class="clip" src="${esc(o.roomtone)}" data-volume="${o.roomtoneVolume}"\n` +
      `      data-start="0" data-duration="${p.total}" data-fade-in="0.2" data-fade-out="0.3" data-track-index="4"></audio>\n`
    : "";
  const sets = [`    tl.set("#${cam}", { scale: ${p.segs[0].scale}, transformOrigin: "${o.origin}" }, 0);`];
  for (let k = 1; k < p.segs.length; k++) {
    const s = p.segs[k];
    if (s.scale !== p.segs[k - 1].scale) sets.push(`    tl.set("#${cam}", { scale: ${s.scale} }, ${s.vStart}); // ${s.id}`);
  }
  // 타임라인 길이를 장면 길이에 맞춘다(마지막 상태 유지).
  sets.push(`    tl.set({}, {}, ${p.total});`);
  return `<!--
  cutlist-to-scene.mjs로 생성 (video-edit-techniques 스킬)
  구간 ${p.segs.length}개, 길이 ${p.total}초. punch=${o.punch}, split=${o.split}, fade=${o.fade}${o.roomtone ? `, roomtone=${o.roomtone}` : ""}
  다시 생성하면 이 파일을 덮어쓴다. 손으로 고친 B롤·자막은 별도 장면/오버레이에 둔다.
-->
<template>
  <style>
    #root {
      position: absolute;
      inset: 0;
      overflow: hidden;
      background: #000;
    }
    #${cam} {
      position: absolute;
      inset: 0;
    }
    .${id}-shot {
      position: absolute;
      left: 0;
      top: 0;
      width: 100%;
      height: 100%;
      object-fit: cover;
    }
  </style>
  <div id="root" data-composition-id="${id}" data-width="${o.width}" data-height="${o.height}">
    <!-- 카메라 래퍼: 확대·이동은 이 래퍼에만 준다(영상 요소에는 주지 않는다) -->
    <div id="${cam}" data-layout-allow-overflow>
${videos}
    </div>
${overlays}${audios}
${room}  </div>
  <script>
    const tl = gsap.timeline({ paused: true });
    // 기법 02: 점프컷마다 배율을 번갈아 바꾼다.
${sets.join("\n")}
    window.__timelines["${id}"] = tl;
  </script>
</template>
`;
}

function main() {
  let o;
  try { o = parseArgs(process.argv.slice(2)); } catch (e) { console.error(e.message); process.exit(2); }
  if (o.help || !o.cutlist || !o.out) {
    console.error("사용법: node cutlist-to-scene.mjs cutlist.json --out compositions/aroll.html [--id aroll] [--src assets/x.mp4] [--punch 1.12] [--origin \"50% 40%\"] [--split 0.12] [--fade 0.012] [--roomtone assets/audio/roomtone.wav] [--roomtone-volume 1] [--grading '{\"adjust\":{\"exposure\":0.1}}'] [--width 1920] [--height 1080] [--json]");
    process.exit(o.help ? 0 : 2);
  }
  const cut = JSON.parse(readFileSync(o.cutlist, "utf8"));
  if (!Array.isArray(cut.segments) || !cut.segments.length) { console.error("segments가 비어 있습니다."); process.exit(2); }
  if (!o.src && !cut.source) { console.error("원본 경로가 없습니다. --src assets/<파일>을 주세요."); process.exit(2); }
  if (/^(https?:)?\/\//.test(o.src || cut.source)) { console.error("원본은 프로젝트 assets/ 안의 로컬 파일이어야 합니다."); process.exit(2); }
  const p = plan(cut, o);
  mkdirSync(dirname(o.out) || ".", { recursive: true });
  writeFileSync(o.out, renderScene(p, o));
  const seams = p.segs.slice(1).map((s) => ({ id: s.id, audio: s.T, picture: s.vStart, split: s.split, scale: s.scale }));
  if (o.json) {
    process.stdout.write(JSON.stringify({ id: o.id, total: p.total, segments: p.segs.length, seams }, null, 2) + "\n");
  }
  console.error(`장면 ${o.out}: 구간 ${p.segs.length}개, ${p.total}초`);
  console.error(`index.html에 올리는 태그:\n  <div id="${o.id}" data-composition-id="${o.id}" data-composition-src="${o.out.replace(/^.*?(compositions\/)/, "$1")}" data-start="0" data-duration="${p.total}" data-track-index="1" data-width="${o.width}" data-height="${o.height}"></div>`);
  if (seams.length) console.error(`그림 이음점(검수용 snapshot --at): ${seams.map((s) => s.picture).join(",")}`);
}

// 경로에 공백·한글이 있거나 심볼릭 링크로 실행해도 맞도록 실제 경로의 URL로 비교한다.
if (process.argv[1] && import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href) main();
