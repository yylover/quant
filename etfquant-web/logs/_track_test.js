
const elements = {};
const mkEl = id => ({ id, innerHTML: "", style: {} });
global.document = { getElementById: id => (elements[id] ||= mkEl(id)) };
const fs = require("fs");
global.fetch = async () => ({ ok: true, json: async () => JSON.parse(fs.readFileSync("data/track.json","utf8")) });
/* 公共工具：导航、格式化、取数 */
const NAV = [
  ["index.html", "仪表盘"],
  ["symbols.html", "标的池"],
  ["strategies.html", "策略库"],
  ["tournament.html", "锦标赛"],
  ["risk.html", "风险监测"],
  ["track.html", "回本跟踪"],
];

function initNav(page) {
  const nav = document.getElementById("nav");
  if (!nav) return;
  nav.innerHTML = `<span class="brand">📊 ETFOuant 量化研究站</span>` +
    NAV.map(([href, label]) =>
      `<a href="${href}" class="${href === page ? "active" : ""}">${label}</a>`).join("");
}

async function getJSON(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  return r.json();
}

function pct(x, digits = 1) {
  if (x === null || x === undefined || Number.isNaN(x)) return "—";
  const cls = x > 0 ? "pos" : (x < 0 ? "neg" : "");
  return `<span class="${cls}">${(x * 100).toFixed(digits)}%</span>`;
}
function num(x, digits = 2) {
  if (x === null || x === undefined) return "—";
  return Number(x).toFixed(digits);
}
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

const FAMILY_COLORS = {
  bs_gate: "#dc2626", jq_mom: "#2563eb", redlow: "#16a34a",
  ma_wide: "#7c3aed", dip_trail: "#d97706",
  rsi_rev: "#4d7c0f", squeeze: "#be185d", turtle: "#0891b2", vol_break: "#ea580c",
};
function famBadge(family) {
  const c = FAMILY_COLORS[family] || "#6b7280";
  return `<span class="badge" style="background:${c}">${esc(family)}</span>`;
}

/* 前端计算均线（对齐 ECharts category 轴，前置 null） */
function sma(closes, n) {
  const out = new Array(closes.length).fill(null);
  let sum = 0;
  for (let i = 0; i < closes.length; i++) {
    sum += closes[i];
    if (i >= n) sum -= closes[i - n];
    if (i >= n - 1) out[i] = +(sum / n).toFixed(4);
  }
  return out;
}

function fmtTs(t) { return t ? t.replace("T", " ") : ""; }

/* 策略 key → family 映射（与导出端 FAMILY_OF 一致） */
const FAMILY_OF = {
  bs_gate: "bs_gate", jq_mom: "jq_mom",
  redlow_60_150: "redlow", redlow_40_120: "redlow", redlow_30_120: "redlow",
  ma_wide_40_120: "ma_wide", ma_wide_60_120: "ma_wide", ma_wide_80_150: "ma_wide",
  dip_trail_2_3: "dip_trail", dip_trail_3_4: "dip_trail",
  rsi_rev_14: "rsi_rev", squeeze_20_60: "squeeze",
  turtle_55_20: "turtle", vol_break_60: "vol_break",
};

/* ===== risk_gate 风险状态机公共工具 ===== */
const RISK_COLORS = { 0: "#e5e7eb", 1: "#fbbf24", 2: "#f97316", 3: "#dc2626" };
const RISK_NAMES = { 0: "安全", 1: "警戒", 2: "危险", 3: "重大风险" };
const RISK_EMOJI = { 0: "🟢", 1: "🟡", 2: "🟠", 3: "🔴" };
const BULL_NAMES = { 0: "—", 1: "走强", 2: "重大行情" };

function riskBadge(lv) {
  if (lv === undefined || lv === null) return `<span class="sub">—</span>`;
  const c = RISK_COLORS[lv] || "#6b7280";
  return `<span class="badge" style="background:${c};color:${lv === 0 ? "#1f2937" : "#fff"}">` +
    `${RISK_EMOJI[lv]} ${lv}级 ${RISK_NAMES[lv]}</span>`;
}
function bullBadge(bl) {
  if (bl === undefined || bl === null || bl === 0) return `<span class="sub">—</span>`;
  const c = bl === 2 ? "#16a34a" : "#4ade80";
  return `<span class="badge" style="background:${c};color:#fff">📈 ${BULL_NAMES[bl]}</span>`;
}

/* 把 risk_level 序列折叠成连续区间（按 >=threshold 归组），供 ECharts markArea */
function levelSegments(levels, ts, threshold) {
  const segs = [];
  let start = -1;
  for (let i = 0; i < levels.length; i++) {
    const on = levels[i] >= threshold;
    if (on && start < 0) start = i;
    if (!on && start >= 0) { segs.push([start, i - 1]); start = -1; }
  }
  if (start >= 0) segs.push([start, levels.length - 1]);
  return segs.map(([a, b]) => [{ xAxis: ts[a] }, { xAxis: ts[b] }]);
}

/* bottom_hunter 底部机会徽章 */
const BOTTOM_COLORS = { 1: "#86efac", 2: "#22c55e", 3: "#15803d" };
const BOTTOM_NAMES = { 0: "无信号", 1: "底部观察", 2: "阶段底信号", 3: "大级别底信号" };
const BOTTOM_EMOJI = { 0: "⚪", 1: "🔵", 2: "🟩", 3: "🟢" };

