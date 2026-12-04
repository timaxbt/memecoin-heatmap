// Memecoin Heatmap frontend. All numbers come from /api/* (server-side CoinGecko calls).
const $ = s => document.querySelector(s);
const W = ["h1", "h6", "h24"], WL = { h1: "1h", h6: "6h", h24: "24h" };
const params = new URLSearchParams(location.search);
const state = { floor: +(params.get("floor") ?? 10000), perf: params.get("perf") || "perf_liq", sort: { key: "share_h24", dir: -1 }, data: null, open: params.get("n") };

const usd = v => {
  if (v == null || isNaN(v)) return "–";
  const a = Math.abs(v);
  if (a >= 1e9) return "$" + (v / 1e9).toFixed(2) + "B";
  if (a >= 1e6) return "$" + (v / 1e6).toFixed(2) + "M";
  if (a >= 1e3) return "$" + (v / 1e3).toFixed(1) + "K";
  if (a >= 1) return "$" + v.toFixed(0);
  if (a === 0) return "$0";
  return a < 0.01 ? "<$0.01" : "$" + v.toFixed(2);
};
const price = v => v == null ? "–" : v >= 1 ? "$" + v.toFixed(3) : v >= 0.001 ? "$" + v.toFixed(5) : "$" + v.toPrecision(3);
const r1 = (v, d) => { const x = +v.toFixed(d); return Object.is(x, -0) ? 0 : x; };
const pct = (v, d = 1) => v == null || isNaN(v) ? "–" : (r1(v, d) > 0 ? "+" : "") + r1(v, d).toFixed(d) + "%";
const pp = v => v == null ? "–" : (r1(v, 1) > 0 ? "+" : "") + r1(v, 1).toFixed(1) + "pp";
const cls = v => v == null ? "" : r1(v, 1) > 0 ? "up" : r1(v, 1) < 0 ? "down" : "";
const age = h => h == null ? "–" : h < 1 ? Math.round(h * 60) + "m" : h < 48 ? Math.round(h) + "h" : Math.round(h / 24) + "d";
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const utc = iso => iso ? iso.replace("T", " ").replace(/:\d\dZ$/, "") + " UTC" : "";

// ---------------------------------------------------------------- colours
const CAP = { h1: 8, h6: 15, h24: 30 };
function divColor(v, cap) {
  if (v == null) return "background:#17141d;color:#665e73";
  const a = 0.14 + 0.72 * Math.min(Math.abs(v) / cap, 1);
  return v >= 0 ? `background:rgba(62,224,143,${a.toFixed(2)});color:${a > .5 ? "#04170d" : "#d8fbe8"}`
                : `background:rgba(255,77,109,${a.toFixed(2)});color:${a > .5 ? "#1d0309" : "#ffe1e7"}`;
}
function seqColor(v, max, rgb, dark) {
  if (v == null || !max) return "background:#17141d;color:#665e73";
  const t = v <= 0 ? 0 : Math.min(Math.log10(1 + v) / Math.log10(1 + max), 1);
  const a = 0.08 + 0.8 * Math.pow(t, 2.2);
  return `background:rgba(${rgb},${a.toFixed(2)});color:${a > .5 ? dark : "#efeaf6"}`;
}
function linColor(v, max, rgb, dark) {
  if (v == null || !max) return "background:#17141d;color:#665e73";
  const a = 0.08 + 0.8 * Math.min(Math.max(v, 0) / max, 1);
  return `background:rgba(${rgb},${a.toFixed(2)});color:${a > .5 ? dark : "#efeaf6"}`;
}
function rotColor(v) {
  if (v == null) return "background:#17141d;color:#665e73";
  const a = 0.12 + 0.75 * Math.min(Math.abs(v) / 6, 1);
  return v >= 0 ? `background:rgba(167,139,250,${a.toFixed(2)});color:${a > .5 ? "#120a26" : "#ece6ff"}`
                : `background:rgba(120,110,135,${(a * .55).toFixed(2)});color:#a69db3`;
}

