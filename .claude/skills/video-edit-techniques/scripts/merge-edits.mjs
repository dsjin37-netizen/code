#!/usr/bin/env node
/**
 * silence-cuts.mjs가 만든 자동 컷 리스트에 사람이 정한 편집(edits.json)을 합친다.
 * 컷 리스트를 다시 만들어도 사람의 편집은 edits.json에 남는다.
 *
 *   node merge-edits.mjs cutlist.json edits.json      (cutlist.json을 고쳐 쓴다)
 *
 * edits.json
 *   { "overlays": [ { "src": "...", "seam": "s05", "dur": 2.0, "in": 1.0 } ],   // 01·04·05 덮기, 그대로 넣는다
 *     "segments": { "s10": { "scale": 1 }, "s03": { "split": -0.2 }, "s07": { "mute": true } },
 *     "drop": ["s04"] }                                                             // 군말·실수 구간 빼기
 */
import { readFileSync, writeFileSync } from "node:fs";

const fail = (msg) => {
  console.error(msg);
  process.exit(1);
};

const [cutPath, editsPath] = process.argv.slice(2);
if (!cutPath || !editsPath) {
  console.error("사용법: node merge-edits.mjs cutlist.json edits.json");
  process.exit(2);
}
const cut = JSON.parse(readFileSync(cutPath, "utf8"));
const edits = JSON.parse(readFileSync(editsPath, "utf8"));
if (edits.overlays) cut.overlays = edits.overlays;
for (const [id, patch] of Object.entries(edits.segments || {})) {
  const seg = cut.segments.find((s) => s.id === id);
  if (!seg) fail(`edits.json의 구간 ${id}가 컷 리스트에 없습니다.`);
  Object.assign(seg, patch);
}
for (const id of edits.drop || []) {
  const i = cut.segments.findIndex((s) => s.id === id);
  if (i < 0) fail(`edits.json의 drop 구간 ${id}가 컷 리스트에 없습니다.`);
  cut.segments.splice(i, 1);
}
writeFileSync(cutPath, JSON.stringify(cut, null, 2) + "\n");
