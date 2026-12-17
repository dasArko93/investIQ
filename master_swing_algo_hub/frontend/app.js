/* Master Swing Algo Hub — Frontend Controller */

const state = {
  regime: null,
  vixThreshold: 20.0,
  watchlist: [],
  filter: 'all',
  selectedSymbol: null,
  selectedStockData: null,
  overlays: { sma5: false, ema20: true, ema50: true, sma200: true, entry: true, sl: true, target: true },
  slMode: 'manual',
  scores: [0, 0, 0, 0, 0],
  checklist: Array(9).fill(false),
  journalStats: { open_rupee_risk: 0, open_sector_counts: {} },
  charts: { price: null, pctChg: null, drawdown: null, breakeven: null },
};

const SCORER_CRITERIA = [
  { title: '1. Trend Alignment', desc: 'Daily & Weekly charts in clear higher-high/higher-low uptrend' },
  { title: '2. Price Structure', desc: 'Clean S&R zone, tight consolidation, or classical pattern' },
  { title: '3. Volume Confirmation', desc: 'Breakout/bounce volume > 1.5x–2x 20-day average' },
  { title: '4. Sector Relative Strength', desc: 'Sector index leading Nifty 50 (Top 3 performing sectors)' },
  { title: '5. Risk-to-Reward Ratio', desc: 'Distance to logical resistance >= 2x distance to SL (1:2+)' },
];

const CHECKLIST_ITEMS = [
  '1. Trend Check: Price above slope-up 50 EMA on Daily chart',
  '2. Impulse & Retracement: Surged >30% from 3M low, pullback <20–25%',
  '3. Liquidity Check: Daily turnover > ₹10 Cr & price > ₹100 (No ASM/T2T)',
  '4. Chart Pattern / Zone: Clean S&R zone, pullback, or breakout trigger',
  '5. Volume Confirmation: Breakout/bounce volume > 1.5x 20D avg volume',
  '6. Exact Stop-Loss Defined: Structural chart SL marked prior to order',
  '7. Position Sized to Risk: Share qty sized so max loss = 1%–2% capital',
  '8. Reward-to-Risk Ratio: Target distance >= 2x SL distance (RRR >= 1:2)',
  '9. Event Calendar Check: No earnings results or major RBI policy traps',
];

const STRATEGY_DEFS = [
  {
    id: 'trend_pullback',
    name: '1. Trend Pullback (RSI Mean Reversion)',
    rules: 'Close > 200 SMA AND (RSI(2) < 10 OR RSI(3) < 15). Exit: Close > 5 SMA or RSI(2) > 70. Stop: 2 × ATR(14) (10-bar time stop).',
    code: `signal = (df['Close'] > df['SMA200']) & ((df['RSI2'] < 10) | (df['RSI3'] < 15))\nstop_loss = entry - 2.0 * df['ATR14']\nexit_rule = (df['Close'] > df['SMA5']) | (df['RSI2'] > 70)`,
  },
  {
    id: 'donchian_breakout',
    name: '2. Donchian / Volatility Breakout',
    rules: 'Close > prior 20-day highest high AND Volume > 1.5 × 20-day avg volume AND ADX(14) > 20. Exit: Close < 10-day lowest low. Stop: 2 × ATR(14).',
    code: `signal = (df['Close'] > df['HIGH20_PRIOR']) & (df['Volume'] > 1.5 * df['AVG_VOL20']) & (df['ADX14'] > 20)\nstop_loss = entry - 2.0 * df['ATR14']\nexit_rule = df['Close'] < df['LOW10_PRIOR']`,
  },
  {
    id: 'bb_squeeze',
    name: '3. Bollinger Squeeze Expansion',
    rules: 'BB Width(20, 2) in bottom 20th percentile of past 120 bars (within last 5 bars) AND Close > Upper BB with Volume > 1.5 × 20D avg. Exit: Close < 20 SMA. Stop: Entry − 1.5 × ATR(14).',
    code: `squeeze = (df['BB_WIDTH_PCTILE'].rolling(5).min() <= 20)\nsignal = squeeze & (df['Close'] > df['BB_UPPER']) & (df['Volume'] > 1.5 * df['AVG_VOL20'])\nstop_loss = entry - 1.5 * df['ATR14']`,
  },
];

// ---------- Utilities ----------
function fmtINR(v, decimals = 2) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return '—';
  return '₹' + Number(v).toLocaleString('en-IN', { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
}

function showToast(msg) {
  const el = document.getElementById('toast');
  document.getElementById('toast-msg').textContent = msg;
  el.classList.remove('opacity-0', 'translate-y-2');
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => {
    el.classList.add('opacity-0', 'translate-y-2');
  }, 2400);
}

function copyText(text, label = 'Copied to clipboard') {
  navigator.clipboard.writeText(text).then(() => showToast(label)).catch(() => showToast('Copy failed'));
}

// ---------- Navigation ----------
function switchTab(tab) {
  document.querySelectorAll('.tab-panel').forEach((p) => p.classList.add('hidden'));
  document.getElementById(`panel-${tab}`).classList.remove('hidden');
  document.querySelectorAll('.tab-btn').forEach((b) => {
    const active = b.dataset.tab === tab;
    b.classList.toggle('border-teal-400', active);
    b.classList.toggle('text-teal-300', active);
    b.classList.toggle('border-transparent', !active);
    b.classList.toggle('text-slate-400', !active);
  });
  if (tab === 'sizer') {
    recalcSizer();
    renderRiskCharts();
  }
}

