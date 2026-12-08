// genius-status — the owner's panel of genius-ai-pro on the Herdr screen, top to bottom:
//   🎯 Focus          the owner's 1–3 priorities and the «не чіпаємо» lines (bin/genius focus)
//   🙋 Waits for you  only what needs the owner: a captain hold, a PR ready for the merge; oldest first, a click opens
//                     its link (the PR, or the report). Hidden by default: the footer's 🙋 N (mod genius-footer) shows
//                     and hides it through shared("genius.waits.open"). While the avatar's own window is open
//                     (state/avatar-window.pid, read through avatar/run status) the avatar says what waits in today's
//                     focus: every minute `bin/genius nudge` picks the one phrase (or none) by the owner's limits and
//                     voice/bin/speak says it, silent when the sound is off
//   🎫 Session tickets Jira tickets, PRs and issues named in the coordinator's live session, the last first; a click opens one
//                     Hidden while the avatar's window is open: with the avatar the owner works by voice, not by clicks
//   📜 Today's feed   only while the avatar is open, under the pinned Focus: what happened today (panel.feed), newest
//                     first; a click opens the row's PR, ticket or report. Herdr's left «Done today» block is hidden
//                     meanwhile (layout.hide done) and shown again when the avatar closes
//   ✅ Done today     and ⏱ the hours tracked of 8
//   🏋 Heavy queue    (left column, under Who works) who holds a heavy slot, who waits for one, and why it stands
//   (Requests, the questions of workers to the coordinator, are not in this panel: only section "requests" shows them)
// The models' limits stay in the status bar (mod genius-footer). Spaces are Herdr's / genius-spaces' own block.
// props.section: "panel" (all of it, the right column of the layout `genius`), or one shelf of the older layout:
// "done" (Done today + hours), "requests", "tree" (Who works), "heavy" (the heavy queue).
// Data: `bin/genius panel --json` of the folder named in root.json (bin/genius panel install writes it), every
// minute and when state/ changes. It writes no files and types nothing in any terminal; the avatar's phrases are handed
// to voice/bin/speak.

import { View, div, image, svg } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { exec, readTextFile, watchFolder, appHome, agents, terminals, panes, spaces, run, theme, shared, setShared, props, notify, checking } from "herdr";
import { words, focusRows, waitingRows, waitingSummary, ticketRows, doneRows, requestRows, newWaits, treeRows, heavyRows,
  avatarState, feedRows, teamRows } from "./model.js";

const KEY = "genius.panel";
const WAITS_OPEN = "genius.waits.open";      // the footer's 🙋 N shows the list of what waits
const DOCK_PX = 340;                         // this column's width without the avatar (layout `genius`)
const FEED_SEEN = "genius.feed.seen";        // the feed rows clicked (this app run)
const EVERY = 60 * 1000;
const SOON = 10 * 1000;                      // state/ changes often: at most one read per 10 s
const SAYS_AS = "genius-avatar";             // the avatar's speak session: its newer phrase replaces the older

const openUrl = (url) => { if (url) exec("open", [url]); };

// Herdr's agents with a pane, plus the sub-agents (terminals with a parent and no pane).
function everyAgent() {
  const cwd = new Map(panes().map((p) => [p.pane, p.cwd]));
  const all = terminals();
  const said = new Map(all.map((k) => [k.address, k.report?.msg]));
  const top = agents().map((a) => ({ address: a.address, pane: a.pane, status: a.status, seq: a.seq, cwd: cwd.get(a.pane),
    where: a.space_name, title: a.title || a.program?.name || a.address, msg: said.get(a.address) }));
  const seen = new Set(top.map((a) => a.address));
  const subs = all.filter((k) => k.parent && k.state === "live" && k.status && !seen.has(k.address))
    .map((k) => ({ address: k.address, status: k.status, seq: 0, cwd: k.cwd, where: k.name || k.address,
      title: k.name || k.address, msg: k.report?.msg }));
  return [...top, ...subs];
}

