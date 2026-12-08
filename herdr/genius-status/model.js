// model.js — the panel's pure logic: what each section shows, from `bin/genius panel --json` (bin/lib/panel.py).
// No Herdr imports here, so tests/genius-panel.test.sh runs it under plain node.

export const WORDS = {
  uk: {
    focus: "Фокус", waiting: "Чекає на тебе", tickets: "Тікети сесії", done: "Done today", feed: "Стрічка дня", no_feed: "сьогодні ще тихо", team: "Команда", team_free: "вільна", team_asks: "питає тебе", agent_state: { blocked: "питає", working: "працює", done: "закінчив", idle: "вільний" },
    requests: "Requests", no_focus: "фокус не задано — скажи координатору", hands_off: "не чіпаємо",
    nothing_waits: "нічого не чекає ✅", idle: "без діла", no_tickets: "у сесії ще немає тікетів",
    hidden: "сховано", no_done: "—", hours: "затрекано", no_hours: "worklog ще не підключено",
    no_requests: "запитів немає", agent_asks: "чекає відповіді координатора", agent_done: "закінчив",
    loading: "оновлюю…", noroot: "не знайдено genius-ai-pro: bin/genius panel install", min: "хв", h: "год", d: "д",
    merge: "мерж", open: "відкрити", stale_focus: "фокус старий",
    yesterday: "вчорашній", new_day: "Новий день — рамка не задана", frame: "рамка", outside: "поза рамкою",
    out_of_focus: "поза фокусом", later: "відкладено",
    tree: "Хто працює", tree_state: { working: "працює", stuck: "застряг", paused: "пауза", done: "здав", idle: "без діла" },
    no_workers: "воркерів немає",
    heavy: "Черга heavy", queue_free: "черга вільна", heavy_off: "heavy недоступний", waits: "чекає",
    slots_free: (x, y) => `вільних слотів ${x} з ${y}`, stop_ml: "0 слотів: генерація / донавчання",
    stop_quiet: "0 слотів: тихе вікно", until: "до",
  },
  en: {
    focus: "Focus", waiting: "Waits for you", tickets: "Session tickets", done: "Done today", feed: "Today's feed", no_feed: "quiet so far", team: "Team", team_free: "free", team_asks: "ask you", agent_state: { blocked: "asks", working: "working", done: "done", idle: "idle" },
    requests: "Requests", no_focus: "no focus set — tell the coordinator", hands_off: "hands off",
    nothing_waits: "nothing waits ✅", idle: "idle", no_tickets: "no tickets in this session yet",
    hidden: "hidden", no_done: "—", hours: "tracked", no_hours: "worklog not connected yet",
    no_requests: "no requests", agent_asks: "waits for the coordinator", agent_done: "finished",
    loading: "updating…", noroot: "genius-ai-pro not found: bin/genius panel install", min: "min", h: "h", d: "d",
    merge: "merge", open: "open", stale_focus: "old focus",
    yesterday: "yesterday's", new_day: "New day — no frame set", frame: "frame", outside: "outside the frame",
    out_of_focus: "out of focus", later: "deferred",
    tree: "Who works", tree_state: { working: "works", stuck: "stuck", paused: "paused", done: "handed in", idle: "idle" },
    no_workers: "no workers",
    heavy: "Heavy queue", queue_free: "queue free", heavy_off: "heavy unavailable", waits: "waits",
    slots_free: (x, y) => `free slots ${x} of ${y}`, stop_ml: "0 slots: model generation / training",
    stop_quiet: "0 slots: quiet window", until: "until",
  },
};

export const words = (lang) => WORDS[lang] ?? WORDS.uk;

// "3 д" / "5 год" / "12 хв" since an ISO time; "" when unknown.
export function age(iso, w, now = Date.now()) {
  const t = Date.parse(iso ?? "");
  if (!Number.isFinite(t)) return "";
  const m = Math.max(0, Math.floor((now - t) / 60000));
  if (m < 60) return `${m} ${w.min}`;
  if (m < 48 * 60) return `${Math.floor(m / 60)} ${w.h}`;
  return `${Math.floor(m / 1440)} ${w.d}`;
}

// 🎯 the open priorities (done ones struck through by the view), and the «не чіпаємо» lines. `yesterday`: the items were
// set for an earlier day and the new day has not replaced them (the view dims them). `frame`: the day's projects.
export function focusRows(p, w) {
  const f = p?.focus ?? {};
  const items = (f.items ?? []).map((i, n) => ({ n: n + 1, text: i.text, done: Boolean(i.done) }));
  const frame = f.frame?.projects?.length ? `🧭 ${w.frame}: ${f.frame.projects.join(" · ")}${f.frame.note ? ` (${f.frame.note})` : ""}` : "";
  return { items, hands_off: f.hands_off ?? [], empty: !items.length && !(f.hands_off ?? []).length && !frame,
    stale: f.age_days != null && f.age_days >= 3 ? `${w.stale_focus}: ${f.age_days} ${w.d}` : "",
    yesterday: f.stale ? w.yesterday : "", frame, new_day: f.today ? `${w.new_day} · ${f.today}` : "" };
}

