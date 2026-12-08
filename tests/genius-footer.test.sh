#!/usr/bin/env bash
# The Herdr mod herdr/genius-footer: the 🔊/🔇 voice switch and the 🧑/👤 avatar button next to it, under node against
# stub modules (gpui-kit, gpui-base, herdr). No Herdr, no voice, no avatar window: exec is a recorder, so nothing of
# the owner's (state/, voice, ~/.config/herdr-app) is touched.
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

fail() { printf 'not ok - %s\n' "$1" >&2; exit 1; }
pass() { printf 'ok - %s\n' "$1"; }

command -v node >/dev/null 2>&1 || { pass "footer (skipped: no node)"; exit 0; }

mods="$TMP/node_modules"
mkdir -p "$mods/gpui-kit" "$mods/gpui-base" "$mods/herdr" "$TMP/mod"
cp "$ROOT/herdr/genius-footer/main.js" "$TMP/mod/"
kit="${HERDR_APP_HOME:-$HOME/.config/herdr-app}/gpui-kit.d.ts" known="$TMP/methods.json"
if [ -f "$kit" ]; then
  /usr/bin/python3 -I -c 'import json,re,sys; print(json.dumps(sorted(set(re.findall(r"^\s+(\w+)<Self extends Element>", open(sys.argv[1]).read(), re.M)))))' "$kit" >"$known"
else
  echo '[]' >"$known"
fi
echo '{"name": "gpui-kit", "type": "module", "main": "index.js"}' >"$mods/gpui-kit/package.json"
cat >"$mods/gpui-kit/index.js" <<JS
import { readFileSync } from "node:fs";
const known = new Set(JSON.parse(readFileSync("$known", "utf8")));
const used = new Set();
// div() and its builders: every call is recorded; id/tooltip/on_click are kept, child/children keep the tree.
export function div() {
  const node = { kids: [] };
  const self = new Proxy(node, { get(t, k) {
    if (["kids", "_id", "_tip", "_click", "_color", "_opacity"].includes(k)) return t[k];
    if (k === "then") return undefined;
    return (...a) => {
      used.add(String(k));
      if (k === "child") t.kids.push(a[0]);
      if (k === "children") t.kids.push(...a[0]);
      if (k === "when" && a[0]) a[1](self);
      if (k === "id") t._id = a[0];
      if (k === "tooltip") t._tip = a[0];
      if (k === "on_click") t._click = a[0];
      if (k === "text_color") t._color = a[0];
      if (k === "opacity") t._opacity = a[0];
      return self;
    };
  } });
  return self;
}
export const svg = () => div();
export class View {}
export const unknown = () => [...used].filter((m) => known.size && !known.has(m) && !["child", "children", "when"].includes(m));
JS
echo '{"name": "gpui-base", "type": "module", "main": "index.js"}' >"$mods/gpui-base/package.json"
echo 'import { div } from "gpui-kit"; export const v_flex = div; export const h_flex = div;' >"$mods/gpui-base/index.js"
echo '{"name": "herdr", "type": "module", "main": "index.js"}' >"$mods/herdr/package.json"
cat >"$mods/herdr/index.js" <<'JS'
// exec records every call and answers through state.answer; watchFolder hands out the batches the test queues.
export const state = { calls: [], answer: () => ({ code: 0, stdout: "", stderr: "" }), files: {}, watches: [], checking: false };
export const exec = async (cmd, args = [], opts = {}) => { state.calls.push([cmd, ...args].join(" ")); return state.answer(cmd, args, opts); };
export const readTextFile = async (path) => state.files[path] ?? null;
export const watchFolder = (dir) => new Promise((resolve) => state.watches.push({ dir, resolve }));
export const appHome = () => "/app"; export const run = () => null; export const checking = () => state.checking;
export const theme = () => new Proxy({}, { get: (_t, k) => `#${String(k)}` });
export const spaces = () => [{ id: "s1", active: true }]; export const agents = () => []; export const panes = () => [];
export const window = () => ({ platform: "linux" }); export const keys = () => [];
export const shared = (k) => state.shared?.[k]; export const setShared = (k, v) => { state.shared = { ...(state.shared ?? {}), [k]: v }; };
JS
cat >"$TMP/mod/run.mjs" <<'JS'
import assert from "node:assert/strict";
import Footer from "./main.js";
import { state } from "herdr";
import { unknown } from "gpui-kit";