function openAgent(a) {
  if (a.pane) run("pane.focus", { pane: a.pane });
  else run("terminal.peek", { terminal: a.address });
}

// A worker's terminal by its endpoint ("default:t2h5" → "t2h5").
function openWorker(target) {
  const addr = String(target ?? "").split(":").pop();
  const a = addr && everyAgent().find((g) => g.address === addr);
  if (a) openAgent(a);
}

export default class GeniusPanel extends View {
  init(_props, cx) {
    this.section = props()?.section ?? "panel";
    this.fold = { requests: true };            // folded sections; Requests starts folded
    cx.spawn(async (cx) => {
      try { this.root = JSON.parse((await readTextFile(`${appHome()}/mods/genius-status/root.json`)) ?? "").root; } catch { this.root = null; }
      if (this.root) {
        // The layout speaks English by default; ui_language overrides it.
        try { this.lang = JSON.parse((await readTextFile(`${this.root}/genius.config.json`)) ?? "{}").ui_language ?? "en"; } catch { this.lang = "en"; }
      }
      cx.notify();
      if (!this.root || checking()) return;
      setShared(KEY, { ...(shared(KEY) ?? {}), busy: 0 });  // a hot reload in the middle of a read
      cx.timer.every(EVERY, (cx) => this.refresh(cx));
      this.refresh(cx);
      cx.spawn(async (cx) => {
        const dir = `${this.root}/state`;
        for (;;) {
          const paths = await watchFolder(dir);
          if (paths.some((p) => p === dir || /(focus\.json|\.status|done-[\d-]+\.jsonl)$/.test(p))) this.refresh(cx, SOON);
          if (this.section === "panel" && paths.some((p) => p === dir || p.endsWith("/avatar-window.pid"))) this.readAvatar(cx);
        }
      });
      if (this.section === "panel") {
        this.readAvatar(cx);
        cx.timer.every(EVERY, (cx) => this.nudge(cx));
      }
    });
  }

  avatarOn() { return this.avatar === "on"; }

  // Is the avatar window open? avatar/run status checks the pid in state/avatar-window.pid (alive, and GeniusAvatar).
  // Read at start and whenever that file changes (the window opened, or it was quit from its own menu).
  readAvatar(cx) {
    if (checking()) return;
    cx.spawn(async (cx) => {
      let r;
      try { r = await exec(`${this.root}/avatar/run`, ["status"], { cwd: this.root, timeout: 10000 }); } catch { return; }
      const now = avatarState(r);
      if (now === this.avatar) return;
      this.avatar = now;
      // «Done today» on the left says what the feed says: hidden while the avatar is open.
      // The avatar's layout: the left sidebar goes (its spaces and Who works are 👥 the team, Done today is the feed),
      // the terminal takes 60 % of the width and this column 40 % (avatar/run sizes the avatar to the same share).
      // Closing the avatar gives the sidebar and the fixed column width back.
      try {
        if (now === "on") {
          run("layout.hide", { id: "sidebar" });
          run("layout.resize", { id: "work", weight: 60 });
          run("layout.resize", { id: "genius", weight: 40 });
        } else {
          run("layout.show", { id: "sidebar" });
          run("layout.resize", { id: "genius", px: DOCK_PX });
        }
      } catch {}
      cx.notify();
    });
  }

  // The avatar's reminder of this minute: bin/genius nudge keeps the limits and the state, this only says its phrase.
  nudge(cx) {
    const p = shared(KEY)?.panel;
    if (!this.avatarOn() || !p || this.nudging) return;
    this.nudging = true;
    cx.spawn(async () => {
      try {
        const arg = JSON.stringify({ focus: p.focus, waiting: p.waiting, feed: (p.feed ?? []).slice(0, 40), mood: this.mood(p) });
        const r = await exec(`${this.root}/bin/genius`, ["nudge", "--from-panel", arg], { cwd: this.root, timeout: 60000 });
        if (r.code === 0) this.say(String(r.stdout ?? "").trim());
      } catch {}
      this.nudging = false;
    });
  }

