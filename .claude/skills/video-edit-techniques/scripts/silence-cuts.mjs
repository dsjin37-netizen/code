#!/usr/bin/env node
/**
 * 녹화 영상·음성에서 쉼(무음)을 찾아 "남길 구간" 컷 리스트(JSON)를 만든다.
 * 기법 10(쉼 덜기)·12(말끝에서 자르기)·36(마지막 1초 덜기)의 1차 작업.
 *
 *   node silence-cuts.mjs <media> [--out cutlist.json] [--src assets/lecture.mp4]
 *        [--noise -35] [--min-silence 0.35] [--pad-in 0.08] [--pad-out 0.15]
 *        [--min-gap 0.12] [--tail 0.4] [--fps 30]
 *
 *   --noise        이 값(dBFS)보다 작은 소리를 무음으로 본다. 잡음이 큰 녹음은 -30, 조용한 녹음은 -40.
 *   --min-silence  이보다 짧은 쉼은 말의 호흡으로 보고 남긴다(초).
 *   --pad-in       말 시작 앞에 남길 여유(초). 첫 자음이 잘리지 않게 한다.
 *   --pad-out      말끝 뒤에 남길 여유(초). 끝음이 사라질 시간을 준다(기법 12).
 *   --min-gap      여유를 붙인 뒤 남는 틈이 이보다 짧으면 두 구간을 합친다(초).
 *   --tail         마지막 말끝 뒤에 남길 시간(초). 기법 36: 0.3~0.7초면 충분하다.
 *   --src          컷 리스트에 기록할 경로. HyperFrames 프로젝트 기준 경로(assets/...)를 적는다.
 *
 * 결과는 cutlist-to-scene.mjs의 입력이 된다. 사람이 직접 고쳐도 된다(segments의 in/out만 바꾸면 된다).
 * ffmpeg·ffprobe가 PATH에 있어야 한다. 네트워크를 쓰지 않는다.
 */

import { spawnSync } from "node:child_process";
import { writeFileSync, realpathSync } from "node:fs";
import { pathToFileURL } from "node:url";

function parseArgs(argv) {
  const opts = {
    noise: -35,
    minSilence: 0.35,
    padIn: 0.08,
    padOut: 0.15,
    minGap: 0.12,
    tail: 0.4,
    fps: 30,
    out: null,
    src: null,
  };
  const keys = {
    "--noise": "noise",
    "--min-silence": "minSilence",
    "--pad-in": "padIn",
    "--pad-out": "padOut",
    "--min-gap": "minGap",
    "--tail": "tail",
    "--fps": "fps",
    "--out": "out",
    "--src": "src",
  };
  const rest = [];
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "-h" || a === "--help") {
      opts.help = true;
      continue;
    }
    const [flag, inline] = a.includes("=") ? a.split(/=(.*)/s, 2) : [a, undefined];
    if (keys[flag]) {
      const v = inline !== undefined ? inline : argv[++i];
      if (v === undefined) throw new Error(`${flag} 뒤에 값이 필요합니다.`);
      const k = keys[flag];
      opts[k] = k === "out" || k === "src" ? v : Number(v);
      if (k !== "out" && k !== "src" && !Number.isFinite(opts[k])) throw new Error(`${flag} 값이 숫자가 아닙니다: ${v}`);
      continue;
    }
    rest.push(a);
  }
  opts.media = rest[0];
  return opts;
}

function run(cmd, args) {
  const r = spawnSync(cmd, args, { encoding: "utf8", maxBuffer: 64 * 1024 * 1024 });
  if (r.error) throw new Error(`${cmd} 실행 실패: ${r.error.message}`);
  return r;
}

export function probeDuration(media) {
  const r = run("ffprobe", ["-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", media]);
  const d = Number(String(r.stdout).trim());
  if (!Number.isFinite(d) || d <= 0) throw new Error(`길이를 읽지 못했습니다: ${media}\n${r.stderr}`);
  return d;
}