const R = "/g";
const tick = () => new Promise((r) => setTimeout(r, 0));
// A cx whose spawned tasks the test can wait for.
function mkcx() {
  const tasks = [];
  const cx = { notified: 0, notify() { cx.notified++; }, spawn(fn) { const p = Promise.resolve().then(() => fn(cx)); tasks.push(p); return p; },
    timer: { every() {} }, stop_propagation() {} };
  cx.settle = async () => { for (let n = 0; n < 40; n++) await tick(); };   // every stub answers at once; the watch loop never ends
  return cx;
}
// The world the stub exec answers from: the voice switch, the avatar window, a build that may fail.
function world({ voice, avatar, fail = "" }) {
  const w = { voice, avatar };
  state.calls = [];
  state.answer = (cmd, args) => {
    if (cmd === `${R}/voice/bin/speak`) { w.voice = args[0] === "on"; return { code: 0, stdout: "", stderr: "" }; }
    if (cmd === "sh") return { code: 0, stdout: "tts-server: loaded\n", stderr: "" };
    if (cmd === `${R}/avatar/run`) {
      if (args[0] === "status") return { code: 0, stdout: w.avatar ? "on\n" : "off\n", stderr: "" };
      if (args[0] === "start" && fail) return { code: 1, stdout: "", stderr: `build...\n${fail}\n` };
      if (args[0] === "start") w.avatar = true;
      if (args[0] === "stop") w.avatar = false;
      return { code: 0, stdout: "", stderr: "" };
    }
    return { code: 0, stdout: "", stderr: "" };
  };
  return w;
}
function footer(w, uk = true) {
  const f = new Footer();
  f.root = R; f.genius = { uk, voice: w.voice }; f.avatar = w.avatar;
  f.readGenius = () => { f.genius = { ...f.genius, voice: w.voice }; };   // genius.config.json, read every 5 s
  return f;
}
const find = (n, id) => { if (!n || typeof n !== "object") return null; if (n._id === id) return n; for (const k of n.kids ?? []) { const h = find(k, id); if (h) return h; } return null; };
const flat = (n, out = []) => { if (n && typeof n === "object") { for (const k of n.kids ?? []) flat(k, out); } else if (n != null) out.push(String(n)); return out; };
const button = (f, id) => find(f.render(mkcx()), id);
const label = (f, id) => flat(button(f, id)).join("");
const speaks = () => state.calls.filter((c) => c.startsWith(`${R}/voice/bin/speak`)).map((c) => c.split(" ").slice(1).join(" "));
const avatarCalls = () => state.calls.filter((c) => c.startsWith(`${R}/avatar/run`) && !c.endsWith(" status")).map((c) => c.split(" ").pop());

// the button sits right after 🔊/🔇 and shows the mode
{
  const w = world({ voice: true, avatar: false });
  const f = footer(w);
  const text = flat(f.render(mkcx())).join("|");
  assert.ok(/🔊\|👤/.test(text), `👤 is not right after 🔊: ${text}`);
  assert.equal(label(f, "avatar"), "👤"); assert.equal(button(f, "avatar")._color, "#dim"); assert.ok(button(f, "avatar")._opacity < 1);
  assert.equal(button(f, "avatar")._tip, "Аватар: увімкнути (окреме вікно, з голосом)");
  f.avatar = true;
  assert.equal(label(f, "avatar"), "🧑"); assert.equal(button(f, "avatar")._color, "#foreground"); assert.equal(button(f, "avatar")._opacity, 1);
  assert.equal(button(f, "avatar")._tip, "Аватар: вимкнути (голос лишається)");
  f.avatar = false; f.genius.voice = false;
  assert.equal(button(f, "avatar")._tip, "Аватар: увімкнути (увімкне й голос)");
  f.genius.voice = null;
  assert.equal(button(f, "avatar"), null, "the avatar button shows without a voice setting");
  assert.equal(button(f, "voice"), null);
  console.log("ok - 👤/🧑 stands right after 🔊/🔇: 👤 dimmed while closed, 🧑 bright while open, «Аватар: увімкнути / вимкнути», hidden with no voice setting");
}

// 👤 with the voice off: the voice comes on AND the window opens; ⏳ on both while they start
{
  const w = world({ voice: false, avatar: false });
  const f = footer(w);
  const cx = mkcx();
  button(f, "avatar")._click(null, cx);
  assert.equal(label(f, "avatar"), "⏳"); assert.equal(label(f, "voice"), "⏳");
  button(f, "avatar")._click(null, cx); button(f, "voice")._click(null, cx);
  await cx.settle();
  assert.deepEqual(speaks(), ["on"], `speak: ${speaks()}`);
  assert.deepEqual(avatarCalls(), ["start"], `avatar: ${avatarCalls()}`);
  assert.equal(f.avatar, true); assert.equal(f.genius.voice, true);
  assert.equal(label(f, "avatar"), "🧑"); assert.equal(label(f, "voice"), "🔊");
  console.log("ok - 👤 with the voice off turns the voice on and opens the window, once, ⏳ until both are up");
}

// 👤/🧑 with the voice on: only the window opens or closes; the voice stays
{
  const w = world({ voice: true, avatar: true });
  const f = footer(w);
  const cx = mkcx();
  button(f, "avatar")._click(null, cx); await cx.settle();
  assert.deepEqual(speaks(), []); assert.deepEqual(avatarCalls(), ["stop"]);
  assert.equal(f.avatar, false); assert.equal(w.voice, true);
  button(f, "avatar")._click(null, cx); await cx.settle();
  assert.deepEqual(speaks(), []); assert.deepEqual(avatarCalls(), ["stop", "start"]);
  assert.equal(f.avatar, true);
  console.log("ok - 👤/🧑 with the voice on opens and closes only the window");
}