function switchSubTab(sub) {
  document.querySelectorAll('.sub-panel').forEach((p) => p.classList.add('hidden'));
  document.getElementById(`sub-${sub}`).classList.remove('hidden');
  document.querySelectorAll('.sub-btn').forEach((b) => {
    const active = b.dataset.sub === sub;
    b.className = active
      ? 'sub-btn px-3.5 py-1.5 rounded-xl text-xs font-medium bg-teal-500/15 text-teal-300 border border-teal-500/30'
      : 'sub-btn px-3.5 py-1.5 rounded-xl text-xs font-medium bg-slate-900 text-slate-400 border border-slate-800 hover:text-slate-200';
  });
  if (sub === 'tax') recalcTax();
  if (sub === 'journal') fetchJournal();
}

function toggleRegimePopover() {
  document.getElementById('regime-popover').classList.toggle('hidden');
}

document.addEventListener('click', (e) => {
  const pop = document.getElementById('regime-popover');
  const btn = document.getElementById('regime-pill-btn');
  if (!pop.contains(e.target) && !btn.contains(e.target)) {
    pop.classList.add('hidden');
  }
});

// ---------- Regime Gate ----------
async function fetchRegime(refresh = false) {
  try {
    const res = await fetch(`/api/regime?vix_threshold=${state.vixThreshold}&refresh=${refresh}`);
    if (!res.ok) throw new Error('Regime fetch failed');
    state.regime = await res.json();
    applyRegimeUI();
  } catch (err) {
    console.error(err);
  }
}

function onVixThresholdChange(val) {
  state.vixThreshold = parseFloat(val);
  document.getElementById('vix-thresh-label').textContent = state.vixThreshold.toFixed(1);
  fetchRegime(false);
}

function applyRegimeUI() {
  const r = state.regime;
  if (!r) return;
  const override = document.getElementById('regime-override-toggle').checked;
  const status = override ? 'RISK ON' : r.status;

  document.getElementById('pill-nifty').textContent = r.nifty_close ? r.nifty_close.toLocaleString('en-IN') : '—';
  const chgEl = document.getElementById('pill-nifty-chg');
  if (r.nifty_change_pct !== null && r.nifty_change_pct !== undefined) {
    chgEl.textContent = `${r.nifty_change_pct >= 0 ? '+' : ''}${r.nifty_change_pct}%`;
    chgEl.className = r.nifty_change_pct >= 0 ? 'text-emerald-400' : 'text-rose-400';
  }
  document.getElementById('pill-vix').textContent = r.india_vix !== null ? r.india_vix.toFixed(2) : '—';

  const colorMap = {
    'RISK ON': { dot: 'bg-emerald-400', text: 'text-emerald-400', badge: 'bg-emerald-500/15 text-emerald-300' },
    'CAUTION': { dot: 'bg-amber-400', text: 'text-amber-400', badge: 'bg-amber-500/15 text-amber-300' },
    'RISK OFF': { dot: 'bg-rose-500', text: 'text-rose-400', badge: 'bg-rose-500/15 text-rose-300' },
  };
  const c = colorMap[status] || colorMap['CAUTION'];
  document.getElementById('regime-dot').className = `w-2 h-2 rounded-full shrink-0 ${c.dot}`;
  document.getElementById('pill-status').className = `hidden sm:inline text-[11px] font-medium ${c.text}`;
  document.getElementById('pill-status').textContent = status;

  const badge = document.getElementById('pop-status-badge');
  badge.className = `px-2 py-0.5 rounded-full text-[11px] font-semibold ${c.badge}`;
  badge.textContent = override ? 'RISK ON (OVR)' : status;

  document.getElementById('regime-hint').textContent = override ? 'Manual override active — full sizing.' : r.sizing_hint;
  document.getElementById('pop-nifty-vs-200').textContent =
    r.nifty_close && r.nifty_sma200 ? `${r.nifty_close.toFixed(0)} vs ${r.nifty_sma200.toFixed(0)}` : '—';
  document.getElementById('pop-vix-val').textContent =
    r.india_vix !== null ? `${r.india_vix.toFixed(2)} (Limit ${state.vixThreshold.toFixed(1)})` : '—';

  const note = document.getElementById('sizer-regime-note');
  if (status === 'CAUTION') {
    note.textContent = 'Regime is CAUTION: Consider halving your risk % (e.g., 0.5% instead of 1.0%).';
    note.className = 'text-xs text-amber-400 mt-0.5';
  } else if (status === 'RISK OFF') {
    note.textContent = 'Regime is RISK OFF: New long entries are discouraged until Nifty/VIX stabilize.';
    note.className = 'text-xs text-rose-400 mt-0.5';
  } else {
    note.textContent = '1%–2% fixed-risk position sizing derived from structural stop distance.';
    note.className = 'text-xs text-slate-400 mt-0.5';
  }
}