export function detectSilences(media, noise, minSilence) {
  const r = run("ffmpeg", [
    "-hide_banner",
    "-nostats",
    "-i",
    media,
    "-map",
    "0:a:0",
    "-af",
    `silencedetect=noise=${noise}dB:d=${minSilence}`,
    "-f",
    "null",
    "-",
  ]);
  if (r.status !== 0) throw new Error(`ffmpeg silencedetect 실패 (오디오 트랙이 있는지 확인):\n${r.stderr.slice(-800)}`);
  const silences = [];
  let start = null;
  for (const line of r.stderr.split("\n")) {
    const s = line.match(/silence_start:\s*(-?[\d.]+)/);
    if (s) start = Math.max(0, Number(s[1]));
    const e = line.match(/silence_end:\s*([\d.]+)/);
    if (e && start !== null) {
      silences.push({ start, end: Number(e[1]) });
      start = null;
    }
  }
  // 파일 끝까지 무음이면 silence_end가 찍히지 않는다.
  if (start !== null) silences.push({ start, end: Infinity });
  return silences;
}

const snap = (t, fps) => Math.round(t * fps) / fps;
const r3 = (t) => Math.round(t * 1000) / 1000;

export function buildSegments(duration, silences, o) {
  // 말소리 구간 = 전체 - 무음
  const speech = [];
  let cursor = 0;
  for (const s of silences) {
    if (s.start > cursor) speech.push({ in: cursor, out: Math.min(s.start, duration) });
    cursor = Math.min(s.end, duration);
  }
  if (cursor < duration) speech.push({ in: cursor, out: duration });

  // 앞뒤 여유를 붙이고, 틈이 너무 짧으면 합친다.
  const padded = speech
    .filter((s) => s.out - s.in > 0.05)
    .map((s) => ({ in: Math.max(0, s.in - o.padIn), out: Math.min(duration, s.out + o.padOut) }));
  const merged = [];
  for (const s of padded) {
    const last = merged[merged.length - 1];
    if (last && s.in - last.out < o.minGap) last.out = Math.max(last.out, s.out);
    else merged.push({ ...s });
  }
  if (merged.length) {
    const last = merged[merged.length - 1];
    // 기법 36: 마지막 말끝 뒤 여운은 tail만 남긴다(pad-out 대신 tail 적용).
    last.out = Math.min(duration, last.out - o.padOut + o.tail);
  }
  return merged.map((s, i) => {
    const a = snap(s.in, o.fps);
    const b = snap(s.out, o.fps);
    return { id: `s${String(i + 1).padStart(2, "0")}`, in: r3(a), out: r3(b) };
  }).filter((s) => s.out - s.in >= 1 / o.fps);
}

function main() {
  let o;
  try {
    o = parseArgs(process.argv.slice(2));
  } catch (e) {
    console.error(e.message);
    process.exit(2);
  }
  if (o.help || !o.media) {
    console.error("사용법: node silence-cuts.mjs <media> [--out cutlist.json] [--src assets/x.mp4] [--noise -35] [--min-silence 0.35] [--pad-in 0.08] [--pad-out 0.15] [--min-gap 0.12] [--tail 0.4] [--fps 30]");
    process.exit(o.help ? 0 : 2);
  }
  const duration = probeDuration(o.media);
  const silences = detectSilences(o.media, o.noise, o.minSilence);
  const segments = buildSegments(duration, silences, o);
  const kept = segments.reduce((n, s) => n + (s.out - s.in), 0);
  const result = {
    version: 1,
    source: o.src || o.media,
    fps: o.fps,
    duration: r3(duration),
    params: {
      noise_db: o.noise,
      min_silence_s: o.minSilence,
      pad_in_s: o.padIn,
      pad_out_s: o.padOut,
      min_gap_s: o.minGap,
      tail_s: o.tail,
    },
    kept_s: r3(kept),
    removed_s: r3(duration - kept),
    segments,
  };
  const json = JSON.stringify(result, null, 2) + "\n";
  if (o.out) writeFileSync(o.out, json);
  else process.stdout.write(json);
  console.error(
    `구간 ${segments.length}개, ${r3(duration)}초 → ${r3(kept)}초 (${r3(duration - kept)}초 제거, 무음 ${silences.length}곳 감지)` +
      (o.out ? ` → ${o.out}` : ""),
  );
  if (!segments.length) console.error("말소리를 찾지 못했습니다. --noise 값을 낮춰(예: -45) 다시 시도하세요.");
}

// 경로에 공백·한글이 있거나 심볼릭 링크로 실행해도 맞도록 실제 경로의 URL로 비교한다.
if (process.argv[1] && import.meta.url === pathToFileURL(realpathSync(process.argv[1])).href) main();
