/* Financial Graph Lab: renders docs/data/site-data.js (window.FGL_DATA). No framework. */
(function () {
  "use strict";

  const D = window.FGL_DATA;
  // Evidence links point at the repository on GitHub. Change here if the repo moves.
  const REPO = "https://github.com/cyliay/financial-graph-research";
  const BRANCH = "master";
  const gh = (path, dir) => `${REPO}/${dir ? "tree" : "blob"}/${BRANCH}/${path}`;

  const $ = (sel, root = document) => root.querySelector(sel);
  const el = (tag, cls, html) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (html != null) n.innerHTML = html;
    return n;
  };
  const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const nf = (n) => n.toLocaleString("en-US");
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  if (!D) {
    document.body.insertAdjacentHTML("afterbegin",
      '<p style="padding:16px;background:#3a1d1d">Data missing: run docs/tools/export_site_data.py.</p>');
    return;
  }

  // ---------- data helpers ----------
  const QUERIES = D.queries;
  const ENG = { postgres: "PostgreSQL", neo4j: "Neo4j" };

  function fmtMs(v) {
    if (v == null) return "–";
    v += 1e-9; // round halves up: 0.585 is stored as 0.58499999...
    if (v < 10) return v.toFixed(2) + " ms";
    if (v < 100) return v.toFixed(1) + " ms";
    return nf(Math.round(v)) + " ms";
  }
  function fmtX(r) { return (r >= 10 ? Math.round(r) : r.toFixed(1)) + "×"; }
  function short(n) {
    if (n >= 1e6) return (n / 1e6).toFixed(2).replace(/\.?0+$/, "") + "<em>M</em>";
    if (n >= 1e3) return Math.round(n / 1e3) + "<em>K</em>";
    return String(n);
  }
  function row(runKey, query, group, engine) {
    return D.runs[runKey].rows.find((r) => r.query === query && r.group === group && r.engine === engine);
  }
  function groupFor(q, group) { return q.per_account ? group : "whole graph"; }
  function compare(runKey, q, group) {
    const g = groupFor(q, group);
    const pg = row(runKey, q.id, g, "postgres");
    const neo = row(runKey, q.id, g, "neo4j");
    if (!pg || !neo) return null;
    const winner = pg.median_ms <= neo.median_ms ? "postgres" : "neo4j";
    const ratio = Math.max(pg.median_ms, neo.median_ms) / Math.min(pg.median_ms, neo.median_ms);
    return { pg, neo, winner, ratio, group: g };
  }
  const runKeyFor = (ds, plan) => (ds === "100k" ? "100k" : plan === "custom" ? "5m_custom" : "5m_default");
  const cls = (eng) => (eng === "postgres" ? "pg" : "neo");

  // ---------- tooltip ----------
  const tip = $("#tip");
  function showTip(html, x, y) {
    tip.innerHTML = html;
    tip.classList.add("show");
    const r = tip.getBoundingClientRect();
    let left = x + 14, top = y + 14;
    if (left + r.width > window.innerWidth - 8) left = x - r.width - 14;
    if (top + r.height > window.innerHeight - 8) top = y - r.height - 14;
    tip.style.left = Math.max(8, left) + "px";
    tip.style.top = Math.max(8, top) + "px";
  }
  const hideTip = () => tip.classList.remove("show");
  function bindTip(node, htmlFn) {
    node.addEventListener("mousemove", (e) => showTip(htmlFn(), e.clientX, e.clientY));
    node.addEventListener("mouseleave", hideTip);
    node.addEventListener("focus", () => {
      const r = node.getBoundingClientRect();
      showTip(htmlFn(), r.left + r.width / 2, r.bottom);
    });
    node.addEventListener("blur", hideTip);
  }
  function rowTip(r, label) {
    return `<div class="tip-title"><i style="background:var(--${cls(r.engine)})"></i>${ENG[r.engine]}${label ? " · " + esc(label) : ""}</div>
      <div class="tip-row">Median <b>${fmtMs(r.median_ms)}</b></div>
      <div class="tip-row">p95 <b>${fmtMs(r.p95_ms)}</b></div>
      <div class="tip-row">Mean <b>${fmtMs(r.mean_ms)}</b></div>
      <div class="tip-row">Timed runs <b>${nf(r.runs)}</b></div>
      <div class="tip-row">Result mismatches <b>${r.mismatches}</b></div>`;
  }

  // ---------- hero ----------
  const full = D.dataset.full;
  const topoFull = D.dataset.topology.find((t) => t.label === "full");
  const fills = {
    "tx-short": short(full.transactions),
    "acct-short": short(full.accounts),
    "q-count": String(QUERIES.length).padStart(2, "0"),
    "tx-words": (full.transactions / 1e6).toFixed(0) + " million",
    "max-out": nf(topoFull.max_out_degree),
  };
  document.querySelectorAll("[data-fill]").forEach((n) => { n.innerHTML = fills[n.dataset.fill]; });

  // Animated network: an illustration, seeded so it looks the same on every load.
  (function network() {
    const svg = $("#network");
    const NS = "http://www.w3.org/2000/svg";
    let seed = 20221;
    const rnd = () => { seed = (seed * 1664525 + 1013904223) % 4294967296; return seed / 4294967296; };
    const W = 560, H = 400;
    const hubs = [{ x: 170, y: 150 }, { x: 395, y: 120 }, { x: 330, y: 290 }];
    const nodes = hubs.map((h) => ({ ...h, hub: true, r: 7 }));
    const edges = [];
    hubs.forEach((h, hi) => {
      const n = 15 + Math.floor(rnd() * 5);
      for (let i = 0; i < n; i++) {
        const a = rnd() * Math.PI * 2, d = 55 + rnd() * 95;
        const x = Math.min(W - 14, Math.max(14, h.x + Math.cos(a) * d));
        const y = Math.min(H - 14, Math.max(14, h.y + Math.sin(a) * d * 0.8));
        nodes.push({ x, y, r: 2 + rnd() * 1.8 });
        edges.push([hi, nodes.length - 1]);
      }
    });
    for (let i = 0; i < 22; i++) {
      nodes.push({ x: 14 + rnd() * (W - 28), y: 14 + rnd() * (H - 28), r: 1.6 + rnd() * 1.4 });
    }
    // Sparse links between ordinary accounts, plus hub-to-hub flows.
    for (let i = 3; i < nodes.length; i++) {
      if (rnd() < 0.35) {
        let best = -1, bd = 1e9;
        for (let j = 3; j < nodes.length; j++) {
          if (j === i) continue;
          const d = Math.hypot(nodes[i].x - nodes[j].x, nodes[i].y - nodes[j].y);
          if (d < bd && d > 18) { bd = d; best = j; }
        }
        if (best > 0 && bd < 90) edges.push([i, best]);
      }
    }
    edges.push([0, 1], [1, 2], [2, 0]);

    const gE = document.createElementNS(NS, "g");
    const gN = document.createElementNS(NS, "g");
    const gP = document.createElementNS(NS, "g");
    svg.append(gE, gN, gP);
    edges.forEach(([a, b]) => {
      const l = document.createElementNS(NS, "line");
      l.setAttribute("x1", nodes[a].x); l.setAttribute("y1", nodes[a].y);
      l.setAttribute("x2", nodes[b].x); l.setAttribute("y2", nodes[b].y);
      const hubEdge = nodes[a].hub && nodes[b].hub;
      l.setAttribute("stroke", hubEdge ? "rgba(112,226,192,0.35)" : "rgba(124,170,255,0.16)");
      l.setAttribute("stroke-width", hubEdge ? 1.4 : 1);
      gE.append(l);
    });
    nodes.forEach((n) => {
      if (n.hub) {
        const halo = document.createElementNS(NS, "circle");
        halo.setAttribute("cx", n.x); halo.setAttribute("cy", n.y); halo.setAttribute("r", 16);
        halo.setAttribute("fill", "rgba(112,226,192,0.12)");
        if (!reduceMotion) {
          const an = document.createElementNS(NS, "animate");
          an.setAttribute("attributeName", "r"); an.setAttribute("values", "12;22;12");
          an.setAttribute("dur", (3 + rnd() * 2).toFixed(1) + "s"); an.setAttribute("repeatCount", "indefinite");
          halo.append(an);
        }
        gN.append(halo);
      }
      const c = document.createElementNS(NS, "circle");
      c.setAttribute("cx", n.x); c.setAttribute("cy", n.y); c.setAttribute("r", n.r);
      c.setAttribute("fill", n.hub ? "#70E2C0" : "#2c4568");
      c.setAttribute("stroke", n.hub ? "#081322" : "rgba(124,170,255,0.55)");
      c.setAttribute("stroke-width", n.hub ? 2 : 0.8);
      gN.append(c);
    });

    if (reduceMotion) return;
    // Particles follow the money: each one continues from where its last transfer ended.
    const out = nodes.map(() => []);
    edges.forEach(([a, b], i) => { out[a].push(i); out[b].push(i); });
    const particles = [];
    for (let i = 0; i < 20; i++) {
      const c = document.createElementNS(NS, "circle");
      c.setAttribute("r", 2.2);
      c.setAttribute("fill", i % 4 === 0 ? "#7CAAFF" : "#70E2C0");
      gP.append(c);
      const e = Math.floor(rnd() * edges.length);
      particles.push({ c, e, from: edges[e][0], t: rnd(), speed: 0.25 + rnd() * 0.35 });
    }
    let last = 0, visible = true;
    new IntersectionObserver(([en]) => { visible = en.isIntersecting; }).observe(svg);
    function frame(ts) {
      const dt = Math.min(0.05, (ts - last) / 1000 || 0);
      last = ts;
      if (visible) {
        particles.forEach((p) => {
          p.t += dt * p.speed;
          if (p.t >= 1) {
            const [a, b] = edges[p.e];
            const end = p.from === a ? b : a;
            const opts = out[end].filter((i) => i !== p.e);
            p.e = opts.length ? opts[Math.floor(rnd() * opts.length)] : p.e;
            p.from = opts.length ? end : edges[p.e][0];
            p.t = 0;
          }
          const [a, b] = edges[p.e];
          const s = nodes[p.from], f = nodes[p.from === a ? b : a];
          p.c.setAttribute("cx", s.x + (f.x - s.x) * p.t);
          p.c.setAttribute("cy", s.y + (f.y - s.y) * p.t);
          p.c.setAttribute("opacity", Math.sin(Math.PI * p.t) * 0.9 + 0.1);
        });
      }
      requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  })();

  // ---------- 01: is a graph database always faster? ----------
  (function question() {
    const perAcct = QUERIES.filter((q) => q.per_account);
    const q5 = QUERIES.find((q) => !q.per_account);

    // Wins on the full dataset, default settings, plus what account-specific plans change.
    const wins = { postgres: [], neo4j: [] };
    const rnd = perAcct.map((q) => compare("5m_default", q, "random"));
    ["postgres", "neo4j"].forEach((eng) => {
      const w = rnd.filter((c) => c.winner === eng);
      if (w.length) {
        const rs = w.map((c) => c.ratio);
        const codes = perAcct.filter((q, i) => rnd[i].winner === eng).map((q) => q.code);
        wins[eng].push(`${codes.join(", ")} from random accounts · ${fmtX(Math.min(...rs))}–${fmtX(Math.max(...rs))} faster`);
      }
    });
    perAcct.forEach((q) => {
      const d = compare("5m_default", q, "hub");
      const c = compare("5m_custom", q, "hub");
      if (d.winner === c.winner) {
        wins[d.winner].push(`${q.code} on hubs · ${fmtX(d.ratio)} faster`);
      } else {
        wins[d.winner].push(`${q.code} on hubs with default plans · ${fmtMs(d.neo.median_ms)} vs ${fmtMs(d.pg.median_ms)}`);
        wins[c.winner].push(`${q.code} on hubs with account-specific plans · ${fmtMs(c.pg.median_ms)} vs ${fmtMs(c.neo.median_ms)}`);
      }
    });
    const w5 = compare("5m_default", q5, "hub");
    wins[w5.winner].push(`${q5.code} over the whole graph · ${fmtX(w5.ratio)} faster`);
    $("#wins-pg").innerHTML = wins.postgres.map((t) => `<li>${esc(t)}</li>`).join("");
    $("#wins-neo").innerHTML = wins.neo4j.map((t) => `<li>${esc(t)}</li>`).join("");

    const cases = [...rnd, ...perAcct.map((q) => compare("5m_default", q, "hub")), w5];
    const neoN = cases.filter((c) => c.winner === "neo4j").length;
    const q4 = QUERIES.find((q) => q.id === "q4_cycles_3");
    const q4d = compare("5m_default", q4, "hub"), q4c = compare("5m_custom", q4, "hub");
    $("#answer-text").innerHTML =
      `On the full dataset with default settings, <strong>Neo4j</strong> is faster in ${neoN} of ${cases.length} measured cases and <strong>PostgreSQL</strong> in ${cases.length - neoN}. ` +
      `Random accounts barely touch the graph, so Postgres's lower per-query overhead wins. On hubs, execution plans decide: ` +
      `Q4 flips from a ${fmtX(q4d.ratio)} Neo4j lead to a ${fmtX(q4c.ratio)} Postgres lead when Postgres plans for each account.`;

    // Verdict matrix
    const cols = [
      { run: "100k", group: "random", head: "100k · random" },
      { run: "100k", group: "hub", head: "100k · hubs" },
      { run: "5m_default", group: "random", head: "5M · random" },
      { run: "5m_default", group: "hub", head: "5M · hubs" },
      { run: "5m_custom", group: "hub", head: "5M · hubs, account-specific plans" },
    ];
    const t = $("#matrix");
    t.innerHTML = `<thead><tr><th scope="col">Query</th>${cols.map((c) => `<th scope="col">${c.head}</th>`).join("")}</tr></thead>`;
    const tb = el("tbody");
    QUERIES.forEach((q) => {
      const tr = el("tr");
      tr.append(el("th", "qname", `<b>${q.code}</b>${esc(q.title)}`));
      tr.firstChild.scope = "row";
      const span = q.per_account ? cols.map((c) => [c, 1]) : [[cols[0], 2], [cols[2], 2], [cols[4], 1]];
      span.forEach(([c, n]) => {
        const td = el("td");
        td.colSpan = n;
        const cmp = compare(c.run, q, c.group);
        const chip = el("div", "chip " + cls(cmp.winner),
          `<span class="who">${ENG[cmp.winner]}</span><span class="x">${fmtX(cmp.ratio)}</span>`);
        chip.tabIndex = 0;
        chip.setAttribute("aria-label", `${q.code} ${c.head}: ${ENG[cmp.winner]} ${fmtX(cmp.ratio)} faster. PostgreSQL ${fmtMs(cmp.pg.median_ms)}, Neo4j ${fmtMs(cmp.neo.median_ms)}`);
        const scopeLabel = q.per_account ? c.head : `${D.runs[c.run].label} · whole graph`;
        bindTip(chip, () => `<div class="tip-title">${q.code} · ${esc(scopeLabel)}</div>
          <div class="tip-row">PostgreSQL <b>${fmtMs(cmp.pg.median_ms)}</b></div>
          <div class="tip-row">Neo4j <b>${fmtMs(cmp.neo.median_ms)}</b></div>`);
        td.append(chip);
        tr.append(td);
      });
      tb.append(tr);
    });
    t.append(tb);
  })();

  // ---------- 02: performance explorer ----------
  const state = { dataset: "5m", group: "hub", plan: "default" };
  const chart = $("#chart");
  const rowsUi = {};

  QUERIES.forEach((q) => {
    const r = el("div", "qrow");
    const meta = el("div", "qmeta", `<b>${q.code}</b><span class="qt">${esc(q.title)}</span><span class="verdict"></span><span class="scope"></span>`);
    const bars = el("div", "bars");
    const mk = (eng) => {
      const line = el("div", "bar-line", `<span class="bar-engine">${ENG[eng]}</span>`);
      const track = el("div", "bar-track");
      track.tabIndex = 0;
      const bar = el("div", "bar " + cls(eng));
      track.append(bar);
      const val = el("span", "bar-value");
      line.append(track, val);
      bars.append(line);
      return { track, bar, val };
    };
    const ui = { meta, pg: mk("postgres"), neo: mk("neo4j"), cmp: null };
    ["pg", "neo"].forEach((k) => bindTip(ui[k].track, () => {
      const rr = k === "pg" ? ui.cmp.pg : ui.cmp.neo;
      return rowTip(rr, `${q.code} · ${ui.cmp.group}`);
    }));
    r.append(meta, bars);
    chart.append(r);
    rowsUi[q.id] = ui;
  });

  function renderExplorer() {
    const runKey = runKeyFor(state.dataset, state.plan);
    const run = D.runs[runKey];
    const planSeg = document.querySelector('[data-control="plan"]');
    planSeg.querySelectorAll("button").forEach((b) => {
      b.disabled = state.dataset === "100k" && b.dataset.value === "custom";
      b.setAttribute("aria-pressed", String((state.dataset === "100k" ? "default" : state.plan) === b.dataset.value));
    });
    $("#run-note").textContent = `${run.label} · ${run.note}` +
      (state.dataset === "100k" ? " Account-specific plans were only measured on the full dataset." : "");

    QUERIES.forEach((q) => {
      const ui = rowsUi[q.id];
      const c = compare(runKey, q, state.group);
      ui.cmp = c;
      const max = Math.max(c.pg.median_ms, c.neo.median_ms);
      ui.pg.bar.style.width = (100 * c.pg.median_ms / max) + "%";
      ui.neo.bar.style.width = (100 * c.neo.median_ms / max) + "%";
      ui.pg.val.textContent = fmtMs(c.pg.median_ms);
      ui.neo.val.textContent = fmtMs(c.neo.median_ms);
      ui.pg.track.setAttribute("aria-label", `PostgreSQL median ${fmtMs(c.pg.median_ms)}`);
      ui.neo.track.setAttribute("aria-label", `Neo4j median ${fmtMs(c.neo.median_ms)}`);
      const v = $(".verdict", ui.meta);
      v.className = "verdict " + cls(c.winner);
      v.textContent = `${ENG[c.winner]} ${fmtX(c.ratio)} faster`;
      $(".scope", ui.meta).textContent = c.group === "whole graph" ? "whole graph" : `${c.group === "hub" ? "hub" : "random"} accounts`;
    });

    // Table view
    const rows = QUERIES.map((q) => [q, rowsUi[q.id].cmp]);
    $("#chart-table").innerHTML = `<table class="data"><thead><tr><th>Query</th><th>Scope</th><th>PG median</th><th>Neo4j median</th><th>PG p95</th><th>Neo4j p95</th><th>Runs</th><th>Faster</th></tr></thead><tbody>` +
      rows.map(([q, c]) => `<tr><td>${q.code} ${esc(q.title)}</td><td>${c.group}</td><td>${fmtMs(c.pg.median_ms)}</td><td>${fmtMs(c.neo.median_ms)}</td><td>${fmtMs(c.pg.p95_ms)}</td><td>${fmtMs(c.neo.p95_ms)}</td><td>${c.pg.runs}</td><td>${ENG[c.winner]} ${fmtX(c.ratio)}</td></tr>`).join("") +
      `</tbody></table>`;

    $("#insight").innerHTML = insightFor(runKey);
  }

  function insightFor(runKey) {
    const per = QUERIES.filter((q) => q.per_account);
    const byId = (id) => QUERIES.find((q) => q.id === id);
    const cs = per.map((q) => compare(runKey, q, state.group));
    const pgWins = cs.filter((c) => c.winner === "postgres");
    const range = (arr) => `${fmtX(Math.min(...arr.map((c) => c.ratio)))}–${fmtX(Math.max(...arr.map((c) => c.ratio)))}`;
    if (state.dataset === "100k") {
      const t100 = D.dataset.topology.find((t) => t.label === "first_100k");
      return `<strong>The 100k sample has almost no graph to traverse.</strong> Only ${(t100.largest_wcc_share * 100).toFixed(1)}% of its accounts sit in the largest connected component, and ${(t100.self_transfer_ratio * 100).toFixed(0)}% of rows are self-transfers. ` +
        `PostgreSQL wins ${pgWins.length} of ${per.length} per-account queries here (${range(pgWins.length ? pgWins : cs)}), but Neo4j's times are mostly its fixed per-query driver overhead of about 3 ms, not traversal. Switch to the full dataset to see real graph work.`;
    }
    if (state.group === "random") {
      const q1 = byId("q1_account_summary");
      const d = compare("5m_default", q1, "random"), c = compare("5m_custom", q1, "random");
      return `<strong>Random accounts send only a few transfers, so every query is light.</strong> PostgreSQL wins ${pgWins.length} of ${per.length} per-account queries by ${range(pgWins)}. That gap is Neo4j's fixed per-query overhead, not graph work. ` +
        (state.plan === "custom"
          ? `Planning every call costs Postgres a little: Q1 rises from ${fmtMs(d.pg.median_ms)} with default plans to ${fmtMs(c.pg.median_ms)}.`
          : `Hubs are where the engines differ: switch to <em>Hubs</em>.`);
    }
    const q4 = byId("q4_cycles_3"), q2 = byId("q2_reach_2_hops"), q3 = byId("q3_reach_3_hops");
    const d4 = compare("5m_default", q4, "hub"), c4 = compare("5m_custom", q4, "hub");
    const r2 = compare(runKey, q2, "hub"), r3 = compare(runKey, q3, "hub");
    if (state.plan === "default") {
      return `<strong>Hubs do real work.</strong> Neo4j leads the reach queries by ${fmtX(r2.ratio)} (Q2) and ${fmtX(r3.ratio)} (Q3). ` +
        `Q4 looks like a Neo4j win too, ${fmtMs(d4.neo.median_ms)} against ${fmtMs(d4.pg.median_ms)}, but that Postgres number comes from a generic plan reused for every account. Switch to <em>Account-specific</em> plans to see it change.`;
    }
    return `<strong>With account-specific plans, Postgres Q4 on hubs falls from ${fmtMs(d4.pg.median_ms)} to ${fmtMs(c4.pg.median_ms)}</strong>, ${fmtX(c4.ratio)} faster than Neo4j. ` +
      `Q2 and Q3 barely move (Neo4j still leads ${fmtX(r2.ratio)} and ${fmtX(r3.ratio)}), so that lead isn't about plan caching. Section 03 shows why.`;
  }

  document.querySelectorAll(".seg[data-control]").forEach((seg) => {
    seg.addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (!b || b.disabled) return;
      state[seg.dataset.control] = b.dataset.value;
      seg.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      renderExplorer();
    });
  });
  $("#toggle-table").addEventListener("click", (e) => {
    const on = e.currentTarget.getAttribute("aria-pressed") !== "true";
    e.currentTarget.setAttribute("aria-pressed", String(on));
    e.currentTarget.textContent = on ? "Show as chart" : "Show as table";
    $("#chart").hidden = on;
    $("#chart-table").hidden = !on;
  });

  // ---------- tabs helper ----------
  function makeTabs(container, items, onSelect) {
    const buttons = items.map((it, i) => {
      const b = el("button", "tab", esc(it.label));
      b.type = "button";
      b.setAttribute("role", "tab");
      b.setAttribute("aria-selected", String(i === 0));
      b.tabIndex = i === 0 ? 0 : -1;
      b.addEventListener("click", () => select(i));
      b.addEventListener("keydown", (e) => {
        if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
          const n = (i + (e.key === "ArrowRight" ? 1 : -1) + items.length) % items.length;
          select(n); buttons[n].focus();
        }
      });
      container.append(b);
      return b;
    });
    function select(i) {
      buttons.forEach((b, j) => { b.setAttribute("aria-selected", String(i === j)); b.tabIndex = i === j ? 0 : -1; });
      onSelect(items[i]);
    }
    onSelect(items[0]);
  }

  // ---------- 03: behind the query ----------
  (function plans() {
    const view = $("#plan-view");
    const tabs = D.plans.tabs.map((t) => ({ ...t }));
    tabs.push({ id: "q1", label: "Q1 · not analysed" });

    function benchLine(label, ms) { return `<div class="v"><span>${label}</span><span>${fmtMs(ms)}</span></div>`; }

    function render(tab) {
      view.innerHTML = "";
      if (tab.id === "q1") {
        const q1 = QUERIES.find((q) => q.id === "q1_account_summary");
        const c = compare("5m_custom", q1, "hub");
        view.append(el("div", "card plan-empty",
          `<h3>Q1 has benchmark results, but no captured plans.</h3><p>${esc(D.plans.q1.text)}</p>
           <p>Hub medians, account-specific plans: PostgreSQL ${fmtMs(c.pg.median_ms)}, Neo4j ${fmtMs(c.neo.median_ms)}.</p>
           <p class="plan-source">Source: <a href="${gh(D.plans.q1.source)}">${esc(D.plans.q1.source)}</a></p>`));
        return;
      }
      const q = QUERIES.find((x) => x.id === tab.query);
      const c = compare("5m_custom", q, "hub");
      let bench = benchLine("PostgreSQL", c.pg.median_ms) + benchLine("Neo4j", c.neo.median_ms);
      if (tab.id === "q2") {
        const c3 = compare("5m_custom", QUERIES.find((x) => x.id === "q3_reach_3_hops"), "hub");
        bench = `<span class="k">Q2 benchmark medians, hubs</span>` + bench +
          `<span class="k" style="margin-top:6px">Q3</span>` + benchLine("PostgreSQL", c3.pg.median_ms) + benchLine("Neo4j", c3.neo.median_ms);
      } else {
        bench = `<span class="k">Benchmark medians, ${q.per_account ? "hubs, account-specific plans" : "whole graph"}</span>` + bench;
      }
      view.append(el("div", "card plan-head",
        `<div><span class="eyebrow">${esc(q.code)} · ${tab.hub === "whole graph" ? "whole graph" : "hub " + esc(tab.hub)}</span>
          <h3 style="margin-top:12px">${esc(tab.headline)}</h3><p>${esc(tab.finding)}</p></div>
         <div class="plan-bench">${bench}</div>`));

      const all = [...tab.postgres.steps, ...tab.neo4j.steps].map((s) => s.rows || 0);
      const maxLog = Math.log10(Math.max(...all) + 1);
      const grid = el("div", "plans");
      [["postgres", tab.postgres], ["neo4j", tab.neo4j]].forEach(([eng, p]) => {
        const card = el("div", "card plan " + cls(eng),
          `<div class="plan-title"><h4>${esc(p.title)}</h4><span class="plan-total">${esc(p.total)}</span></div>
           <div class="plan-work">${esc(p.work)}</div>`);
        const ol = el("ol", "steps");
        p.steps.forEach((s) => {
          const li = el("li", "step" + (s.hot ? " hot" : "") + (s.never ? " never" : ""));
          const rowsTxt = s.never ? "never executed" : `${nf(s.rows)} row${s.rows === 1 ? "" : "s"}`;
          const chips = [];
          if (s.ms != null) chips.push(`<span class="mini${s.hot ? " hot" : ""}">≈ ${nf(s.ms)} ms${s.ms_note ? " " + esc(s.ms_note) : ""}</span>`);
          if (s.dbhits != null) chips.push(`<span class="mini${s.hot ? " hot" : ""}">${nf(s.dbhits)} db hits</span>`);
          li.innerHTML = `<div class="step-op">${esc(s.op)}</div>
            ${s.obj ? `<div class="step-obj">${esc(s.obj)}</div>` : ""}
            ${s.detail ? `<div class="step-detail">${esc(s.detail)}</div>` : ""}
            <div class="step-bar"><div class="step-track"><div class="step-fill"></div></div><span class="step-rows">${rowsTxt}</span></div>
            ${chips.length ? `<div class="step-chips">${chips.join("")}</div>` : ""}`;
          li.dataset.w = s.never || !s.rows ? 0 : (100 * Math.log10(s.rows + 1) / maxLog);
          ol.append(li);
        });
        card.append(ol);
        grid.append(card);
      });
      view.append(grid);
      view.append(el("p", "plan-scale",
        "Rows on a log scale shared by both engines. Amber marks the costliest steps. Neo4j Community reports rows and db hits per operator but not time."));
      const co = el("div", "callouts");
      tab.callouts.forEach((x) => co.append(el("div", "card callout", `<div class="callout-v">${esc(x.value)}</div><p>${esc(x.label)}</p>`)));
      view.append(co);
      view.append(el("p", "plan-source", `Source: <a href="${gh(tab.source)}">${esc(tab.source)}</a> · raw plans in <a href="${gh("results/query_plan_analysis/outputs", true)}">results/query_plan_analysis/outputs/</a>`));

      // Stagger the steps in.
      view.querySelectorAll(".step").forEach((li, i) => {
        const go = () => { li.classList.add("in"); $(".step-fill", li).style.width = li.dataset.w + "%"; };
        reduceMotion ? go() : setTimeout(go, 60 + i * 70);
      });
    }
    makeTabs($("#plan-tabs"), tabs, render);
  })();

  // ---------- 04: query library ----------
  (function library() {
    const view = $("#query-view");
    const KW = new Set(("SELECT FROM WHERE AND OR NOT WITH AS JOIN ON DISTINCT UNION GROUP BY ORDER LIMIT DESC ASC " +
      "COLLATE MATCH RETURN IN count sum coalesce").split(" "));
    function highlight(code) {
      return esc(code).replace(/('(?:[^'\\]|\\.)*'|"[^"]*"|%\(\w+\)s|\$\w+|:[A-Z][A-Za-z]*\b|\b\d+(?:\.\.\d+)?\b|\b[A-Za-z_]+\b)/g, (m) => {
        if (m[0] === "'" || m[0] === '"') return `<span class="str">${m}</span>`;
        if (m[0] === "%" || m[0] === "$") return `<span class="param">${m}</span>`;
        if (m[0] === ":") return `<span class="lbl">${m}</span>`;
        if (/^\d/.test(m)) return `<span class="num">${m}</span>`;
        if (KW.has(m)) return `<span class="kw">${m}</span>`;
        return m;
      });
    }
    function copyBtn(text) {
      const b = el("button", "copy", "Copy");
      b.type = "button";
      b.addEventListener("click", async () => {
        try { await navigator.clipboard.writeText(text); b.textContent = "Copied"; }
        catch (e) { b.textContent = "Select & copy"; }
        setTimeout(() => (b.textContent = "Copy"), 1600);
      });
      return b;
    }
    function render(q) {
      view.innerHTML = "";
      view.append(el("div", "card qlib-head",
        `<span class="eyebrow">${q.code} · ${q.per_account ? "per start account" : "whole graph"}</span>
         <h3 style="margin-top:12px">${esc(q.title)}</h3><p>${esc(q.summary)}</p>`));
      const grid = el("div", "code-grid");
      [["pg", "PostgreSQL · SQL", q.sql], ["neo", "Neo4j · Cypher", q.cypher]].forEach(([c, label, code]) => {
        const card = el("div", "card code-card " + c);
        const top = el("div", "code-top", `<span class="engine-kicker">${label}</span>`);
        top.append(copyBtn(code));
        card.append(top, el("pre", "code", `<code>${highlight(code)}</code>`));
        grid.append(card);
      });
      view.append(grid);
    }
    makeTabs($("#query-tabs"), QUERIES.map((q) => ({ ...q, label: `${q.code} · ${q.title}` })), render);
  })();

  // ---------- 05: methodology ----------
  (function method() {
    const m = D.method;
    const totalMismatch = Object.values(D.runs).reduce((s, r) => s + r.rows.reduce((a, x) => a + x.mismatches, 0), 0);
    const steps = [
      ["Dataset", `IBM AML HI-Small: ${nf(full.transactions)} transactions between ${nf(full.accounts)} accounts. The 100k sample is its first 100,000 rows.`],
      ["Import and validate", `Loaded into both engines and checked against the CSV: counts, IDs, totals, and a ${nf(full.cross_engine_sample)}-transaction field-by-field comparison with ${full.cross_engine_mismatches} mismatches.`],
      ["Start accounts", `${m.random_accounts} random accounts plus the ${m.hub_accounts} accounts with the most outgoing transfers (hubs), identical for both engines.`],
      ["Timing", `${m.warmup_runs} warm-up runs, then ${m.timed_runs_per_account} timed runs per account; ${m.timed_runs_whole_graph_query} runs for the whole-graph Q5. Client-side wall clock including fetching all rows, one connection per engine, localhost.`],
      ["Correctness", `Every timed query's result was compared across engines: ${totalMismatch} mismatches across all three runs.`],
      ["Two Postgres plan modes", "The full dataset ran twice: default plan caching, and plan_cache_mode = force_custom_plan. Nothing else changed."],
      ["Execution plans", "EXPLAIN (ANALYZE, BUFFERS) and PROFILE captured separately at the representative hub, after warm-up runs. Queries, schema and indexes were never changed."],
    ];
    $("#timeline").innerHTML = steps.map(([b, s]) => `<li><b>${esc(b)}</b><span>${esc(s)}</span></li>`).join("");

    const names = { first_100k: "100k", first_500k: "500k", first_1000k: "1M", full: "5.08M" };
    const topo = $("#topo");
    D.dataset.topology.forEach((t) => {
      const r = el("div", "topo-row", `<span class="lab">${names[t.label] || t.label}</span><div class="topo-track"><div class="topo-fill"></div></div><span class="val">${(t.largest_wcc_share * 100).toFixed(1)}%</span>`);
      r.dataset.w = t.largest_wcc_share * 100;
      topo.append(r);
    });
    const t100 = D.dataset.topology.find((t) => t.label === "first_100k");
    $("#topo-note").textContent = `Self-transfers fall from ${(t100.self_transfer_ratio * 100).toFixed(1)}% of rows in the 100k sample to ${(topoFull.self_transfer_ratio * 100).toFixed(1)}% in the full data, and the busiest sender grows from ${nf(t100.max_out_degree)} to ${nf(topoFull.max_out_degree)} distinct receivers.`;

    const hubRows = D.runs["5m_default"].rows.filter((r) => r.group === "hub");
    const spread = hubRows.map((r) => r.p95_ms / r.median_ms);
    const limits = [
      `Five hubs, two of them much bigger than the rest. Hub timings vary widely: p95 is ${fmtX(Math.min(...spread))}–${fmtX(Math.max(...spread))} the median on the full dataset.`,
      "One machine, one client, localhost, Docker Desktop on Windows. Absolute times won't transfer to other hardware; the comparisons are the point.",
      `Neo4j's page cache (${m.neo4j.pagecache}) is smaller than its store. Postgres ran with shared_buffers = ${m.postgres.shared_buffers}.`,
      "The queries were never rewritten. Faster variants found in the plan analysis (hash de-duplication, Q5 variant E) are diagnostics, not benchmark results.",
      "Neo4j Community reports no time per operator, so its plan costs are shown as rows and db hits only.",
      "Q1 was benchmarked but its plans were not captured, so its explanation remains a hypothesis.",
    ];
    $("#limits").innerHTML = limits.map((l) => `<li>${esc(l)}</li>`).join("");

    const setup = [
      ["PostgreSQL", `${m.postgres.version.split(" (")[0]} · shared_buffers ${m.postgres.shared_buffers} · ${m.postgres.mem_limit} limit`],
      ["Neo4j", `${m.neo4j.version.split(" (")[0]} · heap ${m.neo4j.heap} · page cache ${m.neo4j.pagecache}`],
      ["Client", `Python ${m.client.python} · psycopg ${m.client.psycopg} · neo4j driver ${m.client.neo4j_driver}`],
      ["Host", m.client.os],
    ];
    $("#setup").innerHTML = setup.map(([k, v]) => `<div><div class="k">${k}</div><div class="v">${esc(v)}</div></div>`).join("");
  })();

  // ---------- 06: evidence ----------
  (function evidence() {
    const items = [
      ["Overview", "Repository README", "Findings, layout and how to reproduce every step.", "README.md"],
      ["Benchmark", "Full 5M · default plans", "Median, p95 and mean per query; raw timings sit beside it.", "results/full_5m/default_plan/summary.csv"],
      ["Benchmark", "Full 5M · account-specific plans", "Same benchmark with plan_cache_mode = force_custom_plan.", "results/full_5m/custom_plan/summary.csv"],
      ["Benchmark", "100k baseline", "The first benchmark, and why it mostly measures overhead.", "results/baseline_100k/README.md"],
      ["Validation", "Import validation", "Both databases checked against the CSV.", "results/full_5m/import_validation/validation.json"],
      ["Analysis", "Query plan analysis", "Q1 note and the Q2/Q3, Q4 and Q5 reports.", "results/query_plan_analysis/README.md"],
      ["Raw plans", "EXPLAIN and PROFILE output", "Postgres and Neo4j plans, plus diagnostics.", "results/query_plan_analysis/outputs", true],
      ["Experiment", "Neo4j Q4 join hint", "USING JOIN ON b reverses Neo4j's walk on Q4.", "results/query_plan_analysis/neo4j_q4_optimization/README.md"],
      ["Topology", "Graph structure by sample size", "Why 100k rows aren't enough.", "results/topology/topology_report.md"],
      ["Code", "Benchmark harness", "The five SQL/Cypher pairs and the timing loop.", "benchmarks/run_benchmark.py"],
      ["Code", "PostgreSQL & Neo4j imports", "Schemas, indexes and load scripts per dataset.", "postgres", true],
      ["Site", "How this page is built", "Exports the results above into the site's JSON.", "docs/tools/export_site_data.py"],
    ];
    $("#evidence-grid").innerHTML = items.map(([k, h, p, path, dir]) =>
      `<a class="card ev" href="${gh(path, dir)}"><span class="k">${k}</span><h4>${esc(h)}</h4><p>${esc(p)}</p><span class="path">${esc(path)}</span></a>`).join("");
  })();

  // ---------- reveal + animated fills on scroll ----------
  // Render after first layout so the bars grow from zero.
  requestAnimationFrame(() => requestAnimationFrame(renderExplorer));
  const io = new IntersectionObserver((entries) => {
    entries.forEach((e) => {
      if (!e.isIntersecting) return;
      e.target.classList.add("in");
      if (e.target.classList.contains("topo")) {
        e.target.querySelectorAll(".topo-row").forEach((r) => { $(".topo-fill", r).style.width = r.dataset.w + "%"; });
      }
      io.unobserve(e.target);
    });
  }, { threshold: 0.12 });
  document.querySelectorAll(".reveal").forEach((n) => (reduceMotion ? n.classList.add("in") : io.observe(n)));
  if (reduceMotion) document.querySelectorAll(".topo-row").forEach((r) => { $(".topo-fill", r).style.width = r.dataset.w + "%"; });
})();