// ---------------------------------------------------------------- columns
const COLS = [
  { grp: "Price change", key: w => "perf_" + w, get: (r, w) => r[w][state.perf], fmt: v => pct(v), col: (v, w) => divColor(v, CAP[w]) },
  { grp: "DEX volume", key: w => "vol_" + w, get: (r, w) => r[w].volume, fmt: usd, col: (v, w, mx) => seqColor(v, mx, "255,159,67", "#211102") },
  { grp: "Flow share", key: w => "share_" + w, get: (r, w) => r[w].share, fmt: v => v == null ? "–" : v.toFixed(1) + "%", col: (v, w, mx) => linColor(v, mx, "167,139,250", "#120a26") },
];
function sortVal(r, key) {
  if (key === "name") return r.label;
  const [k, w] = key.split("_");
  if (k === "perf") return r[w][state.perf];
  if (k === "vol") return r[w].volume;
  if (k === "share") return r[w].share;
  if (k === "rot") return r.rotation_h1_pp;
  if (k === "buy") return r[w].buy_share;
  if (k === "empty") return r.near_empty_share;
}

function renderHeat() {
  const d = state.data, rows = [...d.rows];
  const { key, dir } = state.sort;
  rows.sort((a, b) => {
    const x = sortVal(a, key), y = sortVal(b, key);
    if (typeof x === "string") return dir * x.localeCompare(y);
    return dir * ((x ?? -1e18) - (y ?? -1e18));
  });
  const th = (k, label) => `<th data-k="${k}" class="${state.sort.key === k ? "sorted" : ""}">${label}${state.sort.key === k ? (dir < 0 ? " ↓" : " ↑") : ""}</th>`;
  $("#heat thead").innerHTML =
    `<tr><th class="grp left">Narrative</th><th class="sep"></th>${COLS.map(c => `<th class="grp" colspan="3">${c.grp}${c.grp === "Price change" ? (state.perf === "perf_liq" ? " · liq-weighted" : " · median") : ""}</th><th class="sep"></th>`).join("")}<th class="grp">Rotation</th><th class="grp" colspan="2">Buy share</th><th class="sep"></th><th class="grp">Near-empty</th></tr>` +
    `<tr>${th("name", "").replace("<th", '<th class="left"')}<th class="sep"></th>${COLS.map(c => W.map(w => th(c.key(w), WL[w])).join("") + '<th class="sep"></th>').join("")}${th("rot_h1", "1h vs 24h")}${th("buy_h1", "1h")}${th("buy_h24", "24h")}<th class="sep"></th>${th("empty_h24", "24h vol")}</tr>`;
  const maxes = {};
  COLS.forEach(c => W.forEach(w => { maxes[c.key(w)] = Math.max(...rows.map(r => c.get(r, w) ?? 0)); }));
  const emptyMax = 100;
  $("#heat tbody").innerHTML = rows.map(r => {
    const lead = r.leader ? `${r.leader.image ? `<img src="${esc(r.leader.image)}" alt="" loading="lazy">` : ""}<span class="lead">${esc(r.leader.symbol)}</span>` : "";
    const cells = COLS.map(c => W.map(w => { const v = c.get(r, w); return `<td class="cell"><div style="${c.col(v, w, maxes[c.key(w)])}">${c.fmt(v)}</div></td>`; }).join("") + '<td class="sep"></td>').join("");
    return `<tr data-id="${r.id}" class="${state.open === r.id ? "sel" : ""}"><td class="name"><div class="g">${esc(r.group)} · ${r.tokens} tokens</div><div class="n">${esc(r.label)}${lead}</div></td><td class="sep"></td>${cells}` +
      `<td class="cell"><div style="${rotColor(r.rotation_h1_pp)}">${pp(r.rotation_h1_pp)}</div></td>` +
      ["h1", "h24"].map(w => `<td class="cell"><div style="${divColor(r[w].buy_share == null ? null : r[w].buy_share - 50, 12)}">${r[w].buy_share == null ? "–" : r[w].buy_share.toFixed(0) + "%"}</div></td>`).join("") +
      `<td class="sep"></td><td class="cell"><div style="${linColor(r.near_empty_share, emptyMax, "255,77,109", "#1d0309")}">${r.near_empty_share == null ? "–" : r.near_empty_share.toFixed(0) + "%"}</div></td></tr>`;
  }).join("");
  document.querySelectorAll("#heat th[data-k]").forEach(h => h.onclick = () => {
    const k = h.dataset.k; state.sort = { key: k, dir: state.sort.key === k ? -state.sort.dir : (k === "name" ? 1 : -1) }; renderHeat();
  });
  document.querySelectorAll("#heat tbody tr").forEach(tr => tr.onclick = () => openDrill(tr.dataset.id, true));
}