// ---------- Watchlist & Screening ----------
async function fetchWatchlist(refresh = false) {
  const icon = document.getElementById('refresh-icon');
  icon.classList.add('spin');
  try {
    const res = await fetch(`/api/watchlist?refresh=${refresh}`);
    if (!res.ok) throw new Error('Watchlist fetch failed');
    const data = await res.json();
    state.watchlist = data.stocks || [];

    const ts = data.updated_at ? new Date(data.updated_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '';
    document.getElementById('data-timestamp').textContent = ts ? `EOD · ${ts}` : '';

    const warn = document.getElementById('data-warning-banner');
    if (data.errors && data.errors.length > 0) {
      document.getElementById('data-warning-text').textContent =
        `Yahoo Finance could not load ${data.errors.length} ticker(s): ${data.errors.join(', ')}`;
      warn.classList.remove('hidden');
    } else {
      warn.classList.add('hidden');
    }

    renderWatchlistCards();
    renderStrategiesTab();

    if (state.watchlist.length > 0) {
      const targetSym = state.selectedSymbol && state.watchlist.some((s) => s.symbol === state.selectedSymbol)
        ? state.selectedSymbol
        : state.watchlist[0].symbol;
      await selectStock(targetSym);
    }
  } catch (err) {
    console.error(err);
    document.getElementById('watchlist-cards').innerHTML =
      `<div class="p-4 text-xs text-rose-300 bg-rose-500/10 border border-rose-500/30 rounded-xl">Failed to load watchlist data.</div>`;
  } finally {
    icon.classList.remove('spin');
  }
}

async function refreshAllData() {
  showToast('Refreshing live EOD data…');
  await Promise.all([fetchRegime(true), fetchWatchlist(true)]);
  showToast('Market data updated');
}

function setWatchlistFilter(f) {
  state.filter = f;
  document.querySelectorAll('.wl-filter').forEach((btn) => {
    const active = btn.dataset.filter === f;
    btn.className = active
      ? 'wl-filter px-2.5 py-1 rounded-lg text-xs font-medium bg-teal-500/15 text-teal-300 border border-teal-500/30'
      : 'wl-filter px-2.5 py-1 rounded-lg text-xs font-medium bg-slate-900 text-slate-400 border border-slate-800 hover:text-slate-200';
  });
  renderWatchlistCards();
}

function renderWatchlistCards() {
  const q = (document.getElementById('wl-search').value || '').toLowerCase().trim();
  const container = document.getElementById('watchlist-cards');

  const filtered = state.watchlist.filter((s) => {
    if (state.filter === 'Large Cap' && s.cap_tier !== 'Large Cap') return false;
    if (state.filter === 'Mid Cap' && s.cap_tier !== 'Mid Cap') return false;
    if (state.filter === 'signals' && !s.has_signal) return false;
    if (q && !s.ticker.toLowerCase().includes(q) && !s.name.toLowerCase().includes(q) && !s.sector.toLowerCase().includes(q)) {
      return false;
    }
    return true;
  });

  if (filtered.length === 0) {
    container.innerHTML = `<div class="p-6 text-center text-xs text-slate-500 bg-slate-900/50 border border-slate-800/70 rounded-2xl">No stocks match this filter.</div>`;
    return;
  }

  container.innerHTML = filtered
    .map((s) => {
      const active = s.symbol === state.selectedSymbol;
      const chgPos = s.daily_change_pct >= 0;
      const sigPill = s.has_signal
        ? `<span class="px-1.5 py-0.5 rounded bg-teal-500/15 border border-teal-500/30 text-teal-300 text-[10px] font-medium">${s.signals[0].short}</span>`
        : '';
      return `
        <div onclick="selectStock('${s.symbol}')"
          class="group cursor-pointer p-3 rounded-xl border transition-colors ${
            active ? 'bg-slate-900 border-teal-500/50' : 'bg-slate-900/50 border-slate-800/80 hover:border-slate-700'
          }">
          <div class="flex items-center justify-between gap-2">
            <div class="flex items-center gap-2 min-w-0">
              <span class="font-mono text-xs font-semibold text-white truncate">${s.ticker}</span>
              <span class="px-1.5 py-0.5 rounded bg-slate-800 text-slate-400 text-[10px]">${s.cap_tier === 'Large Cap' ? 'Large' : 'Mid'}</span>
              ${sigPill}
            </div>
            <div class="flex items-center gap-2 shrink-0">
              <span class="font-mono text-xs font-semibold text-slate-100">${fmtINR(s.close)}</span>
              <button type="button" title="Remove ticker" onclick="event.stopPropagation(); removeTicker('${s.symbol}')"
                class="opacity-0 group-hover:opacity-100 text-slate-500 hover:text-rose-400 text-xs transition-opacity">✕</button>
            </div>
          </div>
          <div class="flex items-center justify-between mt-1 text-[11px]">
            <span class="text-slate-500 truncate">${s.sector}</span>
            <span class="font-mono ${chgPos ? 'text-emerald-400' : 'text-rose-400'}">${chgPos ? '+' : ''}${s.daily_change_pct.toFixed(2)}%</span>
          </div>
        </div>`;
    })
    .join('');
}

function toggleAddTickerForm() {
  document.getElementById('add-ticker-form').classList.toggle('hidden');
}

async function submitAddTicker(e) {
  e.preventDefault();
  const symbol = document.getElementById('new-ticker-sym').value.trim();
  const cap_tier = document.getElementById('new-ticker-cap').value;
  const name = document.getElementById('new-ticker-name').value.trim() || null;
  const sector = document.getElementById('new-ticker-sector').value.trim() || 'Equity';

  const res = await fetch('/api/watchlist', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ symbol, name, cap_tier, sector }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    showToast(err.detail || 'Could not add ticker');
    return;
  }
  document.getElementById('new-ticker-sym').value = '';
  document.getElementById('new-ticker-name').value = '';
  document.getElementById('new-ticker-sector').value = '';
  toggleAddTickerForm();
  showToast(`Added ${symbol.toUpperCase()}`);
  await fetchWatchlist(false);
}