  // The hologram's color as a traffic light: red when something fell (a red wait, a stuck worker), amber when
  // something new needs the owner (an agent asks, a wait that appeared today, a 🙋 of the feed not clicked yet),
  // else calm (the look's own color). The 13 old waits do not count: an always-amber avatar says nothing.
  mood(p) {
    const today = new Date().toLocaleDateString("sv");
    const waits = (p.waiting ?? []).filter((x) => !x.muted);
    if (waits.some((x) => x.red) || (p.tree?.children ?? []).some((k) => k.state === "stuck")) return "red";
    const asks = agents().some((a) => a.status === "blocked");
    const fresh = waits.some((x) => x.since && new Date(x.since).toLocaleDateString("sv") === today);
    const unseen = feedRows(p, shared(FEED_SEEN) ?? {}).some((r) => r.loud);
    return asks || fresh || unseen ? "amber" : "calm";
  }

  // A phrase to the one voice of the machine; voice/bin/speak stays silent when the sound is off.
  say(text) {
    if (text && this.root && !checking()) exec(`${this.root}/voice/bin/speak`, ["--from", SAYS_AS, text]);
  }

  w() { return words(this.lang); }

  // One read for every copy of the mod (the shared key); `gap` skips a read when the last one is that fresh.
  refresh(cx, gap = 0) {
    const now = shared(KEY) ?? {};
    if (!this.root || (now.busy && Date.now() - now.busy < 90000) || (gap && now.at && Date.now() - now.at < gap)) return;
    setShared(KEY, { ...now, busy: Date.now() });
    cx.spawn(async (cx) => {
      let next;
      try {
        const r = await exec(`${this.root}/bin/genius`, ["panel", "--json"], { cwd: this.root, timeout: 90000 });
        if (r.code === 0) {
          const panel = JSON.parse(r.stdout);
          if (this.section === "panel") {
            const fresh = newWaits(now.panel, panel);
            for (const x of fresh.slice(0, 3)) notify({ title: `🙋 ${x.tag ? `${x.tag} · ` : ""}${x.text}`, body: x.question, level: "warning" });
          }
          next = { panel, at: Date.now() };
        } else {
          next = { ...shared(KEY), error: (r.stderr || `exit ${r.code}`).trim().split("\n").pop() };
        }
      } catch (e) {
        next = { ...shared(KEY), error: String(e?.message ?? e) };
      }
      setShared(KEY, { ...next, busy: 0 });
      cx.notify();
    });
  }

  // A section title: a color bar, the name, a count; a click folds it.
  head(t, id, title, count, color) {
    const folded = Boolean(this.fold[id]);
    return h_flex().id(`h-${id}`).px(12).py(6).gap(8).items_center().cursor_pointer().hover((s) => s.bg(t.hover))
      .on_click((_e, cx) => { this.fold[id] = !folded; cx.notify(); })
      .child(div().w(3).h(13).rounded(2).bg(color))
      .child(div().text_size(11.5).font_semibold().text_color(color).child(title))
      .when(count != null, (el) => el.child(div().px(6).rounded(8).bg(t.raised).text_size(11).text_color(t.foreground).child(String(count))))
      .child(div().flex_1())
      .child(div().text_size(10).text_color(t.dim).child(folded ? "▸" : "▾"));
  }

  note(t, text, color) { return div().px(12).py(4).text_size(12).text_color(color ?? t.muted).child(text); }

  focus(t, w, p) {
    const f = focusRows(p, w);
    if (f.empty) return [this.note(t, f.new_day || w.no_focus)];
    const dim = Boolean(f.yesterday);
    return [
      ...(f.yesterday ? [this.note(t, f.yesterday, t.dim)] : []),
      ...(f.frame ? [this.note(t, f.frame, t.muted)] : []),
      ...f.items.map((i) => div().id(`f-${i.n}`).px(12).py(2).text_size(12.5).font_semibold()
        .text_color(i.done || dim ? t.dim : t.accent).when(i.done, (el) => el.line_through()).child(`${i.done ? "✅" : "🎯"} ${i.text}`)),
      ...f.hands_off.map((h, n) => div().id(`fh-${n}`).px(12).py(2).text_size(12).text_color(t.working).child(`🚫 ${h}`)),
      ...(f.stale ? [this.note(t, f.stale, t.dim)] : []),
    ];
  }

