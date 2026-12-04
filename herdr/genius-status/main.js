// genius-status — the owner's panel of genius-ai-pro on the Herdr screen, top to bottom:
//   🎯 Focus          the owner's 1–3 priorities and the «не чіпаємо» lines (bin/genius focus)
//   🙋 Waits for you  only what needs the owner: a captain hold, a PR ready for the merge; oldest first, a click opens
//                     its link (the PR, or the report)
//   🎫 Session tickets Jira tickets, PRs and issues named in the coordinator's live session, the last first; a click opens one
//   ✅ Done today     and ⏱ the hours tracked of 8
//   🏋 Heavy queue    (left column, under Who works) who holds a heavy slot, who waits for one, and why it stands
//   Requests          questions of workers to the coordinator: folded, at the bottom (a click unfolds)
// The models' limits stay in the status bar (mod genius-footer). Spaces are Herdr's / genius-spaces' own block.
// props.section: "panel" (all of it, the right column of the layout `genius`), or one shelf of the older layout:
// "done" (Done today + hours), "requests", "tree" (Who works), "heavy" (the heavy queue).
// Data: `bin/genius panel --json` of the folder named in root.json (bin/genius panel install writes it), every
// minute and when state/ changes. Read-only: it writes nothing and types nothing anywhere.

import { View, div, image, svg } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { exec, readTextFile, watchFolder, appHome, agents, terminals, panes, run, theme, shared, setShared, props, notify, checking } from "herdr";
import { words, focusRows, waitingRows, waitingSummary, ticketRows, doneRows, requestRows, newWaits, treeRows, heavyRows } from "./model.js";

const KEY = "genius.panel";
const EVERY = 60 * 1000;
const SOON = 10 * 1000;                      // state/ changes often: at most one read per 10 s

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
        }
      });
    });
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
            for (const x of newWaits(now.panel, panel).slice(0, 3)) notify({ title: `🙋 ${x.tag ? `${x.tag} · ` : ""}${x.text}`, body: x.question, level: "warning" });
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
    const grows = (id) => this.section !== "panel" || id === "waiting" || id === "tickets";
    const sec = (id, title, count, color, body) => {
      const open = !this.fold[id];
      if (!grows(id)) return [v_flex().id(`s-${id}`).flex_none().child(this.head(t, id, title, count, color)).when(open, (el) => el.children(body()))];
      return [v_flex().id(`s-${id}`).min_h(0).when(open, (el) => el.flex_1())
        .child(this.head(t, id, title, count, color).flex_none())
        .when(open, (el) => el.child(v_flex().id(`sb-${id}`).flex_1().min_h(0).pb(4).overflow_y_scrollbar().children(body())))];
    };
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
        ...sec("focus", `🎯 ${w.focus}`, null, t.accent, () => this.focus(t, w, p)),
        ...sec("waiting", `🙋 ${w.waiting}`, waits, waits ? t.blocked : t.done, () => this.waiting(t, w, p)),
        ...sec("tickets", `🎫 ${w.tickets}`, ticketRows(p).length, t.accent, () => this.tickets(t, w, p)),
        ...sec("requests", w.requests, requestRows(everyAgent()).length, t.dim, () => this.requests(t, w)),
      ];
    }
    const errors = [...(data.error ? [data.error] : []), ...((p?.errors) ?? [])];
    return v_flex().size_full().bg(t.chrome)
      .children(errors.map((e, i) => div().id(`err-${i}`).px(12).py(3).text_size(11).text_color(t.blocked).truncate().tooltip(e).child(`⚠️ ${e}`)))
      .child(v_flex().id(`body-${this.section}`).flex_1().min_h(0).pt(4).children(body));
  }
}