function renderKpis() {
  const d = state.data, rows = d.rows, t = d.totals;
  const live = rows.filter(r => r.tokens >= 3);
  const byRot = [...rows].filter(r => r.rotation_h1_pp != null).sort((a, b) => b.rotation_h1_pp - a.rotation_h1_pp);
  const byPerf = [...live].filter(r => r.h24[state.perf] != null).sort((a, b) => b.h24[state.perf] - a.h24[state.perf]);
  const inn = byRot[0], out = byRot[byRot.length - 1], best = byPerf[0], worst = byPerf[byPerf.length - 1];
  const sm = d.solana_meme_category;
  $("#kpis").innerHTML = `
    <div class="kpi"><div class="k">Tracked meme DEX volume · 24h</div><div class="v">${usd(t.volume.h24)}</div><div class="s">${usd(t.volume.h1)} in the last hour · ${t.pools} pools · ${t.tokens} tokens above the floor</div></div>
    <div class="kpi"><div class="k">Rotating in · 1h</div><div class="v up">${inn ? esc(inn.label) : "–"}</div><div class="s">${inn ? `${inn.h1.share.toFixed(1)}% of 1h flow vs ${inn.h24.share.toFixed(1)}% of 24h (${pp(inn.rotation_h1_pp)})` : ""}</div></div>
    <div class="kpi"><div class="k">Rotating out · 1h</div><div class="v down">${out ? esc(out.label) : "–"}</div><div class="s">${out ? `${out.h1.share.toFixed(1)}% of 1h flow vs ${out.h24.share.toFixed(1)}% of 24h (${pp(out.rotation_h1_pp)})` : ""}</div></div>
    <div class="kpi"><div class="k">Strongest · 24h price</div><div class="v ${cls(best?.h24[state.perf])}">${best ? esc(best.label) + " " + pct(best.h24[state.perf]) : "–"}</div><div class="s">${worst ? `Weakest: ${esc(worst.label)} ${pct(worst.h24[state.perf])}` : ""} · ${state.perf === "perf_liq" ? "liquidity-weighted" : "median token"}</div></div>
    <div class="kpi"><div class="k">CoinGecko "Solana Meme" category</div><div class="v">${sm ? usd(sm.market_cap) : "–"}</div><div class="s">${sm ? `Market cap, <span class="${cls(sm.market_cap_change_24h)}">${pct(sm.market_cap_change_24h)}</span> in 24h · ${usd(sm.volume_24h)} 24h volume (all venues)` : "category not returned"}</div></div>`;
}

function renderBars() {
  const rows = [...state.data.rows].filter(r => r.rotation_h1_pp != null).sort((a, b) => b.rotation_h1_pp - a.rotation_h1_pp);
  const mx = Math.max(1, ...rows.map(r => Math.abs(r.rotation_h1_pp)));
  $("#rot").innerHTML = `<div class="bars">${rows.map(r => {
    const w = Math.abs(r.rotation_h1_pp) / mx * 50, pos = r.rotation_h1_pp >= 0;
    const c = cls(r.rotation_h1_pp);
    return `<div class="row"><div class="lbl">${esc(r.label)}</div><div class="track"><div class="mid"></div><div class="bar" style="${pos ? `left:50%;width:${w}%;background:linear-gradient(90deg,rgba(167,139,250,.5),#a78bfa)` : `right:50%;width:${w}%;background:linear-gradient(270deg,rgba(255,77,109,.35),rgba(255,77,109,.85))`}"></div></div><div class="val ${c}">${pp(r.rotation_h1_pp)}</div></div>`;
  }).join("")}</div>`;
  const er = [...state.data.rows].filter(r => r.raw_volume_h24 > 0).sort((a, b) => (b.near_empty_share ?? 0) - (a.near_empty_share ?? 0));
  $("#empty").innerHTML = `<div class="bars">${er.map(r => `<div class="row"><div class="lbl">${esc(r.label)}</div><div class="track"><div class="bar" style="left:0;width:${(r.near_empty_share ?? 0).toFixed(1)}%;background:linear-gradient(90deg,rgba(255,77,109,.35),#ff4d6d)"></div></div><div class="val">${(r.near_empty_share ?? 0).toFixed(0)}% <span class="muted">of ${usd(r.raw_volume_h24)}</span></div></div>`).join("")}</div>`;
  document.querySelectorAll("#empty .val").forEach(v => v.style.minWidth = "120px");
  $("#empty .bars") && document.querySelectorAll("#empty .row").forEach(r => r.style.gridTemplateColumns = "150px 1fr 130px");
}