  // The line before the first row that is outside the day's frame.
  outside(t, w, n) { return this.note(t, `${w.outside} · ${n}`, t.dim); }

  waiting(t, w, p) {
    const open = Boolean(this.fold["w-out"]);                 // this.fold["w-out"]: the folded rows of other projects are open
    const rows = waitingRows(p, w, Date.now(), open);
    const sum = waitingSummary(p, w);
    const tail = [
      ...(sum.outside ? [h_flex().id("w-out").px(12).py(4).gap(6).text_size(12).cursor_pointer().hover((s) => s.bg(t.hover))
        .on_click((_e, cx) => { this.fold["w-out"] = !open; cx.notify(); })
        .child(div().text_color(t.dim).child(open ? "▾" : "▸")).child(div().text_color(t.dim).child(sum.outside_label))] : []),
      ...(sum.later ? [div().id("w-later").px(12).py(4).text_size(12).text_color(t.dim).tooltip(sum.later_tip).child(`⏸ ${sum.later_label}`)] : []),
    ];
    if (!rows.length) return [this.note(t, w.nothing_waits, t.done), ...tail];
    return [...this.waitingBody(t, w, rows), ...tail];
  }

  waitingBody(t, w, rows) {
    return rows.flatMap((r) => [v_flex().id(`w-${r.id}`).px(12).py(5).gap(2).opacity(r.muted ? 0.5 : 1)
      .when(Boolean(r.url), (el) => el.cursor_pointer().hover((s) => s.bg(t.hover)).tooltip(`${w.open}: ${r.url}`).on_click(() => openUrl(r.url)))
      .child(h_flex().gap(6).text_size(12.5)
        .child(div().flex_none().child(r.mark))
        .when(Boolean(r.tag), (el) => el.child(div().flex_none().text_color(t.foreground).child(r.tag)))
        .child(div().flex_1().min_w(0).truncate().text_color(t.foreground).tooltip(r.full ? `${r.text}\n\n${r.full}` : r.text).child(r.text))
        .child(div().flex_none().text_size(11).text_color(t.dim).child(r.age)))]);
  }

  // A click opens the ticket in the browser (macOS `open <url>`, the same way as a row of «Waits for you»).
  // 👥 the team under the avatar: a chip per Herdr space (its workers live there), the dot its most urgent agent
  // (red: someone asks you), the shown space raised; a click selects the space, the tip lists who works in it.
  team(t, w) {
    const rows = teamRows(spaces(), agents(), w);
    const working = rows.reduce((n, r) => n + r.agents, 0);
    const asks = rows.reduce((n, r) => n + r.asks, 0);
    const head = h_flex().id("team-head").gap(6).items_center().text_size(10.5).text_color(t.dim)
      .child(`👥 ${w.team} · ${working || w.team_free}`)
      .when(asks > 0, (el) => el.child(div().flex_1()).child(div().text_color(t.blocked).child(`${asks} ${w.team_asks}`)));
    const chips = h_flex().id("team-chips").flex_wrap().gap(5).children(rows.map((r) => h_flex().id(`tm-${r.id}`).gap(5).items_center()
      .px(7).py(2).rounded(10).bg(r.active ? t.hover : t.raised).border(1)
      .border_color(r.asks ? t.blocked : r.active ? t.accent : t.border)
      .cursor_pointer().hover((s) => s.bg(t.hover)).tooltip(r.tip).on_click(() => run("space.select", { id: r.id }))
      .child(div().size(7).rounded(4).bg(t[r.color] ?? t.dim))
      .child(div().text_size(11).font_semibold().text_color(r.agents || r.active ? t.foreground : t.muted).child(r.name))
      .when(r.agents > 0, (el) => el.child(div().text_size(10.5).text_color(t.dim).child(String(r.agents))))));
    return v_flex().id("team").flex_none().px(10).pt(6).pb(8).gap(5).border_t(1).border_b(1).border_color(t.border)
      .child(head).when(rows.length > 0, (el) => el.child(chips));
  }

