#!/usr/bin/env node
/**
 * 녹음에서 가장 조용한 구간(룸톤)을 찾아, 원하는 길이의 끊김 없는 배경음 파일로 만든다.
 * 기법 08(룸톤으로 컷 잇기)·30(룸톤으로 무음 메우기)에 쓴다.
 *
 *   node roomtone.mjs <media> --out assets/audio/roomtone.wav [--length 60] [--window 1.5]
 *        [--search-start 0] [--search-end <끝>]
 *
 *   --window   찾을 조용한 구간의 길이(초). 1~2초면 충분하다.
 *   --length   만들 배경음 길이(초). 영상 전체 길이 이상으로 준다.
 *
 * 순방향 + 역방향을 이어 붙인 뒤 반복하므로 반복 이음새에서 파형이 끊기지 않는다(딸깍 소리 없음).
 * 같은 녹음에서 뽑았으므로 data-volume="1"로 깔면 원래 잡음 수준과 같다.
 * 디지털 무음(완전한 0)은 룸톤으로 쓰지 않는다. ffmpeg가 PATH에 있어야 한다.
 */

import { spawnSync } from "node:child_process";
import { mkdirSync, realpathSync } from "node:fs";
import { dirname } from "node:path";
import { pathToFileURL } from "node:url";

const SR = 16000; // 분석용 샘플레이트
const HOP = 0.05; // 50ms 단위로 에너지 측정

function parseArgs(argv) {
  const o = { length: 60, window: 1.5, searchStart: 0, searchEnd: Infinity, out: null };
  const keys = { "--length": "length", "--window": "window", "--search-start": "searchStart", "--search-end": "searchEnd", "--out": "out" };
  const rest = [];
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "-h" || a === "--help") { o.help = true; continue; }
    const [flag, inline] = a.includes("=") ? a.split(/=(.*)/s, 2) : [a, undefined];
    if (keys[flag]) {
      const v = inline !== undefined ? inline : argv[++i];
      if (v === undefined) throw new Error(`${flag} 뒤에 값이 필요합니다.`);
      o[keys[flag]] = flag === "--out" ? v : Number(v);
      if (flag !== "--out" && !Number.isFinite(o[keys[flag]])) throw new Error(`${flag} 값이 숫자가 아닙니다: ${v}`);
      continue;
    }
    rest.push(a);
  }
  o.media = rest[0];
  return o;
}

function frameEnergies(media) {
  const r = spawnSync("ffmpeg", ["-v", "error", "-i", media, "-map", "0:a:0", "-ac", "1", "-ar", String(SR), "-f", "s16le", "-"], {
    maxBuffer: 1024 * 1024 * 1024,
  });
  if (r.error || r.status !== 0) throw new Error(`오디오를 읽지 못했습니다: ${media}\n${r.stderr ? r.stderr.toString().slice(-500) : r.error}`);
  const buf = r.stdout;
  const n = Math.floor(buf.length / 2);
  const hop = Math.round(SR * HOP);
  const frames = [];
  for (let start = 0; start + hop <= n; start += hop) {
    let sum = 0;
    let zero = true;
    for (let j = 0; j < hop; j++) {
      const s = buf.readInt16LE((start + j) * 2) / 32768;
      if (s !== 0) zero = false;
      sum += s * s;
    }
    frames.push({ rms: Math.sqrt(sum / hop), zero });
  }
  return frames;
}

export function quietestWindow(frames, windowS, searchStart, searchEnd) {
  const w = Math.max(1, Math.round(windowS / HOP));
  const first = Math.max(0, Math.floor(searchStart / HOP));
  const last = Math.min(frames.length, Number.isFinite(searchEnd) ? Math.floor(searchEnd / HOP) : frames.length);
  let best = null;
  for (let i = first; i + w <= last; i++) {
    let sum = 0;
    let digitalSilence = false;
    for (let j = i; j < i + w; j++) {
      if (frames[j].zero) { digitalSilence = true; break; }
      sum += frames[j].rms;
    }
    if (digitalSilence) continue;
    // 평균이 낮고, 그 안에서 튀는 소리가 없는 구간을 고른다.
    let peak = 0;
    for (let j = i; j < i + w; j++) peak = Math.max(peak, frames[j].rms);
    const mean = sum / w;
    const score = mean + 0.5 * peak;
    if (!best || score < best.score) best = { start: i * HOP, mean, peak, score };
  }
  return best;
}

const db = (x) => (x > 0 ? 20 * Math.log10(x) : -Infinity);

function main() {
  let o;
  try { o = parseArgs(process.argv.slice(2)); } catch (e) { console.error(e.message); process.exit(2); }
  if (o.help || !o.media || !o.out) {
    console.error("사용법: node roomtone.mjs <media> --out assets/audio/roomtone.wav [--length 60] [--window 1.5] [--search-start 0] [--search-end <초>]");
    process.exit(o.help ? 0 : 2);
  }
  const frames = frameEnergies(o.media);
  const best = quietestWindow(frames, o.window, o.searchStart, o.searchEnd);
  if (!best) {
    console.error("룸톤으로 쓸 구간을 찾지 못했습니다(녹음이 너무 짧거나 완전한 무음뿐입니다). 녹화 전후 2~3초 정적을 따로 녹음해 두면 좋습니다.");
    process.exit(1);
  }
  mkdirSync(dirname(o.out) || ".", { recursive: true });
  const ss = best.start.toFixed(3);
  const fc =
    `[0:a]atrim=start=${ss}:duration=${o.window},asetpts=N/SR/TB,asplit[f][b];` +
    `[b]areverse[r];[f][r]concat=n=2:v=0:a=1,aloop=loop=-1:size=2147483647,atrim=duration=${o.length}[out]`;
  const r = spawnSync("ffmpeg", ["-v", "error", "-y", "-i", o.media, "-filter_complex", fc, "-map", "[out]", "-ar", "48000", "-ac", "1", o.out], {
    encoding: "utf8",
  });
  if (r.status !== 0) { console.error(r.stderr.slice(-800)); process.exit(1); }
  console.error(
    `룸톤: ${best.start.toFixed(2)}~${(best.start + o.window).toFixed(2)}초 구간 (평균 ${db(best.mean).toFixed(1)} dBFS, 최대 ${db(best.peak).toFixed(1)} dBFS)` +
      ` → ${o.out} (${o.length}초)`,
  );
  if (db(best.peak) > -30) console.error("주의: 가장 조용한 구간도 -30 dBFS보다 큽니다. 말소리가 섞였을 수 있으니 들어 보세요. 쉼이 짧은 녹음이면 --window를 쉼보다 짧게(예: 0.5) 주고, 정적 구간을 알면 --search-start/--search-end로 범위를 좁히세요.");
}

// 경로에 공백·한글이 있거나 심볼릭 링크로 실행해도 맞도록 실제 경로의 URL로 비교한다.
if (process.argv[1] && import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href) main();