async function openDrill(id, scroll) {
  state.open = id; syncUrl();
  document.querySelectorAll("#heat tbody tr").forEach(tr => tr.classList.toggle("sel", tr.dataset.id === id));
  const p = $("#drill"); p.classList.remove("hidden");
  $("#d-title").textContent = "Loading…"; $("#d-tokens").innerHTML = $("#d-pools").innerHTML = $("#d-empty").innerHTML = "";
  if (scroll) p.scrollIntoView({ behavior: "smooth", block: "start" });
  const r = await fetch(`/api/narrative/${id}?floor=${state.floor}`); const d = await r.json();
  if (!r.ok) { $("#d-title").textContent = d.message || "Error"; return; }
  const m = d.metrics, row = state.data.rows.find(x => x.id === id), cgc = row?.cg_category;
  $("#d-group").textContent = d.narrative.group + " narrative";
  $("#d-title").textContent = d.narrative.label;
  $("#d-sub").textContent = `${m.tokens} tokens across ${m.pools_qualified} pools above the floor (${m.pools_tracked} Solana pools tracked) · snapshot ${utc(d.as_of)}`;
  const st = (k, v, c = "") => `<div class="st"><div class="k">${k}</div><div class="v ${c}">${v}</div></div>`;
  $("#d-stats").innerHTML = st("Price 1h", pct(m.h1[state.perf]), cls(m.h1[state.perf])) + st("Price 24h", pct(m.h24[state.perf]), cls(m.h24[state.perf])) +
    st("Volume 24h", usd(m.h24.volume)) + st("Liquidity", usd(m.liquidity_usd)) + st("Buy share 24h", m.h24.buy_share == null ? "–" : m.h24.buy_share.toFixed(0) + "%") +
    st(cgc ? "CG category · all chains" : "CG category", cgc ? `<span class="${cls(cgc.market_cap_change_24h)}">${pct(cgc.market_cap_change_24h)}</span> <span class="muted" style="font-size:13px">${usd(cgc.market_cap)}</span>` : "n/a");
  $("#d-cats").innerHTML = Object.entries(d.categories).map(([c, v]) => `<span class="chip"><b>${esc(c)}</b> · ${v ? `${v.solana_pools} of ${v.pools_seen_all_chains} top pools on Solana` : "no data"}</span>`).join("") +
    (d.narrative.exclude ? `<span class="chip">excludes pools already in: ${d.narrative.exclude.map(esc).join(", ")}</span>` : "") +
    (cgc ? `<span class="chip">CoinGecko category: <b>${esc(cgc.name)}</b></span>` : "");
  const tokImg = (img) => img ? `<img src="${esc(img)}" alt="" loading="lazy">` : `<img alt="">`;
  $("#d-tokens").innerHTML = `<tr><th>Token</th><th>Price</th><th>1h</th><th>6h</th><th>24h</th><th>Vol 1h</th><th>Vol 24h</th><th>Liquidity</th><th>FDV</th><th>Pools</th><th>Links</th></tr>` +
    (d.tokens.length ? d.tokens.slice(0, 12).map(t => `<tr><td class="t">${tokImg(t.image)}${esc(t.symbol)} <span class="muted">${esc((t.name || "").slice(0, 26))}</span></td><td>${price(t.price_usd)}</td>${W.map(w => `<td class="${cls(t.change[w])}">${pct(t.change[w])}</td>`).join("")}<td>${usd(t.volume.h1)}</td><td>${usd(t.volume.h24)}</td><td>${usd(t.liquidity_usd)}</td><td>${usd(t.fdv_usd)}</td><td>${t.pools}</td><td><a href="https://www.geckoterminal.com/solana/pools/${t.top_pool}" target="_blank" rel="noopener">GT</a>${t.coingecko_coin_id ? ` · <a href="https://www.coingecko.com/en/coins/${esc(t.coingecko_coin_id)}" target="_blank" rel="noopener">CG</a>` : ""}</td></tr>`).join("") : `<tr><td colspan="11" class="muted">No tokens above this floor.</td></tr>`);
  const flags = p => p.flags.map(f => `<span class="flag ${f.replace(/[^a-z]+/g, "-")}">${f}</span>`).join("");
  $("#d-pools").innerHTML = `<tr><th>Pool</th><th>DEX</th><th>Reserve</th><th>1h</th><th>24h</th><th>Vol 1h</th><th>Vol 6h</th><th>Vol 24h</th><th>Buys / sells 24h</th><th>Age</th><th>Flags</th></tr>` +
    d.pools.slice(0, 10).map(p => `<tr><td class="t">${tokImg(p.image)}<a href="https://www.geckoterminal.com/solana/pools/${p.address}" target="_blank" rel="noopener">${esc(p.name)}</a></td><td>${esc(p.dex)}</td><td>${usd(p.reserve_usd)}</td><td class="${cls(p.change.h1)}">${pct(p.change.h1)}</td><td class="${cls(p.change.h24)}">${pct(p.change.h24)}</td><td>${usd(p.volume.h1)}</td><td>${usd(p.volume.h6)}</td><td>${usd(p.volume.h24)}</td><td>${(p.buys.h24 ?? 0).toLocaleString()} / ${(p.sells.h24 ?? 0).toLocaleString()}</td><td>${age(p.age_h)}</td><td>${flags(p)}</td></tr>`).join("");
  $("#d-empty").innerHTML = `<tr><th>Pool</th><th>DEX</th><th>Reserve</th><th>FDV</th><th>Reported vol 24h</th><th>Vol 1h</th><th>Txns 24h</th><th>Age</th><th>Why left out</th></tr>` +
    (d.near_empty.length ? d.near_empty.slice(0, 8).map(p => `<tr><td class="t">${tokImg(p.image)}<a href="https://www.geckoterminal.com/solana/pools/${p.address}" target="_blank" rel="noopener">${esc(p.name)}</a></td><td>${esc(p.dex)}</td><td>${usd(p.reserve_usd)}</td><td>${usd(p.fdv_usd)}</td><td>${usd(p.volume.h24)}</td><td>${usd(p.volume.h1)}</td><td>${((p.buys.h24 ?? 0) + (p.sells.h24 ?? 0)).toLocaleString()}</td><td>${age(p.age_h)}</td><td>${flags(p)}</td></tr>`).join("") : `<tr><td colspan="9" class="muted">None in this narrative's tracked pools.</td></tr>`);
}