  // The day's feed under the pinned Focus (avatar open): a click opens the row's link and quiets a 🙋 row.
  feed(t, w, p) {
    const seen = shared(FEED_SEEN) ?? {};
    const rows = feedRows(p, seen);
    if (!rows.length) return [this.note(t, w.no_feed, t.dim)];
    return rows.map((r) => r.away
      ? h_flex().id(`fd-${r.key}`).px(12).py(3).gap(6).items_center().text_size(11).text_color(t.accent)
        .child(div().flex_1().h(1).bg(t.border)).child(div().flex_none().child(r.text)).child(div().flex_1().h(1).bg(t.border))
      : h_flex().id(`fd-${r.key}`).px(12).py(2).gap(6).text_size(12).when(r.fresh, (el) => el.bg(t.raised))
      .when(Boolean(r.url), (el) => el.cursor_pointer().hover((s) => s.bg(t.hover)))
      .tooltip(r.url ? `${r.text}\n${w.open}: ${r.url}` : r.text)
      .on_click(() => { if (r.url) openUrl(r.url); setShared(FEED_SEEN, { ...(shared(FEED_SEEN) ?? {}), [r.key]: true }); })
      .child(div().flex_none().text_color(t.dim).child(r.time))
      .child(div().flex_none().child(r.mark))
      .when(Boolean(r.tag), (el) => el.child(div().flex_none().text_color(t.muted).child(r.tag)))
      .child(div().flex_1().min_w(0).truncate().text_color(r.loud ? t.blocked : t.foreground).child(r.text)));
  }

  tickets(t, w, p) {
    const rows = ticketRows(p);
    if (!rows.length) return [this.note(t, w.no_tickets, t.dim)];
    return rows.map((r) => h_flex().id(`tk-${r.key}`).px(12).py(2).gap(6).text_size(12).cursor_pointer()
      .hover((s) => s.bg(t.hover)).tooltip(`${w.open}: ${r.url}`).on_click(() => openUrl(r.url))
      .child(div().flex_none().child(r.mark))
      .child(div().flex_none().text_color(t.foreground).child(r.key))
      .child(div().flex_1().min_w(0).truncate().text_color(t.muted).child(r.title)));
  }

  done(t, w, p) {
    const d = doneRows(p, w);
    return [
      ...(d.items.length ? d.items.map((x, i) => div().id(`d-${i}`).px(12).py(2).text_size(11.5).text_color(t.dim).truncate().tooltip(x).child(`✅ ${x}`))
        : [this.note(t, w.no_done)]),
    ];
  }

  // A model's face: the program's own icon from Herdr's live list, else the app's icon of that harness.
  face(program, harness, t) {
    if (program?.icon) return program.tint ? svg(program.icon).size(14).flex_none().text_color(t.foreground) : image(program.icon).w(14).h(14).flex_none();
    return harness ? image(`icons/${harness}.svg`).w(14).h(14).flex_none() : div().flex_none().child("🤖");
  }