// Rows of other projects than the day's frame come last, dimmed, behind one separator: `muted` is set by panel.py.
// Nothing is dropped. The first muted row carries `outside_first` = how many rows are outside (the view draws the line).
export function framed(rows) {
  const inside = rows.filter((r) => !r.muted);
  const outside = rows.filter((r) => r.muted).map((r, i) => (i === 0 ? { ...r, outside_first: rows.length - inside.length } : r));
  return [...inside, ...outside];
}

// A long hold reason as one short line; the whole text stays in the tooltip.
export const clip = (s, n) => { const x = String(s ?? "").replace(/\s+/g, " ").trim(); return x.length > n ? `${x.slice(0, n - 1)}…` : x; };

// 🙋 what needs the owner, oldest first (panel.py sorts; the order is kept): each row with a link.
// With the day's frame the rows of other projects are folded into one line (`waitingSummary`); `expanded` opens them,
// dimmed, after the rows of the frame. A red row is never muted (panel.py), so it stays among the first, marked 🔴.
export function waitingRows(p, w, now = Date.now(), expanded = false) {
  const rows = (p?.waiting ?? []).map((x) => ({
    muted: Boolean(x.muted), red: Boolean(x.red), id: x.id, mark: x.red ? "🔴" : x.kind === "merge" ? "🔀" : "🙋", tag: x.tag || "", text: x.text,
    question: x.kind === "merge" ? w.merge : clip(x.question, 140), full: x.question || "", age: age(x.since, w, now), url: x.url || null,
  }));
  return [...rows.filter((r) => !r.muted), ...(expanded ? rows.filter((r) => r.muted) : [])];
}

// The two lines under the list: «out of focus · N» (the folded rows) and the grey «deferred · N» (put aside to a date).
export function waitingSummary(p, w) {
  const rows = p?.waiting ?? [];
  const outside = rows.filter((x) => x.muted).length;
  const later = p?.later?.count ?? 0;
  return { inside: rows.length - outside, outside, later,
    outside_label: outside ? `${w.out_of_focus} · ${outside}` : "", later_label: later ? `${w.later} · ${later}` : "",
    later_tip: (p?.later?.items ?? []).map((x) => `${x.tag ? `${x.tag} ` : ""}${x.text} · ${w.until} ${x.until || "?"}`).join("\n") };
}

// 🎫 tickets, PRs and issues of the coordinator's live session, the last named first (panel.py orders them).
export function ticketRows(p) {
  const mark = { jira: "🎫", pr: "🔀", issue: "🐞" };
  return (p?.tickets ?? []).filter((x) => x?.url).map((x) => ({ key: x.key, url: x.url, title: x.title || "", mark: mark[x.kind] ?? "🔗" }));
}

// ✅ the day's work, newest first, and the ⏱ line.
export function doneRows(p, w) {
  const d = p?.done ?? {};
  const h = p?.hours ?? {};
  const tracked = typeof h.tracked === "number" ? `${Math.round(h.tracked * 10) / 10}` : "—";
  return { items: d.items ?? [], count: d.count ?? (d.items ?? []).length,
    hours: `⏱ ${w.hours} ${tracked} / ${h.target ?? 8}h`, hours_tip: h.tracked == null ? (h.note || w.no_hours) : (h.source || "") };
}

// Requests: agents that wait for an answer or finished, from Herdr's live list. They are questions of workers to the
// coordinator: the owner sees them folded, at the bottom.
export function requestRows(agentsList) {
  const rank = { blocked: 0, done: 1 };
  return (agentsList ?? []).filter((a) => a.status === "blocked" || a.status === "done")
    .sort((a, b) => rank[a.status] - rank[b.status] || (b.seq ?? 0) - (a.seq ?? 0))
    .map((a) => ({ agent: a, tag: a.where ?? "" }));
}

// New items in «Чекає на тебе» since the last read: one toast each.
export function newWaits(before, after) {
  const seen = new Set((before?.waiting ?? []).map((x) => x.id));
  return before ? (after?.waiting ?? []).filter((x) => !seen.has(x.id)) : [];
}