function syncUrl() {
  const q = new URLSearchParams(); if (state.floor !== 10000) q.set("floor", state.floor); if (state.perf !== "perf_liq") q.set("perf", state.perf); if (state.open) q.set("n", state.open);
  history.replaceState(null, "", location.pathname + (q.toString() ? "?" + q : ""));
}

async function load() {
  try {
    const r = await fetch(`/api/heatmap?floor=${state.floor}`); const d = await r.json();
    if (!r.ok) { $("#heat tbody").innerHTML = `<tr><td colspan="20" class="err">${esc(d.message || "Something went wrong")}</td></tr>`; $("#asof").textContent = "no data"; return; }
    state.data = d;
    $("#asof").textContent = "snapshot " + utc(d.as_of);
    const f = state.floor;
    $("#floor-note").textContent = f > 0 ? `Pools with less than ${usd(f)} reserve are left out of the price, volume and flow numbers. Their 24h volume still shows in the near-empty column.` : "No liquidity floor: every tracked pool counts, including near-empty ones. Expect noisy numbers.";
    renderKpis(); renderHeat(); renderBars();
    if (state.open) openDrill(state.open, false);
  } catch (e) { $("#heat tbody").innerHTML = `<tr><td colspan="20" class="err">Could not reach the API.</td></tr>`; }
}

document.querySelectorAll("#floor button").forEach(b => { b.classList.toggle("on", +b.dataset.v === state.floor); b.onclick = () => { state.floor = +b.dataset.v; document.querySelectorAll("#floor button").forEach(x => x.classList.toggle("on", x === b)); syncUrl(); load(); }; });
document.querySelectorAll("#perf button").forEach(b => { b.classList.toggle("on", b.dataset.v === state.perf); b.onclick = () => { state.perf = b.dataset.v; document.querySelectorAll("#perf button").forEach(x => x.classList.toggle("on", x === b)); syncUrl(); if (state.data) { renderKpis(); renderHeat(); if (state.open) openDrill(state.open, false); } }; });
$("#refresh").onclick = load;
$("#d-close").onclick = () => { $("#drill").classList.add("hidden"); state.open = null; syncUrl(); document.querySelectorAll("#heat tbody tr").forEach(tr => tr.classList.remove("sel")); };
load();