async function removeTicker(symbol) {
  const res = await fetch(`/api/watchlist/${encodeURIComponent(symbol)}`, { method: 'DELETE' });
  if (res.ok) {
    showToast(`Removed ${symbol}`);
    if (state.selectedSymbol === symbol) state.selectedSymbol = null;
    await fetchWatchlist(false);
  }
}

// ---------- Stock Detail & Chart.js ----------
async function selectStock(symbol) {
  state.selectedSymbol = symbol;
  renderWatchlistCards();
  try {
    const res = await fetch(`/api/stock/${encodeURIComponent(symbol)}?bars=120`);
    if (!res.ok) throw new Error('Stock chart fetch failed');
    const data = await res.json();
    state.selectedStockData = data;
    renderStockDetail(data);
  } catch (err) {
    console.error(err);
    showToast(`Could not load chart for ${symbol}`);
  }
}

function renderStockDetail(data) {
  const s = data.summary;
  const ind = s.indicators;
  const pf = s.pdf_filters;
  const lvl = s.levels;

  document.getElementById('chart-ticker').textContent = s.ticker;
  document.getElementById('chart-cap-badge').textContent = s.cap_tier;
  document.getElementById('chart-sector').textContent = s.sector;
  document.getElementById('chart-name').textContent = s.name;
  document.getElementById('chart-price').textContent = fmtINR(s.close);
  document.getElementById('chart-date').textContent = `Last Close · ${s.last_date} · ATR(14): ${fmtINR(ind.atr14)}`;

  const chgEl = document.getElementById('chart-chg');
  const pos = s.daily_change_pct >= 0;
  chgEl.textContent = `${pos ? '+' : ''}${s.daily_change_pct.toFixed(2)}%`;
  chgEl.className = `text-xs font-mono font-semibold px-2 py-0.5 rounded-md ${
    pos ? 'bg-emerald-500/15 text-emerald-400' : 'bg-rose-500/15 text-rose-400'
  }`;

  document.getElementById('range-52-low').textContent = fmtINR(ind.low_52w);
  document.getElementById('range-52-high').textContent = fmtINR(ind.high_52w);
  document.getElementById('range-52-pos').textContent = `${ind.pos_52w_pct}% of 52W range`;
  document.getElementById('range-52-bar').style.width = `${Math.max(0, Math.min(100, ind.pos_52w_pct))}%`;

  document.getElementById('lvl-entry').textContent = fmtINR(lvl.entry);
  document.getElementById('lvl-sl').textContent = fmtINR(lvl.stop_loss);
  document.getElementById('lvl-target').textContent = fmtINR(lvl.target);

  const badgeClass = (ok) =>
    ok
      ? 'px-2.5 py-1 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-300'
      : 'px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-800 text-slate-400';

  document.getElementById('pdf-badges').innerHTML = `
    <span class="${badgeClass(pf.impulse_pass)}">Impulse 3M: ${pf.impulse_3m_pct}%</span>
    <span class="${badgeClass(pf.pullback_pass)}">Pullback: -${pf.pullback_pct}%</span>
    <span class="${badgeClass(pf.liquidity_pass)}">Turnover: ₹${ind.avg_turnover_cr} Cr</span>
    ${pf.volume_candle_flag ? '<span class="px-2.5 py-1 rounded-lg bg-violet-500/15 border border-violet-500/30 text-violet-300">Purple Dot Vol</span>' : ''}
  `;

  renderPriceChart(data);
  renderPctChgChart(data);
}

function toggleOverlay(key) {
  state.overlays[key] = !state.overlays[key];
  const btn = document.querySelector(`.ov-pill[data-overlay="${key}"]`);
  btn.classList.toggle('opacity-40', !state.overlays[key]);
  if (state.selectedStockData) renderPriceChart(state.selectedStockData);
}

function renderPriceChart(data) {
  const ctx = document.getElementById('priceChart').getContext('2d');
  if (state.charts.price) state.charts.price.destroy();

  const ser = data.series;
  const lvl = data.summary.levels;
  const n = ser.dates.length;

  const datasets = [
    {
      label: 'Close',
      data: ser.close,
      borderColor: '#f8fafc',
      backgroundColor: 'rgba(20, 184, 166, 0.08)',
      borderWidth: 2,
      pointRadius: 0,
      fill: true,
      tension: 0.15,
    },
  ];

  if (state.overlays.sma5) datasets.push({ label: '5 SMA', data: ser.sma5, borderColor: '#94a3b8', borderWidth: 1.2, pointRadius: 0 });
  if (state.overlays.ema20) datasets.push({ label: '20 EMA', data: ser.ema20, borderColor: '#14b8a6', borderWidth: 1.5, pointRadius: 0 });
  if (state.overlays.ema50) datasets.push({ label: '50 EMA', data: ser.ema50, borderColor: '#f59e0b', borderWidth: 1.5, pointRadius: 0 });
  if (state.overlays.sma200) datasets.push({ label: '200 SMA', data: ser.sma200, borderColor: '#a78bfa', borderWidth: 1.5, borderDash: [4, 4], pointRadius: 0 });
  if (state.overlays.entry) datasets.push({ label: 'Entry', data: Array(n).fill(lvl.entry), borderColor: '#38bdf8', borderWidth: 1.2, borderDash: [6, 4], pointRadius: 0 });
  if (state.overlays.sl) datasets.push({ label: 'Stop-Loss', data: Array(n).fill(lvl.stop_loss), borderColor: '#fb7185', borderWidth: 1.2, borderDash: [6, 4], pointRadius: 0 });
  if (state.overlays.target) datasets.push({ label: 'Target (1:2)', data: Array(n).fill(lvl.target), borderColor: '#34d399', borderWidth: 1.2, borderDash: [6, 4], pointRadius: 0 });

  state.charts.price = new Chart(ctx, {
    type: 'line',
    data: { labels: ser.dates, datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      plugins: { legend: { display: false } },
      scales: {
        x: { grid: { color: 'rgba(30, 41, 59, 0.5)' }, ticks: { color: '#64748b', maxTicksLimit: 8, font: { size: 10 } } },
        y: { position: 'right', grid: { color: 'rgba(30, 41, 59, 0.5)' }, ticks: { color: '#94a3b8', font: { size: 10 } } },
      },
    },
  });
}

