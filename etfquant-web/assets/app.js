/* 公共工具：导航、格式化、取数 */
const NAV = [
  ["index.html", "仪表盘"],
  ["symbols.html", "标的池"],
  ["strategies.html", "策略库"],
  ["tournament.html", "锦标赛"],
  ["risk.html", "风险监测"],
  ["valuation.html", "估值与顶底"],
  ["track.html", "回本跟踪"],
  ["reports/follow_pool.html", "跟随策略"],
];

function initNav(page) {
  const nav = document.getElementById("nav");
  if (!nav) return;
  nav.innerHTML = `<span class="brand">📊 ETFOuant 量化研究站</span>` +
    NAV.map(([href, label]) =>
      `<a href="${href}" class="${href === page ? "active" : ""}">${label}</a>`).join("");
}

async function getJSON(url) {
  const bust = (url.includes("?") ? "&" : "?") + "_t=" + Date.now();  // 穿透浏览器缓存
  const r = await fetch(url + bust, { cache: "no-cache" });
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
  llt_trend: "#0e7490", pv_macd: "#a16207", ma55_rev: "#9333ea",
  kell_wedge: "#c2410c", holy_grail: "#1d4ed8", vcp_break: "#065f46", willr_rev: "#4c1d95",
};
function famBadge(family) {
  const c = FAMILY_COLORS[family] || "#6b7280";
  return `<span class="badge" style="background:${c}">${esc(family)}</span>`;
}

/* 池内实际采用的策略（POOL_CHAMPS 按总收益选）与锦标赛冠军（收益/回撤比）口径不同，
   两者不一致时补一个深色小标签，避免页面与实盘配置看起来打架 */
function poolTag(r) {
  if (!r || !r.pool_champ || r.pool_champ === r.winner) return "";
  return ` <span class="badge" style="background:#0f766e" title="池内实际采用（按总收益冠军）">池内 ${esc(r.pool_champ)}</span>`;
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
  llt_trend_a20: "llt_trend", llt_trend_a10: "llt_trend",
  pv_macd: "pv_macd",
  ma55_rev: "ma55_rev", ma55_rev_wide: "ma55_rev",
  kell_wedge: "kell_wedge", holy_grail: "holy_grail",
  vcp_break: "vcp_break", willr_rev: "willr_rev",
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