  tree(t, w, p) {
    const live = agents();
    const progOf = (addr) => live.find((a) => a.address === addr)?.program ?? null;
    const kidAddrs = new Set((p.tree?.children ?? []).map((k) => k.terminal));
    const cwd = new Map(panes().map((x) => [x.pane, x.cwd]));
    const me = live.find((a) => !kidAddrs.has(a.address) && cwd.get(a.pane) === this.root);
    const subs = terminals().filter((k) => k.parent && k.state === "live").map((k) => ({ address: k.address, parent: k.parent, name: k.name, status: k.status }));
    const tr = treeRows(p, w, subs);
    const rows = [h_flex().id("tr-root").px(12).py(3).gap(6).items_center().text_size(12.5).font_semibold().text_color(t.accent)
      .child(this.face(me?.program, "claude", t)).child(tr.name)];
    if (!tr.kids.length) rows.push(this.note(t, `   ${w.no_workers}`, t.dim));
    tr.kids.forEach((k, n) => {
      const last = n === tr.kids.length - 1;
      if (k.outside_first) rows.push(this.outside(t, w, k.outside_first));
      rows.push(h_flex().id(`tr-${k.id}`).pl(14).pr(12).py(1).gap(5).items_center().text_size(12).cursor_pointer().hover((s) => s.bg(t.hover)).opacity(k.muted ? 0.5 : 1)
        .tooltip(`${k.id}\n${k.model}`).on_click(() => openWorker(k.target))
        .child(div().flex_none().text_color(t.dim).child(last ? "└" : "├"))
        .child(this.face(progOf(k.terminal), k.harness, t))
        .child(div().flex_1().min_w(0).truncate().text_color(t.foreground).child(k.short))
        .child(div().flex_none().text_size(10.5).text_color(t.muted).child(k.model.split(" · ")[0].split(" ").pop()))
        .when(Boolean(k.wait), (el) => el.child(div().flex_none().text_size(10.5).text_color(t.working).tooltip(k.wait).child(`⏳ ${k.wait}`)))
        .child(div().flex_none().text_size(10.5).text_color(t[k.color] ?? t.dim).child(k.state)));
      k.subs.forEach((s, i) => rows.push(h_flex().id(`trs-${s.address}`).pl(14).pr(12).py(1).gap(5).text_size(11.5).cursor_pointer()
        .hover((x) => x.bg(t.hover)).on_click(() => run("terminal.peek", { terminal: s.address }))
        .child(div().flex_none().text_color(t.dim).child(`${last ? " " : "│"}  ${i === k.subs.length - 1 ? "└" : "├"}`))
        .child(div().flex_1().min_w(0).truncate().text_color(t.muted).child(`🤖 ${s.name}`))));
    });
    return rows;
  }

  heavy(t, w, p) {
    const q = heavyRows(p, w);
    if (q.off) return [div().px(12).py(4).text_size(12).text_color(t.dim).tooltip(q.why || q.off).child(q.off)];
    if (q.free) return [this.note(t, q.free, t.dim)];
    const rows = q.holders.map((h) => h_flex().id(`hv-${h.key}`).px(12).py(1).gap(6).items_center().text_size(12)
      .tooltip(h.cmd || h.who)
      .child(div().flex_none().child("▶"))
      .child(div().flex_none().text_color(t.foreground).child(h.who))
      .child(div().flex_1().min_w(0).truncate().text_size(11).text_color(t.muted).child(h.cmd))
      .when(h.pg, (el) => el.child(div().flex_none().px(4).rounded(4).bg(t.raised).text_size(10).text_color(t.accent).child("pg")))
      .child(div().flex_none().text_size(10.5).text_color(t.dim).child(h.age)));
    q.waiting.forEach((x) => rows.push(h_flex().id(`hw-${x.key}`).px(12).py(1).gap(6).items_center().text_size(12)
      .child(div().flex_none().child(x.priority ? "⚡" : "⏳"))
      .child(div().flex_1().min_w(0).truncate().text_color(t.foreground).child(x.who))
      .when(x.pg, (el) => el.child(div().flex_none().px(4).rounded(4).bg(t.raised).text_size(10).text_color(t.accent).child("pg")))
      .child(div().flex_none().text_size(10.5).text_color(t.working).child(`${w.waits} ${x.age}`))));
    if (q.reason) rows.push(div().px(12).py(3).text_size(11).truncate().text_color(t.dim).tooltip(q.reason).child(q.reason));
    return rows;
  }

  requests(t, w) {
    const rows = requestRows(everyAgent());
    if (!rows.length) return [this.note(t, w.no_requests)];
    return rows.map((r) => v_flex().id(`r-${r.agent.address}`).px(12).py(3).gap(1).cursor_pointer().hover((s) => s.bg(t.hover))
      .on_click(() => openAgent(r.agent))
      .child(div().text_size(11.5).truncate().text_color(t.muted).child(`${r.tag} · 🤖 ${r.agent.title}`))
      .child(div().text_size(11).truncate().text_color(t.dim).child(r.agent.status === "blocked" ? (r.agent.msg || w.agent_asks) : w.agent_done)));
  }