// 🔇 closes the avatar too; 🔊 turns only the voice on
{
  const w = world({ voice: true, avatar: true });
  const f = footer(w);
  const cx = mkcx();
  button(f, "voice")._click(null, cx); await cx.settle();
  assert.deepEqual(speaks(), ["off"]); assert.deepEqual(avatarCalls(), ["stop"]);
  assert.equal(w.avatar, false); assert.equal(f.avatar, false); assert.equal(label(f, "voice"), "🔇");
  button(f, "voice")._click(null, cx); await cx.settle();
  assert.deepEqual(speaks(), ["off", "on"]); assert.deepEqual(avatarCalls(), ["stop"], "🔊 opened the avatar");
  assert.equal(f.avatar, false);
  console.log("ok - turning the voice off closes the avatar; turning it on leaves the avatar closed");
}

// a window that does not open: 👤⚠️ with the reason, and the next good start clears it
{
  const w = world({ voice: true, avatar: false, fail: "avatar/run: no model at /m.glb" });
  const f = footer(w);
  const cx = mkcx();
  button(f, "avatar")._click(null, cx); await cx.settle();
  assert.equal(label(f, "avatar"), "👤⚠️");
  assert.match(button(f, "avatar")._tip, /Аватар не відкрився: avatar\/run: no model at \/m\.glb/);
  const ok = world({ voice: true, avatar: false });
  f.readGenius = () => { f.genius = { ...f.genius, voice: ok.voice }; };
  button(f, "avatar")._click(null, cx); await cx.settle();
  assert.equal(label(f, "avatar"), "🧑"); assert.equal(f.avatar, true);
  const en = footer(world({ voice: true, avatar: false }), false);
  assert.match(button(en, "avatar")._tip, /^Avatar: turn on/);
  console.log("ok - a failed start shows 👤⚠️ with its reason; English tooltips with an English config");
}

// the state comes from avatar/run status, read at start and when state/avatar-window.pid changes, not on a timer
{
  const w = world({ voice: true, avatar: false });
  state.files["/app/mods/genius-footer/root.json"] = JSON.stringify({ root: R });
  state.files[`${R}/genius.config.json`] = JSON.stringify({ voice: { enabled: true } });
  state.watches = [];
  const f = new Footer();
  const cx = mkcx();
  f.init({}, cx);
  await cx.settle();
  const statuses = () => state.calls.filter((c) => c === `${R}/avatar/run status`).length;
  assert.equal(statuses(), 1); assert.equal(f.avatar, false);
  assert.equal(state.watches.length, 1); assert.equal(state.watches[0].dir, `${R}/state`);
  w.avatar = true;
  state.watches.shift().resolve([`${R}/state/voice.log`]); await cx.settle();
  assert.equal(statuses(), 1, "another file of state/ made it read the avatar");
  state.watches.shift().resolve([`${R}/state/avatar-window.pid`]); await cx.settle();
  assert.equal(statuses(), 2); assert.equal(f.avatar, true);
  assert.equal(state.watches.length, 1, "the watch is not renewed");
  // herdr-app check: no avatar/run at all
  state.calls = []; state.watches = []; state.checking = true;
  const c = new Footer(); const ccx = mkcx(); c.init({}, ccx); await ccx.settle();
  assert.equal(state.calls.filter((x) => x.includes("avatar/run")).length, 0); assert.equal(state.watches.length, 0);
  state.checking = false;
  console.log("ok - the avatar's state is read at start and when its pid file changes, by watching state/, never under herdr-app check");
}

{
  const f = new Footer(); f.genius = { uk: true };
  assert.ok(!button(f, "waits"), "🙋 shows before the panel has read anything");
  state.shared = { "genius.panel": { panel: { waiting: [{ id: "a" }, { id: "b", red: true }, { id: "c", muted: true }] } } };
  assert.equal(label(f, "waits"), "🙋 2");
  button(f, "waits")._click();
  assert.equal(state.shared["genius.waits.open"], true);
  state.shared = {};
  console.log("ok - 🙋 N counts what waits (not the muted rows), and a click shows the list in the panel");
}

assert.deepEqual(unknown(), [], `not in gpui-kit: ${unknown()}`);
console.log("node ok");
JS
echo '{"type": "module"}' >"$TMP/mod/package.json"
ln -s "$mods" "$TMP/mod/node_modules"
node "$TMP/mod/run.mjs" >"$TMP/node.out" 2>&1 || fail "node: $(cat "$TMP/node.out")"
grep '^ok - ' "$TMP/node.out"
pass "footer: the voice and the avatar buttons, under node with real gpui-kit methods"