// 🏋 the heavy queue: who holds a slot (who, minutes, a short command, pg marked), who waits (who, minutes), and one
// line why it stands when there is a reason: no slot because of model work or the quiet window, else the free slots
// of the pools someone waits in. `count` is the number of waiters. `off` is the one grey line of a source that did not
// answer; `free` the one grey line of an empty queue.
export function heavyRows(p, w, now = Date.now()) {
  const q = p?.heavy ?? {};
  if (!q.ok) return { off: w.heavy_off, why: q.why ?? "", holders: [], waiting: [], reason: "", free: "", count: 0 };
  const holders = (q.holders ?? []).map((h, n) => ({ key: `${h.who}-${n}`, who: h.who, cmd: h.cmd || "", pg: h.pool === "pg", age: age(h.since, w, now) }));
  const waiting = (q.waiting ?? []).map((x, n) => ({ key: `${x.who}-${n}`, who: x.who, pg: x.pool === "pg", priority: Boolean(x.priority), age: age(x.since, w, now) }));
  let reason = "";
  if (q.stop?.kind === "ml") reason = `${w.stop_ml}${q.stop.what ? ` · ${clip(q.stop.what, 40)}` : ""}${q.stop.gb != null ? ` (${q.stop.gb} GB)` : ""}`;
  else if (q.stop?.kind === "quiet") reason = `${w.stop_quiet} «${q.stop.what}»${q.stop.until ? ` ${w.until} ${q.stop.until}` : ""}`;
  else if (waiting.length) {
    const parts = [];
    if (waiting.some((x) => !x.pg)) parts.push(w.slots_free(q.free ?? 0, q.slots ?? 0));
    if (waiting.some((x) => x.pg)) parts.push(`pg ${w.slots_free(q.pg_free ?? 0, q.pg_slots ?? 0)}`);
    reason = parts.join(" · ");
  }
  return { off: "", why: "", holders, waiting, reason, free: holders.length || waiting.length || reason ? "" : w.queue_free, count: waiting.length };
}

// 🌳 the coordinator, the workers it started (with their model), and each worker's own sub-agents.
// `subs`: Herdr terminals with a parent ({address, parent, name, status}); they hang under their worker's terminal.
// A declared wait of a worker: «waits for CI · 12m». `wait` is {what, minutes} from panel.py, or null.
export function waitLabel(wait) {
  if (!wait?.what) return "";
  const m = wait.minutes;
  const age = typeof m !== "number" ? "" : m < 60 ? ` · ${m}m` : ` · ${Math.floor(m / 60)}h${m % 60 ? `${m % 60}m` : ""}`;
  return `${wait.what}${age}`;
}

export function treeRows(p, w, subs = []) {
  const tr = p?.tree ?? { name: "", children: [] };
  const color = { working: "working", stuck: "blocked", paused: "dim", done: "done", idle: "dim" };
  const kids = framed((tr.children ?? []).map((k) => ({
    muted: Boolean(k.muted), id: k.id, short: String(k.id ?? "").replace(/^genius-/, ""), harness: k.harness || "", terminal: k.terminal || "", target: k.target,
    model: [k.harness, k.model].filter(Boolean).join(" ") + (k.effort ? ` · ${k.effort}` : ""),
    state: w.tree_state?.[k.state] ?? k.state, wait: waitLabel(k.wait), color: color[k.state] ?? "dim",
    subs: subs.filter((s) => s.parent && s.parent === k.terminal).map((s) => ({ address: s.address, name: s.name || s.address, status: s.status || "" })),
  })));
  return { name: tr.name || "", kids };
}

// The avatar is its own native window (avatar/GeniusAvatar, avatar/run; the 🧑/👤 of the footer). While it is open a new
// wait is said aloud: in Ukrainian whatever the panel's language, through voice/bin/speak, which stays silent when the
// sound is off. Only the rows inside the day's frame count, as the shelf's counter does; tag emoji are not read.

// `avatar/run status` → "on" | "off"; a failed call counts as off.
export function avatarState(r) {
  return r?.code === 0 && String(r.stdout ?? "").trim() === "on" ? "on" : "off";
}

// The day's feed (panel.feed, newest first): local time, a mark by kind, the text; `you` (it needed the owner)
// stays marked until it is clicked (`seen`: the keys clicked today) or the owner writes to the coordinator after it
// (`x.seen`, panel.feed from state/owner-seen.json).
export function feedRows(p, seen = {}) {
  const marks = { you: "🙋", event: "•", wait: "⏳", done: "✅", me: "◆", away: "──" };
  return (p?.feed ?? []).map((x) => {
    const d = new Date(x.at ?? "");
    const time = Number.isNaN(d.getTime()) ? "" : `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
    return { key: x.key, time, mark: marks[x.kind] ?? "•", tag: x.tag ?? "", text: x.text ?? "", url: x.url || null,
      loud: x.kind === "you" && !seen[x.key] && !x.seen, fresh: Boolean(x.new) && !seen[x.key], away: x.kind === "away" };
  });
}

// The team under the avatar: one chip per Herdr space (a project's space holds its workers). The dot is the space's
// most urgent agent status (blocked pulses red: someone asks), the active space is raised, the tip lists who works
// there, a click selects the space. `list`: Herdr's spaces(); `agentsList`: its agents().
export function teamRows(list, agentsList, w) {
  const color = { blocked: "blocked", working: "working", done: "accent", idle: "dim" };
  return (list ?? []).map((sp) => {
    const who = (agentsList ?? []).filter((a) => a.space === sp.id);
    const tip = [sp.name, ...who.map((a) => `${a.program?.name ?? a.app ?? "agent"} · ${a.tab_name || a.title || a.address} · ${w.agent_state?.[a.status] ?? a.status}`)];
    return { id: sp.id, name: sp.name, active: Boolean(sp.active), status: sp.status ?? "idle", color: color[sp.status] ?? "dim",
      agents: who.length, asks: who.filter((a) => a.status === "blocked").length, tip: tip.join("\n") };
  });
}