  render() {
    const t = theme();
    const w = this.w();
    const data = shared(KEY) ?? {};
    const p = data.panel ?? null;
    // A shelf: its title stays put, only its list scrolls. Shelves share the height and
    // shrink when they do not fit; a shelf alone in its block takes the whole block.
    // In the right panel the long lists (what waits, the work) share what the short shelves leave.
    const grows = (id) => this.section !== "panel" || id === "waiting" || id === "tickets" || id === "feed";
    const sec = (id, title, count, color, body) => {
      const open = !this.fold[id];
      if (!grows(id)) return [v_flex().id(`s-${id}`).flex_none().child(this.head(t, id, title, count, color)).when(open, (el) => el.children(body()))];
      return [v_flex().id(`s-${id}`).min_h(0).when(open, (el) => el.flex_1())
        .child(this.head(t, id, title, count, color).flex_none())
        .when(open, (el) => el.child(v_flex().id(`sb-${id}`).flex_1().min_h(0).pb(4).overflow_y_scrollbar().children(body())))];
    };
    // The avatar open: its window takes the top half of this column (avatar/run docks it there); under it the team and
    // Focus take only the height of their rows, and the day's feed takes all the rest, right under Focus.
    const docked = this.section === "panel" && this.avatarOn() && Boolean(p);
    let body;
    if (this.root === null) body = [this.note(t, w.noroot, t.blocked)];
    else if (!p) body = [this.note(t, w.loading)];
    else if (this.section === "done") body = sec("done", w.done, p.done?.count ?? 0, t.done, () => this.done(t, w, p));
    else if (this.section === "tree") body = sec("tree", `🌳 ${w.tree}`, (p.tree?.children ?? []).length, t.working, () => this.tree(t, w, p));
    else if (this.section === "heavy") {
      const q = heavyRows(p, w);
      body = sec("heavy", `🏋 ${w.heavy}`, q.count, q.count ? t.working : t.dim, () => this.heavy(t, w, p));
    } else if (this.section === "requests") body = sec("requests", w.requests, requestRows(everyAgent()).length, t.dim, () => this.requests(t, w));
    else {
      const waits = waitingSummary(p, w).inside;
      body = [
        ...(docked ? [] : sec("focus", `🎯 ${w.focus}`, null, t.accent, () => this.focus(t, w, p))),
        ...(shared(WAITS_OPEN) ? sec("waiting", `🙋 ${w.waiting}`, waits, waits ? t.blocked : t.done, () => this.waiting(t, w, p)) : []),
        // With the avatar open the owner works by voice: no shelf of tickets to click.
        ...(this.avatarOn() ? [] : sec("tickets", `🎫 ${w.tickets}`, ticketRows(p).length, t.accent, () => this.tickets(t, w, p))),
        ...(docked ? sec("feed", `📜 ${w.feed}`, (p.feed ?? []).length, t.accent, () => this.feed(t, w, p)) : []),
      ];
    }
    const errors = [...(data.error ? [data.error] : []), ...((p?.errors) ?? [])];
    return v_flex().size_full().bg(t.chrome)
      .when(docked, (el) => el.child(div().id("avatar-dock").flex_none().h_1_2()).child(this.team(t, w))
        .child(v_flex().id("focus-dock").flex_none().pb(4)
          .children(sec("focus", `🎯 ${w.focus}`, null, t.accent, () => this.focus(t, w, p)))))
      .children(errors.map((e, i) => div().id(`err-${i}`).px(12).py(3).text_size(11).text_color(t.blocked).truncate().tooltip(e).child(`⚠️ ${e}`)))
      .child(v_flex().id(`body-${this.section}`).flex_1().min_h(0).pt(4).children(body));
  }
}