function renderPctChgChart(data) {
  const ctx = document.getElementById('pctChgChart').getContext('2d');
  if (state.charts.pctChg) state.charts.pctChg.destroy();
  const vals = data.series.pct_chg;
  state.charts.pctChg = new Chart(ctx, {
    type: 'bar',
    data: {
      labels: data.series.dates,
      datasets: [{
        label: 'Daily %',
        data: vals,
        backgroundColor: vals.map((v) => (v >= 0 ? 'rgba(52, 211, 153, 0.7)' : 'rgba(251, 113, 133, 0.7)')),
        borderRadius: 2,
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { display: false },
        y: { position: 'right', grid: { color: 'rgba(30, 41, 59, 0.4)' }, ticks: { color: '#64748b', font: { size: 10 } } },
      },
    },
  });
}

// ---------- Tab 2: Position Sizer, Heat, Scorer, Checklist ----------
function jumpToSizer() {
  if (state.selectedStockData) {
    const s = state.selectedStockData.summary;
    document.getElementById('sizer-ticker-label').textContent = s.ticker;
    document.getElementById('sz-entry').value = s.levels.entry;
    document.getElementById('sz-sl').value = s.levels.stop_loss;
    document.getElementById('sz-atr-info').textContent = `× ₹${s.indicators.atr14}`;
    if (state.regime && state.regime.status === 'CAUTION' && !document.getElementById('regime-override-toggle').checked) {
      document.getElementById('sz-risk-pct').value = '0.5';
    }
  }
  switchTab('sizer');
}

function setSlMode(mode) {
  state.slMode = mode;
  document.getElementById('sz-sl').classList.toggle('hidden', mode === 'atr');
  document.getElementById('sz-atr-box').classList.toggle('hidden', mode !== 'atr');
  document.getElementById('sl-mode-manual').className = mode === 'manual' ? 'px-1.5 py-0.5 rounded bg-teal-500/20 text-teal-300' : 'px-1.5 py-0.5 rounded bg-slate-800 text-slate-400';
  document.getElementById('sl-mode-atr').className = mode === 'atr' ? 'px-1.5 py-0.5 rounded bg-teal-500/20 text-teal-300' : 'px-1.5 py-0.5 rounded bg-slate-800 text-slate-400';
  recalcSizer();
}

function recalcSizer() {
  const capital = parseFloat(document.getElementById('sz-capital').value) || 0;
  const riskPct = parseFloat(document.getElementById('sz-risk-pct').value) || 0;
  const entry = parseFloat(document.getElementById('sz-entry').value) || 0;
  let sl = parseFloat(document.getElementById('sz-sl').value) || 0;

  if (state.slMode === 'atr') {
    const atr = state.selectedStockData ? state.selectedStockData.summary.indicators.atr14 : entry * 0.02;
    const mult = parseFloat(document.getElementById('sz-atr-mult').value) || 2.0;
    sl = Math.max(0.05, +(entry - mult * atr).toFixed(2));
    document.getElementById('sz-sl').value = sl;
  }

  const maxRisk = capital * (riskPct / 100);
  const riskPerShare = Math.max(entry - sl, 0.01);
  const qty = entry > sl ? Math.floor(maxRisk / riskPerShare) : 0;
  const deployed = qty * entry;
  const deployedPct = capital > 0 ? (deployed / capital) * 100 : 0;
  const target = entry + 2 * riskPerShare;

  document.getElementById('out-qty').textContent = `${qty.toLocaleString('en-IN')} Shares`;
  document.getElementById('out-rrr-target').textContent = `1:2 Target: ${fmtINR(target)}`;
  document.getElementById('out-deployed').textContent = fmtINR(deployed, 0);
  document.getElementById('out-deployed-pct').textContent = `${deployedPct.toFixed(1)}% of account equity`;
  document.getElementById('out-risk').textContent = fmtINR(qty * riskPerShare, 0);
  document.getElementById('out-risk-share').textContent = `${fmtINR(riskPerShare)} risk / share`;

  updateHeatUI(capital);
}

function copyTradeTicket() {
  const ticker = document.getElementById('sizer-ticker-label').textContent || 'STOCK';
  const entry = parseFloat(document.getElementById('sz-entry').value) || 0;
  const sl = parseFloat(document.getElementById('sz-sl').value) || 0;
  const qty = document.getElementById('out-qty').textContent;
  const risk = document.getElementById('out-risk').textContent;
  const target = fmtINR(entry + 2 * Math.max(entry - sl, 0));
  const ticket = `SWING TICKET | ${ticker} | Entry: ${fmtINR(entry)} | SL: ${fmtINR(sl)} | Target (1:2): ${target} | Qty: ${qty} | Max Risk: ${risk}`;
  copyText(ticket, 'Trade ticket copied');
}

function updateHeatUI(capital) {
  const openRisk = state.journalStats.open_rupee_risk || 0;
  const heatPct = capital > 0 ? (openRisk / capital) * 100 : 0;
  const pill = document.getElementById('heat-pill');
  pill.textContent = `Open Heat: ${heatPct.toFixed(1)}%`;
  pill.className = heatPct > 6
    ? 'px-2.5 py-0.5 rounded-full text-[11px] font-mono bg-rose-500/15 text-rose-300'
    : 'px-2.5 py-0.5 rounded-full text-[11px] font-mono bg-emerald-500/15 text-emerald-300';

  const warnings = [];
  if (heatPct > 6) warnings.push(`Portfolio heat (${heatPct.toFixed(1)}%) exceeds the 6% safety threshold.`);
  const secCounts = state.journalStats.open_sector_counts || {};
  Object.entries(secCounts).forEach(([sec, cnt]) => {
    if (cnt > 2) warnings.push(`Sector concentration alert: ${cnt} open positions in ${sec} (max 2 recommended).`);
  });

  const warnEl = document.getElementById('heat-warnings');
  if (warnings.length > 0) {
    warnEl.textContent = warnings.join(' ');
    warnEl.classList.remove('hidden');
  } else {
    warnEl.classList.add('hidden');
  }
}

function renderRiskCharts() {
  if (!state.charts.drawdown) {
    const losses = [5, 10, 15, 20, 25, 30, 40, 50];
    const reqGains = losses.map((l) => +((l / (100 - l)) * 100).toFixed(1));
    state.charts.drawdown = new Chart(document.getElementById('drawdownChart'), {
      type: 'bar',
      data: {
        labels: losses.map((l) => `-${l}%`),
        datasets: [{ label: 'Gain to Breakeven %', data: reqGains, backgroundColor: '#fb7185', borderRadius: 4 }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: {
          x: { ticks: { color: '#94a3b8', font: { size: 10 } }, grid: { display: false } },
          y: { ticks: { color: '#94a3b8', font: { size: 10 } }, grid: { color: 'rgba(30,41,59,0.5)' } },
        },
      },
    });
  }
  if (!state.charts.breakeven) {
    const rrr = [1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0];
    const beWr = rrr.map((r) => +((1 / (1 + r)) * 100).toFixed(1));
    state.charts.breakeven = new Chart(document.getElementById('breakevenChart'), {
      type: 'line',
      data: {
        labels: rrr.map((r) => `1:${r}`),
        datasets: [{ label: 'Breakeven Win Rate %', data: beWr, borderColor: '#14b8a6', backgroundColor: 'rgba(20,184,166,0.12)', fill: true, tension: 0.25 }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { display: false } },
        scales: {
          x: { ticks: { color: '#94a3b8', font: { size: 10 } }, grid: { display: false } },
          y: { ticks: { color: '#94a3b8', font: { size: 10 } }, grid: { color: 'rgba(30,41,59,0.5)' } },
        },
      },
    });
  }
}

function initScorerAndChecklist() {
  const scEl = document.getElementById('scorer-rows');
  scEl.innerHTML = SCORER_CRITERIA.map((c, idx) => `
    <div class="flex flex-wrap items-center justify-between gap-2 bg-slate-950/70 border border-slate-800/80 rounded-xl px-3.5 py-2.5">
      <div>
        <p class="text-xs font-medium text-slate-200">${c.title}</p>
        <p class="text-[11px] text-slate-500">${c.desc}</p>
      </div>
      <div class="flex gap-1">
        ${[0, 1, 2].map((v) => `
          <button type="button" onclick="setScore(${idx}, ${v})" id="sc-${idx}-${v}"
            class="px-2.5 py-1 rounded-lg text-xs font-mono border ${v === 0 ? 'bg-teal-500/15 border-teal-500/40 text-teal-300' : 'bg-slate-900 border-slate-800 text-slate-400'}">${v}</button>
        `).join('')}
      </div>
    </div>`).join('');

  const clEl = document.getElementById('checklist-items');
  clEl.innerHTML = CHECKLIST_ITEMS.map((text, idx) => `
    <label class="flex items-start gap-2.5 p-2.5 rounded-xl bg-slate-950/70 border border-slate-800/80 cursor-pointer hover:border-slate-700 text-xs text-slate-300">
      <input type="checkbox" onchange="toggleCheck(${idx}, this.checked)" class="mt-0.5 accent-teal-500 rounded" />
      <span>${text}</span>
    </label>`).join('');
}

function setScore(idx, val) {
  state.scores[idx] = val;
  [0, 1, 2].forEach((v) => {
    const b = document.getElementById(`sc-${idx}-${v}`);
    b.className = v === val
      ? 'px-2.5 py-1 rounded-lg text-xs font-mono border bg-teal-500/15 border-teal-500/40 text-teal-300'
      : 'px-2.5 py-1 rounded-lg text-xs font-mono border bg-slate-900 border-slate-800 text-slate-400';
  });
  const total = state.scores.reduce((a, b) => a + b, 0);
  const pill = document.getElementById('score-verdict-pill');
  if (total >= 8) {
    pill.textContent = `${total} / 10 — Execute`;
    pill.className = 'px-2.5 py-0.5 rounded-full text-[11px] font-mono bg-emerald-500/15 text-emerald-300';
  } else if (total >= 6) {
    pill.textContent = `${total} / 10 — Watchlist`;
    pill.className = 'px-2.5 py-0.5 rounded-full text-[11px] font-mono bg-amber-500/15 text-amber-300';
  } else {
    pill.textContent = `${total} / 10 — Reject`;
    pill.className = 'px-2.5 py-0.5 rounded-full text-[11px] font-mono bg-rose-500/15 text-rose-300';
  }
}

function toggleCheck(idx, checked) {
  state.checklist[idx] = checked;
  const done = state.checklist.filter(Boolean).length;
  document.getElementById('checklist-count').textContent = `${done} / 9`;
  document.getElementById('checklist-bar').style.width = `${(done / 9) * 100}%`;
}

// ---------- Tab 3A: Strategies ----------
function renderStrategiesTab() {
  const container = document.getElementById('strategy-cards');
  container.innerHTML = STRATEGY_DEFS.map((st) => {
    const matches = state.watchlist.filter((s) => s.signals.some((sig) => sig.id === st.id));
    const chips = matches.length
      ? matches.map((m) => `
          <button type="button" onclick="openStockFromStrategy('${m.symbol}')"
            class="px-2.5 py-1 rounded-lg bg-teal-500/15 border border-teal-500/30 text-teal-300 text-xs font-mono hover:bg-teal-500/25">
            ${m.ticker} (${fmtINR(m.close)})
          </button>`).join('')
      : `<span class="text-xs text-slate-500">No watchlist stocks currently triggering this signal.</span>`;

    return `
      <div class="bg-slate-900/80 border border-slate-800/90 rounded-2xl p-5 space-y-3">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h3 class="text-sm font-semibold text-white">${st.name}</h3>
          <button type="button" onclick="copyText(${JSON.stringify(st.code)}, 'Python rule copied')"
            class="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-[11px] text-slate-300">Copy Python Rule</button>
        </div>
        <p class="text-xs text-slate-400">${st.rules}</p>
        <div class="flex flex-wrap items-center gap-2 pt-1">${chips}</div>
        <pre class="bg-slate-950 border border-slate-800/80 rounded-xl p-3 text-[11px] font-mono text-slate-300 overflow-x-auto">${st.code}</pre>
      </div>`;
  }).join('');
}

function openStockFromStrategy(symbol) {
  switchTab('watchlist');
  selectStock(symbol);
}

// ---------- Tab 3B: Tax & Friction ----------
function recalcTax() {
  const buy = parseFloat(document.getElementById('tx-buy').value) || 0;
  const sell = parseFloat(document.getElementById('tx-sell').value) || 0;
  const qty = parseInt(document.getElementById('tx-qty').value, 10) || 0;
  const fees = parseFloat(document.getElementById('tx-fees').value) || 0;

  const buyVal = buy * qty;
  const sellVal = sell * qty;
  const gross = sellVal - buyVal;
  const stt = 0.001 * buyVal + 0.001 * sellVal;
  const stamp = 0.00015 * buyVal;
  const gst = 0.18 * fees;
  const totalCharges = stt + stamp + fees + gst;
  const preTaxNet = gross - totalCharges;
  const stcg = preTaxNet > 0 ? preTaxNet * 0.20 * 1.04 : 0; // 20% + 4% cess
  const postTax = preTaxNet - stcg;

  document.getElementById('tax-output').innerHTML = [
    ['Gross P&L', fmtINR(gross), gross >= 0 ? 'text-white' : 'text-rose-400'],
    ['STT + Stamp + GST', fmtINR(totalCharges), 'text-amber-300'],
    ['Pre-Tax Net', fmtINR(preTaxNet), preTaxNet >= 0 ? 'text-slate-100' : 'text-rose-400'],
    ['STCG (20.8%)', fmtINR(stcg), 'text-rose-300'],
    ['Post-Tax Net P&L', fmtINR(postTax), postTax >= 0 ? 'text-emerald-400' : 'text-rose-400'],
  ].map(([k, v, cls]) => `
    <div class="bg-slate-950/70 border border-slate-800/80 rounded-xl p-3">
      <span class="text-[11px] text-slate-500">${k}</span>
      <p class="text-sm font-bold font-mono ${cls} mt-0.5">${v}</p>
    </div>`).join('');
}

// ---------- Tab 3C: Trade Journal (SQLite) ----------
async function fetchJournal() {
  try {
    const res = await fetch('/api/journal');
    if (!res.ok) return;
    const data = await res.json();
    state.journalStats = data.stats || { open_rupee_risk: 0, open_sector_counts: {} };

    const st = state.journalStats;
    const capital = parseFloat(document.getElementById('sz-capital').value) || 200000;
    const heatPct = capital > 0 ? (st.open_rupee_risk / capital) * 100 : 0;

    document.getElementById('j-stat-wr').textContent = `${st.win_rate_pct}%`;
    document.getElementById('j-stat-avgr').textContent = `${st.avg_r}R`;
    const pnlEl = document.getElementById('j-stat-pnl');
    pnlEl.textContent = fmtINR(st.total_net_pnl, 0);
    pnlEl.className = `text-lg font-bold font-mono mt-0.5 ${st.total_net_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}`;
    document.getElementById('j-stat-heat').textContent = `${fmtINR(st.open_rupee_risk, 0)} (${heatPct.toFixed(1)}%)`;

    updateHeatUI(capital);

    const tbody = document.getElementById('journal-tbody');
    if (!data.trades || data.trades.length === 0) {
      tbody.innerHTML = `<tr><td colspan="8" class="py-6 text-center text-slate-500">No trades logged yet.</td></tr>`;
      return;
    }

    tbody.innerHTML = data.trades.map((t) => {
      const isClosed = t.status === 'Closed';
      const pnlText = isClosed && t.net_pnl !== null
        ? `<span class="font-mono ${t.net_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}">${fmtINR(t.net_pnl, 0)} (${t.r_multiple}R)</span>`
        : '<span class="text-slate-500">—</span>';
      return `
        <tr class="hover:bg-slate-800/30">
          <td class="py-2.5 px-3 font-mono text-slate-400">${t.trade_date}</td>
          <td class="py-2.5 px-3 font-mono font-semibold text-white">${t.symbol}</td>
          <td class="py-2.5 px-3 text-slate-300">${t.setup}</td>
          <td class="py-2.5 px-3 font-mono text-slate-300">${t.entry_price} / ${t.stop_loss} / ${t.target_price}</td>
          <td class="py-2.5 px-3 font-mono text-slate-300">${t.quantity} · ${fmtINR(t.rupee_risk, 0)}</td>
          <td class="py-2.5 px-3">${t.exit_price ? `<span class="font-mono text-slate-400 mr-1">${t.exit_price}</span>` : ''}${pnlText}</td>
          <td class="py-2.5 px-3">
            <button type="button" onclick="toggleTradeStatus(${t.id}, '${t.status}', ${t.entry_price})"
              class="px-2 py-0.5 rounded-md text-[11px] font-medium ${isClosed ? 'bg-slate-800 text-slate-300' : 'bg-teal-500/15 text-teal-300 border border-teal-500/30'}">
              ${t.status}
            </button>
          </td>
          <td class="py-2.5 px-3 text-right">
            <button type="button" onclick="deleteTrade(${t.id})" class="text-slate-500 hover:text-rose-400 text-xs">Delete</button>
          </td>
        </tr>`;
    }).join('');
  } catch (err) {
    console.error(err);
  }
}

function openJournalModal() {
  document.getElementById('jm-date').value = new Date().toISOString().slice(0, 10);
  if (state.selectedStockData) {
    const s = state.selectedStockData.summary;
    document.getElementById('jm-symbol').value = s.ticker;
    document.getElementById('jm-sector').value = s.sector;
    document.getElementById('jm-setup').value = s.has_signal ? s.signals[0].name : '50 EMA Pullback';
    document.getElementById('jm-entry').value = s.levels.entry;
    document.getElementById('jm-sl').value = s.levels.stop_loss;
    document.getElementById('jm-target').value = s.levels.target;
  }
  document.getElementById('journal-modal').classList.remove('hidden');
}

function closeJournalModal() {
  document.getElementById('journal-modal').classList.add('hidden');
}

async function submitJournalTrade(e) {
  e.preventDefault();
  const status = document.getElementById('jm-status').value;
  const payload = {
    trade_date: document.getElementById('jm-date').value,
    symbol: document.getElementById('jm-symbol').value.trim().toUpperCase(),
    sector: document.getElementById('jm-sector').value.trim(),
    setup: document.getElementById('jm-setup').value.trim(),
    entry_price: parseFloat(document.getElementById('jm-entry').value),
    stop_loss: parseFloat(document.getElementById('jm-sl').value),
    target_price: parseFloat(document.getElementById('jm-target').value),
    quantity: parseInt(document.getElementById('jm-qty').value, 10),
    status,
    exit_price: status === 'Closed' ? parseFloat(document.getElementById('jm-exit').value) : null,
  };

  const res = await fetch('/api/journal', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (res.ok) {
    closeJournalModal();
    showToast('Trade logged to SQLite');
    await fetchJournal();
  } else {
    showToast('Failed to log trade');
  }
}

async function toggleTradeStatus(id, currentStatus, entryPrice) {
  let body;
  if (currentStatus === 'Open') {
    const exitStr = prompt('Enter Exit Price (₹) to close this trade:', String(entryPrice));
    if (exitStr === null) return;
    const exitVal = parseFloat(exitStr);
    if (Number.isNaN(exitVal) || exitVal <= 0) return showToast('Invalid exit price');
    body = { status: 'Closed', exit_price: exitVal };
  } else {
    body = { status: 'Open' };
  }
  const res = await fetch(`/api/journal/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (res.ok) {
    showToast('Trade updated');
    await fetchJournal();
  }
}

async function deleteTrade(id) {
  const res = await fetch(`/api/journal/${id}`, { method: 'DELETE' });
  if (res.ok) {
    showToast('Trade deleted');
    await fetchJournal();
  }
}

// ---------- Bootstrap ----------
document.addEventListener('DOMContentLoaded', () => {
  initScorerAndChecklist();
  recalcSizer();
  recalcTax();
  fetchRegime(false);
  fetchWatchlist(false);
  fetchJournal();
});