function bottomBadge(lv) {
  if (lv === undefined || lv === null || lv === 0) return `<span class="sub">无信号</span>`;
  const c = BOTTOM_COLORS[lv] || "#6b7280";
  return `<span class="badge" style="background:${c};color:#fff">` +
    `${BOTTOM_EMOJI[lv]} L${lv} ${BOTTOM_NAMES[lv]}</span>`;
}

initNav("track.html");

let T = { rows: [], summary: {} };
function sparkline(pts) {
  if (!pts || pts.length < 2) return "";
  const w = 90, h = 28, min = Math.min(...pts), max = Math.max(...pts), rg = (max - min) || 1;
  const xy = pts.map((v, i) => `${(i / (pts.length - 1) * w).toFixed(1)},${(h - (v - min) / rg * h).toFixed(1)}`);
  const up = pts[pts.length - 1] >= pts[0];
  return `<svg class="spark" width="${w}" height="${h}"><polyline points="${xy.join(" ")}" fill="none" stroke="${up ? "#15803d" : "#dc2626"}" stroke-width="1.5"/></svg>`;
}
function planCell(p) {
  return `<span class="plan-${p.level}">${esc(p.action)}</span><br><small class="sub">${esc(p.detail)}</small>`;
}
function progress(row) {
  // 回本进度：从浮亏到 0 的修复比例（成本已填才有）。展示为"已亏损幅度 vs 需涨幅度"的直观条
  if (row.recover_pct === undefined) return `<span class="sub">待填成本</span>`;
  const need = row.recover_pct;           // 回本需涨（>0）
  const done = -(row.pnl_pct);            // 当前亏损幅度
  const pctDone = need > 0 ? Math.max(0, 1 - done / (done + need)) : 1;  // 已修复比例
  const w = Math.round(Math.min(1, Math.max(0, pctDone)) * 100);
  return `<div class="prog"><i style="width:${w}%"></i></div><small class="sub">${w}%</small>`;
}
function render() {
  const rows = T.rows || [];
  document.getElementById("asOf").textContent = T.summary.as_of || "—";
  const s = T.summary;
  const items = [
    ["持仓标的", `${s.n} 只`, "#0F172A"],
    ["成本已填", `${s.n_cost_filled}/${s.n}`, "#6b7280"],
    ["浮动盈亏", s.pnl_amt === null || s.pnl_amt === undefined ? "待填" : s.pnl_amt.toFixed(0) + " 元", s.pnl_amt > 0 ? "#15803d" : "#dc2626"],
    ["≥L2 机会", `${s.n_l2plus} 只可试探`, "#22c55e"],
    ["risk3 禁接", `${s.n_risk3} 只`, "#dc2626"],
    ["数据日期", (s.as_of || "—").slice(0, 10), "#6b7280"],
  ];
  document.getElementById("sumStats").innerHTML = items.map(([l, v, c]) =>
    `<div class="kpi" style="border-top:3px solid ${c}"><span>${l}</span><b>${v}</b></div>`).join("");
  document.getElementById("tbody").innerHTML = rows.map(r => {
    const bl = r.bottom_level ?? 0, stop = r.bottom_sig_low;
    const dist = stop && r.price ? (stop / r.price - 1) : null;
    return `<tr>
      <td class="l"><a href="symbol.html?code=${r.code}">${esc(r.name)}</a><br><small class="sub">${r.code}</small></td>
      <td>${num(r.price, 3)}<br><small class="sub">${(r.date || "").slice(5, 10)}</small></td>
      <td>${r.cost ? num(r.cost, 3) : `<span class="sub">待填</span>`}</td>
      <td>${r.pnl_pct !== undefined ? pct(r.pnl_pct) + (r.pnl_amt !== undefined ? `<br><small class="sub">${r.pnl_amt.toFixed(0)} 元</small>` : "") : `<span class="sub">待填</span>`}</td>
      <td>${r.recover_pct !== undefined ? pct(r.recover_pct) : `<span class="sub">待填</span>`}</td>
      <td>${progress(r)}</td>
      <td>${riskBadge(r.risk_level ?? 0)}</td>
      <td>${bl >= 1 ? bottomBadge(bl) : `<span class="sub">无信号</span>`}</td>
      <td>${stop ? num(stop, 3) : `<span class="sub">—</span>`}</td>
      <td>${dist !== null ? pct(dist) : `<span class="sub">—</span>`}</td>
      <td>${sparkline(r.spark)}</td>
      <td class="l" style="max-width:260px">${planCell(r.plan)}</td>
    </tr>`;
  }).join("");
}
getJSON("data/track.json").then(d => { T = d; render(); }).catch(e => {
  document.getElementById("tbody").innerHTML = `<tr><td colspan="12">加载失败：${esc(String(e))}</td></tr>`;
});

;setTimeout(() => {
  const tb = document.getElementById("tbody").innerHTML;
  console.log("tbody bytes:", tb.length, "| kpi bytes:", document.getElementById("sumStats").innerHTML.length);
  console.log("rows:", (tb.match(/<tr>/g)||[]).length);
  console.log(tb.slice(0, 400));
}, 100);
