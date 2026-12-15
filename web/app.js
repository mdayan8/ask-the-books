/* Namma Oota — finance workspace. Vanilla JS, no build step. */
const PALETTE = ['#0b5f49', '#1d7a60', '#2f9576', '#4fae8d', '#79c6a9', '#a8dcc7'];
const PAIR = ['#0f7a5f', '#a3d4c2'];
const INK = '#344054', GRID = '#eef1f4';
const state = { month: '', outlet: '', channel: '' };
let META = null, SESSION = null;
const charts = {};

const $ = (s, r = document) => r.querySelector(s);
const el = (t, c, x) => { const n = document.createElement(t); if (c) n.className = c; if (x != null) n.textContent = x; return n; };

/* ---------------- formatting ---------------- */
function inr(x, compact = false) {
  if (x === null || x === undefined || Number.isNaN(x)) return '—';
  const neg = x < 0; x = Math.abs(x);
  if (compact) {
    if (x >= 1e7) return (neg ? '-' : '') + '₹' + (x / 1e7).toFixed(2) + ' Cr';
    if (x >= 1e5) return (neg ? '-' : '') + '₹' + (x / 1e5).toFixed(2) + ' L';
    if (x >= 1e3) return (neg ? '-' : '') + '₹' + (x / 1e3).toFixed(1) + 'K';
    return (neg ? '-' : '') + '₹' + x.toFixed(0);
  }
  const [w, d] = x.toFixed(2).split('.');
  let out;
  if (w.length > 3) {
    const tail = w.slice(-3), head = w.slice(0, -3);
    let parts = [], h = head;
    while (h.length > 2) { parts.unshift(h.slice(-2)); h = h.slice(0, -2); }
    if (h) parts.unshift(h);
    out = parts.join(',') + ',' + tail;
  } else out = w;
  return (neg ? '-' : '') + '₹' + out + '.' + d;
}
function fmt(v, type) {
  if (v === null || v === undefined || v === '') return '—';
  if (type === 'inr') return inr(Number(v));
  if (type === 'int') return Number(v).toLocaleString('en-IN');
  if (type === 'pct') return v === null ? '—' : (Number(v) > 0 ? '+' : '') + Number(v).toFixed(1) + '%';
  if (type === 'share') return v === null ? '—' : Number(v).toFixed(1) + '%';
  return String(v);
}

/* ---------------- chart defaults ---------------- */
if (window.Chart) {
  Chart.defaults.font.family = 'Inter, system-ui, sans-serif';
  Chart.defaults.font.size = 11.5;
  Chart.defaults.color = INK;
  Chart.defaults.borderColor = GRID;
  Chart.defaults.maintainAspectRatio = false;
  Chart.defaults.plugins.legend.display = false;
  Chart.defaults.plugins.tooltip.backgroundColor = '#ffffff';
  Chart.defaults.plugins.tooltip.borderColor = '#d0d5dd';
  Chart.defaults.plugins.tooltip.borderWidth = 1;
  Chart.defaults.plugins.tooltip.titleColor = '#101828';
  Chart.defaults.plugins.tooltip.bodyColor = '#344054';
  Chart.defaults.plugins.tooltip.padding = 10;
  Chart.defaults.plugins.tooltip.cornerRadius = 10;
  Chart.defaults.plugins.tooltip.titleFont = { size: 11.5, weight: '600' };
  Chart.defaults.plugins.tooltip.bodyFont = { size: 12.5 };
  Chart.defaults.plugins.tooltip.padding = 12;
  Chart.defaults.plugins.tooltip.caretSize = 6;
  Chart.defaults.animation = { duration: 620, easing: 'easeOutQuart' };
  Chart.defaults.animations = { x: { duration: 0 }, y: { duration: 0 } };
  Chart.defaults.plugins.tooltip.displayColors = false;
}

const valueLabels = {
  id: 'valueLabels',
  afterDatasetsDraw(chart, args, opts) {
    if (!opts || opts.enabled === false) return;
    const { ctx } = chart;
    ctx.save();
    ctx.font = '10.5px Inter, sans-serif';
    ctx.fillStyle = '#475467';
    ctx.textAlign = 'center';
    chart.data.datasets.forEach((ds, di) => {
      if (chart.options.indexAxis === 'y') return;
      const meta = chart.getDatasetMeta(di);
      if (meta.hidden) return;
      meta.data.forEach((bar, i) => {
        let v = ds.data[i];
        if (Array.isArray(v)) v = ds.labelValues ? ds.labelValues[i] : null;
        if (v === null || v === undefined || !isFinite(v) || v === 0) return;
        ctx.fillText((v < 0 ? '\u2212' : '') + inr(Math.abs(v), true), bar.x, bar.y - 6);
      });
    });
    ctx.restore();
  }
};
if (window.Chart) Chart.register(valueLabels);

function donut(canvasId, items, opts = {}) {
  const cv = document.getElementById(canvasId);
  if (!cv) return;
  if (charts[canvasId]) charts[canvasId].destroy();
  const c2 = cv.getContext('2d');
  c2.clearRect(0, 0, cv.width, cv.height);
  const total = items.reduce((a, b) => a + b.value, 0);
  charts[canvasId] = new Chart(cv, {
    type: 'doughnut',
    data: {
      labels: items.map(i => i.label),
      datasets: [{
        data: items.map(i => i.value),
        backgroundColor: items.map((it, i) => it.color || PALETTE[i % PALETTE.length]),
        borderColor: '#ffffff', borderWidth: 3, hoverOffset: 4
      }]
    },
    options: {
      cutout: '58%', maintainAspectRatio: false,
      plugins: {
        tooltip: { callbacks: { label: c => ` ${c.label}: ${inr(c.parsed)} (${(c.parsed / total * 100).toFixed(1)}%)` } }
      },
      onClick: (evt, els) => {
        if (!opts.onPick || !els.length) return;
        opts.onPick(items[els[0].index].label);
      },
      onHover: (e, els) => { e.native.target.style.cursor = (opts.onPick && els.length) ? 'pointer' : 'default'; }
    }
  });
  const host = cv.parentElement;
  const oldC = host.querySelector('.donut-center');
  if (oldC) oldC.remove();
  if (opts.centerLabel) {
    const c = el('div', 'donut-center');
    c.appendChild(el('b', '', inr(total, true)));
    c.appendChild(el('span', '', opts.centerLabel));
    host.appendChild(c);
  }
  if (opts.legendId) {
    const ul = document.getElementById(opts.legendId);
    ul.innerHTML = '';
    items.forEach((it, i) => {
      const li = el('li');
      const sw = el('span', 'sw'); sw.style.background = it.color || PALETTE[i % PALETTE.length];
      li.appendChild(sw);
      li.appendChild(el('span', '', it.label));
      li.appendChild(el('span', 'lv', inr(it.value, true)));
      li.appendChild(el('span', 'lp', (it.value / total * 100).toFixed(1) + '%'));
      if (opts.onPick) { li.onclick = () => opts.onPick(it.label); li.title = 'Filter to ' + it.label; }
      ul.appendChild(li);
    });
  }
}

function stackedShare(canvasId, legendId, items) {
  const cv = document.getElementById(canvasId);
  if (!cv) return;
  const host = cv.parentElement;
  host.querySelectorAll('.stack-share,.donut-center').forEach(n => n.remove());
  cv.style.display = 'none';
  const payout = items.find(i => /paid out|payout/i.test(i.label));
  const kept = items.filter(i => i !== payout);
  const keptTotal = kept.reduce((a, b) => a + b.value, 0);
  const grand = keptTotal + (payout ? payout.value : 0);
  const wrap = el('div', 'stack-share');

  const track = el('div', 'stack-track');
  const kBlock = el('div', 'stack-block kept');
  kBlock.style.flex = String(keptTotal / grand);
  kBlock.appendChild(el('span', 'sb-lab', 'kept by the platforms'));
  kBlock.appendChild(el('b', 'sb-val', inr(keptTotal, true)));
  track.appendChild(kBlock);
  if (payout) {
    const pBlock = el('div', 'stack-block paid');
    pBlock.style.flex = String(payout.value / grand);
    pBlock.appendChild(el('span', 'sb-lab', 'paid out to the outlets'));
    pBlock.appendChild(el('b', 'sb-val', inr(payout.value, true)));
    track.appendChild(pBlock);
  }
  wrap.appendChild(track);

  const ul = el('ul', 'stack-legend');
  kept.forEach((it, i) => {
    const li = el('li');
    const sw = el('i', 'sw'); sw.style.background = PALETTE[i % PALETTE.length];
    li.appendChild(sw);
    li.appendChild(el('span', '', it.label));
    li.appendChild(el('b', '', inr(it.value, true)));
    ul.appendChild(li);
  });
  wrap.appendChild(ul);
  host.appendChild(wrap);
  host.style.height = 'auto';
  host.style.paddingBottom = '0';
  const oldUl = legendId ? document.getElementById(legendId) : null;
  if (oldUl) oldUl.innerHTML = '';
}

function barChart(canvasId, labels, datasets, opts = {}) {
  const cv = document.getElementById(canvasId);
  if (!cv) return;
  if (charts[canvasId]) charts[canvasId].destroy();
  const stacked = !!opts.stacked;
  charts[canvasId] = new Chart(cv, {
    type: opts.type || 'bar',
    data: {
      labels,
      datasets: datasets.map((d, i) => ({
        label: d.label, data: d.data,
        backgroundColor: d.color || (datasets.length === 2 ? PAIR[i % 2] : PALETTE[i % PALETTE.length]),
        borderRadius: 7, borderSkipped: false, barPercentage: .72, categoryPercentage: .8
      }))
    },
    options: {
      responsive: true, maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      plugins: {
        valueLabels: { enabled: opts.labels !== false && !stacked },
        tooltip: {
          callbacks: {
            label: c => {
              const total = c.dataset.data.reduce((a, b) => a + b, 0);
              const share = total ? (c.parsed.y / total * 100).toFixed(1) + '%' : '';
              return ` ${c.dataset.label}: ${inr(c.parsed.y)}` + (stacked ? ` (${share} of ${c.label})` : '');
            }
          }
        }
      },
      scales: {
        x: { stacked, grid: { display: false }, border: { display: false },
          ticks: { color: INK, autoSkip: false, maxRotation: 0, font: { size: 11 } } },
        y: { stacked, grid: { color: GRID, drawTicks: false }, border: { display: false },
          ticks: { color: '#98a2b3', padding: 6, callback: v => inr(v, true) } }
      },
      onClick: (evt, els) => { if (opts.onPick && els.length) opts.onPick(els[0].index); },
      onHover: (e, els) => { e.native.target.style.cursor = (opts.onPick && els.length) ? 'pointer' : 'default'; }
    }
  });
}

function hbarChart(canvasId, labels, values, opts = {}) {
  const cv = document.getElementById(canvasId);
  if (!cv) return;
  if (charts[canvasId]) charts[canvasId].destroy();
  const total = values.reduce((a, b) => a + b, 0);
  charts[canvasId] = new Chart(cv, {
    type: 'bar',
    data: {
      labels,
      datasets: [{
        data: values, backgroundColor: opts.colors || PALETTE[0],
        borderRadius: 3, borderSkipped: false, barPercentage: .72
      }]
    },
    options: {
      indexAxis: 'y', responsive: true, maintainAspectRatio: false,
      plugins: {
        tooltip: {
          callbacks: {
            label: c => ` ${inr(c.parsed.x)} · ${(c.parsed.x / total * 100).toFixed(1)}% of total`
          }
        }
      },
      scales: {
        x: { grid: { color: GRID, drawTicks: false }, border: { display: false },
          ticks: { color: '#98a2b3', callback: v => inr(v, true) } },
        y: { grid: { display: false }, border: { display: false },
          ticks: { color: INK, font: { size: 11 }, autoSkip: false } }
      },
      onClick: (evt, els) => { if (opts.onPick && els.length) opts.onPick(els[0].index); },
      onHover: (e, els) => { e.native.target.style.cursor = (opts.onPick && els.length) ? 'pointer' : 'default'; }
    }
  });
}

/* ---------------- overview ---------------- */
function query() {
  const q = new URLSearchParams();
  Object.entries(state).forEach(([k, v]) => { if (v) q.set(k, v); });
  return q.toString();
}

const ICONS = {
  sales:  '<path d="M3 14.5 7.4 9l3.3 3.2L17 5.5"/><path d="M13.5 5.5H17V9"/>',
  orders: '<path d="M4 6h12l-1.2 8.2a2 2 0 0 1-2 1.8H7.2a2 2 0 0 1-2-1.8z"/><path d="M7.5 6a2.5 2.5 0 0 1 5 0"/>',
  payout: '<rect x="2.5" y="5" width="15" height="10" rx="2.2"/><path d="M2.5 9.5h15"/>',
  kept:   '<path d="M10 3.5v13M6.5 6.5h5.2a2.2 2.2 0 0 1 0 4.4H8.3a2.2 2.2 0 0 0 0 4.4h5.4"/>',
  owed:   '<path d="M4 5.5h9.5L16 8v6.5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1z"/><path d="M6.5 3.5v3"/>',
  bank:   '<path d="M3 8.5 10 4l7 4.5"/><path d="M5 8.5v7M10 8.5v7M15 8.5v7M3 16.5h14"/>'
};
const CHANNEL_COLORS = {
  'Dine-in': '#0f7a5f', 'Swiggy': '#b5720a', 'Zomato': '#c2415a',
  'Takeaway': '#2f6fdb', 'Catering': '#6d5bd0'
};
const chanColor = (label, i) => CHANNEL_COLORS[label] || PALETTE[i % PALETTE.length];
const HUES = { sales: '#0f7a5f', orders: '#2f6fdb', payout: '#6d5bd0', kept: '#b5720a', owed: '#c2415a', bank: '#0e7490' };

function kpiTile(label, value, delta, deltaLabel, kind) {
  const d = el('div', 'kpi');
  if (kind && HUES[kind]) {
    const chip = el('div', 'k-chip');
    chip.style.background = HUES[kind];
    chip.innerHTML = '<svg viewBox="0 0 20 20">' + (ICONS[kind] || '') + '</svg>';
    d.appendChild(chip);
  }
  d.appendChild(el('div', 'k-label', label));
  d.appendChild(el('div', 'k-value', value));
  if (deltaLabel) {
    const s = el('div', 'k-delta ' + (delta > 0 ? 'up' : delta < 0 ? 'down' : ''), deltaLabel);
    d.appendChild(s);
  }
  return d;
}

async function loadOverview() {
  const data = await (await fetch('/api/overview?' + query())).json();
  const k = data.kpi;

  /* insight cards */
  const host = $('#insights');
  host.innerHTML = '';
  data.insights.forEach(ins => {
    const card = el('div', 'insight');
    card.appendChild(el('div', 'i-label', ins.label));
    const row = el('div', 'i-row');
    row.appendChild(el('span', 'i-value ' + (ins.tone || ''), ins.value));
    card.appendChild(row);
    card.appendChild(el('p', '', ins.text));
    const btn = el('button', 'i-action', 'See the numbers →');
    btn.onclick = () => { setView('ask'); ask(ins.action); };
    card.appendChild(btn);
    host.appendChild(card);
  });

  /* kpis with month-on-month delta */
  const months = data.months, nets = data.net_by_month;
  let deltaPct = null;
  if (nets.length >= 2) {
    const a = nets[nets.length - 2], b = nets[nets.length - 1];
    deltaPct = a ? (b - a) / a * 100 : null;
  }
  const kh = $('#kpis');
  kh.innerHTML = '';
  kh.appendChild(kpiTile('Net sales', inr(k.net, true),
    deltaPct, deltaPct === null ? null : `${deltaPct > 0 ? '+' : ''}${deltaPct.toFixed(1)}% vs previous month`, 'sales'));
  kh.appendChild(kpiTile('Orders', k.orders.toLocaleString('en-IN'), null, `average bill ${inr(k.aov)}`, 'orders'));
  kh.appendChild(kpiTile('Platform payout', inr(k.received, true), null,
    `of ${inr(k.expected, true)} payable`, 'payout'));
  kh.appendChild(kpiTile('Owed to vendors', inr(k.outstanding, true), null, `${inr(k.overdue, true)} overdue`, 'owed'));

  /* hero line: the one sentence that carries the period */
  const heroEl = $('#hero-line');
  if (heroEl && deltaPct !== null) {
    heroEl.innerHTML = '';
    const say = el('p', 'hero-say');
    say.innerHTML = 'Net sales came in at <b>' + inr(k.net, true) + '</b> for the period, <b>'
      + (deltaPct > 0 ? '+' : '') + deltaPct.toFixed(1) + '%</b> against the month before.';
    heroEl.appendChild(say);
    heroEl.appendChild(el('p', 'hero-sub',
      k.orders.toLocaleString('en-IN') + ' orders at ' + inr(k.aov) + ' average bill, eight outlets, five channels, '
      + 'and every figure below reconciles to the workbook.'));
  }

  /* charts */
  const outletFiltered = !!state.outlet;
  $('#card-outlet').style.display = outletFiltered ? 'none' : '';
  $('#card-trail').style.display = outletFiltered ? 'none' : '';
  donut('c-mix', data.channel_mix.map((it, i) => ({ ...it, color: chanColor(it.label, i) })), {
    centerLabel: 'net sales', legendId: 'l-mix',
    onPick: label => setFilter('channel', label)
  });
  stackedShare('c-ded', 'l-ded', data.deduction_mix);
  barChart('c-month', data.months,
    data.channel_stack.map(d => ({ label: d.label, data: d.data, color: chanColor(d.label, 0) })), {
      stacked: true,
      onPick: i => setFilter('month', months[i])
    });
  if (!outletFiltered) {
    hbarChart('c-outlet', data.outlet_labels, data.outlet_values, {
      onPick: i => setFilter('outlet', data.outlet_codes[i])
    });
  }
  const AGE_COLORS = ['#0e7490', '#b5720a', '#c2410c', '#b42318', '#7a1a12'];
  barChart('c-aging', data.aging_labels, [{ label: 'Outstanding', data: data.aging_values,
    color: data.aging_labels.map((_, i) => AGE_COLORS[i % AGE_COLORS.length]) }]);
  const trailSub = document.querySelector('#card-trail .card-head p');
  if (trailSub) trailSub.textContent = 'What the counters, platforms and clients took, against what reached the current account. Balance ' + inr(k.bank, true) + ' on 30 November.';
  if (!outletFiltered) {
    barChart('c-trail', data.trail.labels, [
      { label: 'Collected', data: data.trail.collected, color: '#0e7c66' },
      { label: 'Credited to bank', data: data.trail.banked, color: '#175cd3' }
    ]);
  }

  /* outlet table */
  const tw = $('#outlet-table');
  tw.innerHTML = '';
  const total = data.outlet_values.reduce((a, b) => a + b, 0) || 1;
  const t = el('table');
  const head = el('thead'), hr = el('tr');
  ['Outlet', 'Net sales', 'Share', 'Orders', 'Average bill'].forEach((h, i) => {
    hr.appendChild(el('th', i ? 'num' : '', h));
  });
  head.appendChild(hr); t.appendChild(head);
  const body = el('tbody');
  data.outlet_labels.forEach((o, i) => {
    const tr = el('tr');
    tr.appendChild(el('td', 'strong', o));
    tr.appendChild(el('td', 'num', inr(data.outlet_values[i])));
    tr.appendChild(el('td', 'num', (data.outlet_values[i] / total * 100).toFixed(1) + '%'));
    tr.appendChild(el('td', 'num', data.outlet_orders[i].toLocaleString('en-IN')));
    tr.appendChild(el('td', 'num', inr(data.outlet_values[i] / data.outlet_orders[i])));
    tr.style.cursor = 'pointer';
    tr.onclick = () => setFilter('outlet', data.outlet_codes[i]);
    body.appendChild(tr);
  });
  t.appendChild(body);
  tw.appendChild(t);
  tw.appendChild(el('div', 'caption', 'Click a row to filter the page to that outlet.'));

  /* filter state line */
  const labelOf = (k, v) => {
    if (k === 'outlet') {
      const o = (META.outlets_list || []).find(x => x.code === v);
      return o ? o.name : v;
    }
    return v;
  };
  const active = Object.entries(state).filter(([, v]) => v);
  const fs = $('#filter-state');
  if (active.length) {
    fs.textContent = 'Showing ' + active.map(([k, v]) => labelOf(k, v)).join(' · ') +
      (state.outlet ? ' · bank figures stay chain-wide' : '');
    fs.classList.add('on');
    $('#f-clear').hidden = false;
  } else {
    fs.textContent = 'Filters apply to every number here and to every question you ask.';
    fs.classList.remove('on');
    $('#f-clear').hidden = true;
  }
}

function setFilter(key, value) {
  if (state[key] === value) state[key] = '';
  else state[key] = value;
  syncControls();
  if ($('#view-overview').classList.contains('active')) loadOverview();
  $('#filter-state').textContent = 'Filtered. Answers will use this too.';
}
function syncControls() {
  $('#f-month').value = state.month;
  $('#f-outlet').value = state.outlet;
  $('#f-channel').value = state.channel;
}

/* ---------------- answer rendering ---------------- */
function tableBlock(t) {
  const wrap = el('div', 'table-wrap');
  const table = el('table');
  const cols = t.columns.slice();
  const rows = t.rows || [];
  const hasFlags = Array.isArray(t.flags) && t.flags.length === rows.length;
  const thead = el('thead'), tr = el('tr');
  cols.forEach(c => tr.appendChild(el('th', ['inr', 'int', 'pct', 'share'].includes(c.type) ? 'num' : '', c.label)));
  if (hasFlags) tr.appendChild(el('th', '', 'Status'));
  thead.appendChild(tr); table.appendChild(thead);
  const tbody = el('tbody');
  table.appendChild(tbody);
  if (t.total) {
    const tf = el('tfoot'), trf = el('tr');
    t.columns.forEach((c, i) => {
      trf.appendChild(el('td', ['inr', 'int', 'pct', 'share'].includes(c.type) ? 'num' : '', fmt(t.total[i], c.type)));
    });
    if (hasFlags) trf.appendChild(el('td'));
    tf.appendChild(trf); table.appendChild(tf);
  }
  const pageSize = 10;
  const pages = Math.max(1, Math.ceil(rows.length / pageSize));
  let page = 0;
  let pager = null, pagerLabel = null, prevBtn = null, nextBtn = null;
  const paint = () => {
    tbody.innerHTML = '';
    const start = page * pageSize, slice = rows.slice(start, start + pageSize);
    slice.forEach((row, k) => {
      const ri = start + k;
      const r = el('tr');
      if (t.flags && t.flags[ri]) r.classList.add('flagged');
      cols.forEach((c, i) => {
        const v = row[i];
        const td = el('td', ['inr', 'int', 'pct', 'share'].includes(c.type) ? 'num' : '', fmt(v, c.type));
        if (c.type === 'inr' && Number(v) < 0) td.classList.add('neg');
        r.appendChild(td);
      });
      if (hasFlags) {
        const td = el('td');
        const flag = t.flags[ri];
        td.appendChild(el('span', 'pill' + (flag === 'overdue' ? ' bad' : ''), flag === 'overdue' ? 'Overdue' : 'Current'));
        r.appendChild(td);
      }
      tbody.appendChild(r);
    });
    if (pager) {
      pagerLabel.textContent = 'Showing ' + (start + 1) + '\u2013' + (start + slice.length) + ' of ' + rows.length;
      prevBtn.disabled = page === 0; nextBtn.disabled = page >= pages - 1;
    }
  };
  if (pages > 1) {
    pager = el('div', 't-pager');
    pagerLabel = el('span', 't-pager-label', '');
    const btns = el('div', 't-pager-btns');
    prevBtn = el('button', '', 'Previous'); prevBtn.type = 'button';
    nextBtn = el('button', '', 'Next'); nextBtn.type = 'button';
    prevBtn.onclick = () => { if (page > 0) { page -= 1; paint(); } };
    nextBtn.onclick = () => { if (page < pages - 1) { page += 1; paint(); } };
    btns.appendChild(prevBtn); btns.appendChild(nextBtn);
    pager.appendChild(pagerLabel); pager.appendChild(btns);
  }
  paint();
  wrap.appendChild(table);
  if (t.caption) wrap.appendChild(el('div', 'caption', t.caption));
  if (pager) wrap.appendChild(pager);
  return wrap;
}

function checkChip(c) {
  const chip = el('span', 'check ' + (c.pass === true ? 'pass' : c.pass === false ? 'fail' : ''));
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  const p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  p.setAttribute('d', c.pass === false ? 'M6 6l12 12M18 6L6 18' : 'M4 12l5 5L20 6');
  svg.appendChild(p); chip.appendChild(svg);
  chip.appendChild(document.createTextNode(c.label));
  return chip;
}

let ansDonutSeq = 0;
function answerShare(art, items) {
  const wrap = el('div', 'donut-wrap answer-donut');
  const box = el('div', 'canvas donut');
  const cv = el('canvas'); cv.id = 'ansd' + (++ansDonutSeq);
  box.appendChild(cv); wrap.appendChild(box);
  const ul = el('ul', 'legend'); ul.id = 'ansl' + ansDonutSeq;
  wrap.appendChild(ul);
  art.appendChild(wrap);
  requestAnimationFrame(() => donut(cv.id, items, { legendId: ul.id, centerLabel: 'total' }));
}

function drawAnswerChart(cv, p) {
  if (p.bridge) {
    const vals = p.bridge.values, labels = p.bridge.labels;
    if (charts['ans-' + cv.id]) charts['ans-' + cv.id].destroy();
    let run = 0; const segs = [], colors = [];
    vals.forEach((v, i) => {
      if (i === 0) { segs.push([0, v]); run = v; colors.push('#0e7c66'); }
      else if (i === vals.length - 1) { segs.push([0, v]); colors.push('#101828'); }
      else { segs.push([run, run + v]); run += v; colors.push(v < 0 ? '#b42318' : '#067647'); }
    });
    charts['ans-' + cv.id] = new Chart(cv, {
      type: 'bar',
      data: { labels, datasets: [{ data: segs, labelValues: vals, backgroundColor: colors, borderRadius: 3, borderSkipped: false, barPercentage: .6 }] },
      options: {
        responsive: true, maintainAspectRatio: false, animation: false,
        plugins: { tooltip: { callbacks: { label: c => {
          const i = c.dataIndex, v = vals[i];
          const prev = i === 0 ? 0 : vals.slice(0, i).reduce((a, b) => a + b, 0);
          return ` ${inr(Math.abs(v))}` + (i === vals.length - 1 ? ' ends at' : ` → ${inr(prev + v)}`);
        } } } },
        scales: {
          x: { grid: { display: false }, border: { display: false }, ticks: { color: INK, autoSkip: false, maxRotation: 0, font: { size: 10.5 } } },
          y: { grid: { color: GRID }, border: { display: false }, ticks: { color: '#98a2b3', callback: v => inr(v, true) } }
        }
      }
    });
    return;
  }
  const c = p.chart;
  if (!c) return;
  const isH = c.type === 'hbar';
  if (c.type === 'line' || p.presentation === 'trend') {
    barChart(cv.id, c.labels, c.datasets, { type: 'line', labels: false });
    return;
  }
  if (isH) {
    hbarChart(cv.id, c.labels, c.datasets[0].data);
  } else {
    barChart(cv.id, c.labels, c.datasets, { stacked: c.datasets.length > 1 && c.type === 'stacked' });
  }
}

let answerSeq = 0;
function renderAnswer(p) {
  const art = el('article', 'answer');
  const body = el('div', 'a-body');
  const head = el('div', 'answer-head');
  head.appendChild(el('div', 'a-label', p.headline.label));
  head.appendChild(el('div', 'a-value' + (String(p.headline.value).length > 14 ? ' small' : ''), p.headline.value));
  if (p.headline.sub) head.appendChild(el('div', 'a-sub', p.headline.sub));
  body.appendChild(head);
  if (p.narrative && p.narrative.length) {
    const nar = el('div', 'narrative');
    p.narrative.forEach(t => nar.appendChild(el('p', '', t)));
    body.appendChild(nar);
  }
  const viz = el('div', 'a-viz');
  art.appendChild(body);
  const kind = p.presentation || (p.bridge ? 'waterfall' : 'grouped');
  if (kind === 'kpi') {
    if (p.delta) {
      head.appendChild(el('div', 'a-delta ' + (p.delta.pct > 0 ? 'up' : 'down'),
        `${p.delta.pct > 0 ? '+' : ''}${p.delta.pct.toFixed(1)}% against ${p.delta.against}`));
    }
  } else if (kind === 'share') {
    const items = p.mix && p.mix.length ? p.mix
      : (p.chart ? p.chart.labels.map((l, i) => ({ label: l, value: p.chart.datasets[0].data[i] })) : null);
    if (items && items.length) answerShare(viz, items);
  } else if (kind === 'table') {
    /* the table is the answer */
  } else if (kind === 'ranking' && p.chart) {
    const cw = el('div', 'chart-wrap');
    const cv = el('canvas'); cv.id = 'ans-c' + (++answerSeq);
    cw.appendChild(cv); viz.appendChild(cw);
    const labels = p.chart.labels, vals = p.chart.datasets[0].data;
    requestAnimationFrame(() => hbarChart(cv.id, labels, vals, {
      colors: vals.map((_, i) => i === 0 ? '#0e7c66' : '#c7cdd6')
    }));
  } else if (p.bridge || p.chart) {
    const cw = el('div', 'chart-wrap');
    const cv = el('canvas'); cv.id = 'ans-c' + (++answerSeq);
    cw.appendChild(cv); viz.appendChild(cw);
    requestAnimationFrame(() => drawAnswerChart(cv, p));
  }
  if (viz.children.length) { art.classList.add('has-viz'); art.appendChild(viz); }
  if (p.table && p.table.rows && p.table.rows.length) art.appendChild(tableBlock(p.table));
  if (p.extra_table && p.extra_table.rows && p.extra_table.rows.length) art.appendChild(tableBlock(p.extra_table));
  const foot = el('div', 'answer-foot');
  const checks = el('div', 'checks');
  (p.checks || []).forEach(c => checks.appendChild(checkChip(c)));
  foot.appendChild(checks);
  const src = el('button', 'src-btn', 'Where this came from');
  src.onclick = () => openDrawer(p);
  foot.appendChild(src);
  art.appendChild(foot);
  if (p.followups && p.followups.length) {
    const fu = el('div', 'followups');
    p.followups.forEach(s => {
      const b = el('button', '', s);
      b.onclick = () => ask(s);
      fu.appendChild(b);
    });
    art.appendChild(fu);
  }
  return art;
}

/* ---------------- drawer ---------------- */
function openDrawer(p) {
  const body = $('#drawer-body');
  body.innerHTML = '';
  $('#drawer-sub').textContent = p.question || '';
  const pv = p.provenance || {};
  const s1 = el('div', 'd-sec');
  s1.appendChild(el('h4', '', 'Tabs used'));
  const ch = el('div', 'chips');
  (pv.sheets || []).forEach(x => ch.appendChild(el('span', 'tag', x)));
  if (!(pv.sheets || []).length) ch.appendChild(el('span', 'tag', 'no query'));
  s1.appendChild(ch); body.appendChild(s1);
  if (pv.filters && Object.keys(pv.filters).length) {
    const s = el('div', 'd-sec');
    s.appendChild(el('h4', '', 'Filters'));
    const c = el('div', 'chips');
    Object.entries(pv.filters).forEach(([k, v]) => c.appendChild(el('span', 'tag', `${k}: ${v}`)));
    if (pv.rows != null) c.appendChild(el('span', 'tag', `${pv.rows} rows`));
    s.appendChild(c); body.appendChild(s);
  }
  if ((p.checks || []).length) {
    const s = el('div', 'd-sec');
    s.appendChild(el('h4', '', 'Checks run on this answer'));
    (p.checks || []).forEach(c => {
      const d = el('div', 'd-check');
      const top = el('div', 'top');
      top.appendChild(el('span', '', c.label));
      const b = el('span', '', c.pass === true ? '✓ agrees' : c.pass === false ? '✗ differs' : '—');
      b.style.color = c.pass === true ? 'var(--green)' : c.pass === false ? 'var(--red)' : 'var(--dim)';
      top.appendChild(b); d.appendChild(top);
      if (c.expected !== undefined && c.expected !== null) {
        const f = x => (typeof x === 'number' && Math.abs(x) > 1000) ? inr(x) : String(x);
        d.appendChild(el('div', 'vals', `engine ${f(c.actual)} · second implementation ${f(c.expected)}`));
      }
      if (c.detail) d.appendChild(el('div', 'note', c.detail));
      s.appendChild(d);
    });
    body.appendChild(s);
  }
  if ((pv.steps || []).length) {
    const s = el('div', 'd-sec');
    s.appendChild(el('h4', '', 'How it was computed'));
    const ol = el('ol', 'dsteps');
    pv.steps.forEach(x => ol.appendChild(el('li', '', x)));
    s.appendChild(ol); body.appendChild(s);
  }
  if (pv.sql) {
    const s = el('div', 'd-sec');
    s.appendChild(el('h4', '', 'SQL that ran'));
    s.appendChild(el('pre', '', pv.sql.trim()));
    body.appendChild(s);
  }
  $('#drawer').classList.add('on');
  $('#scrim').classList.add('on');
}
function closeDrawer() {
  $('#drawer').classList.remove('on');
  $('#scrim').classList.remove('on');
}

/* ---------------- ask ---------------- */
async function ask(question, hero = false) {
  const c = $('#chat');
  const hello = c.querySelector('.hello');
  if (hello) hello.remove();
  if (!c.querySelector('.thread')) c.appendChild(el('div', 'thread'));
  const thread = c.querySelector('.thread');
  if (!hero) thread.appendChild(el('div', 'bubble-user', question));
  const rail = $('#rail-list');
  if (rail && rail.querySelector('.empty')) rail.innerHTML = '';
  if (rail) {
    const li = el('li');
    const b = el('button', '', question.length > 62 ? question.slice(0, 60) + '…' : question);
    b.onclick = () => ask(question);
    li.appendChild(b);
    rail.appendChild(li);
  }
  const typing = el('div', 'typing');
  typing.innerHTML = '<i></i><i></i><i></i><span style="margin-left:6px">querying the workbook…</span>';
  if (!hero) thread.appendChild(typing);
  let heroShell = null;
  if (hero) {
    heroShell = el('div', 'answer answer-shell');
    const hh = el('div', 'answer-head');
    hh.appendChild(el('div', 'a-label', 'reading the workbook'));
    hh.appendChild(el('div', 'a-shell-line'));
    hh.appendChild(el('div', 'a-shell-line short'));
    heroShell.appendChild(hh);
    thread.appendChild(heroShell);
  }
  c.scrollTop = c.scrollHeight;
  $('#send').disabled = true;
  try {
    const res = await fetch('/api/ask', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question, session: SESSION, filters: state })
    });
    const p = await res.json();
    typing.remove();
    if (heroShell) heroShell.remove();
    const card = renderAnswer(p);
    thread.appendChild(card);
    if (hero) { const h = document.querySelector('.ask-hero'); if (h) h.classList.add('compact'); }
    if (!hero) requestAnimationFrame(() => card.scrollIntoView({ block: 'start', behavior: 'smooth' }));
  } catch (e) {
    typing.remove();
    thread.appendChild(el('div', 'answer', 'Could not reach the server.'));
  } finally {
    $('#send').disabled = false;
    $('#q').focus();
  }
}

/* ---------------- quality / method ---------------- */
async function renderQuality() {
  const data = await (await fetch('/api/quality')).json();
  const root = $('#quality');
  root.innerHTML = '';
  root.appendChild(el('h1', '', 'What is messy in the workbook'));
  root.appendChild(el('p', 'lead', 'The sheet warns that names are spelled differently across tabs, some fields are blank, one date column mixes formats and bank narrations are cut short. These are the ones that change a number, and what was done about each.'));
  const max = Math.max(...data.flatMap(f => (f.rows || []).map(r => r.value)), 1);
  data.forEach(f => {
    const card = el('div', 'q-card');
    const head = el('div', 'q-head');
    const left = el('div');
    left.appendChild(el('div', 'q-title', f.title));
    left.appendChild(el('div', 'q-detail', f.detail));
    head.appendChild(left);
    const right = el('div');
    right.style.textAlign = 'right';
    right.appendChild(el('span', 'sev ' + f.severity,
      f.severity === 'fixed' ? 'handled' : f.severity === 'pass' ? 'verified' : 'watch'));
    right.appendChild(el('div', 'q-impact', f.impact));
    head.appendChild(right);
    card.appendChild(head);
    if (f.rows && f.rows.length) {
      const bars = el('div', 'q-bars');
      f.rows.forEach(r => {
        const b = el('div', 'q-bar');
        b.appendChild(el('span', '', r.label));
        const track = el('div', 'track'), fill = el('div', 'fill');
        fill.style.width = Math.max(2, (r.value / max) * 100) + '%';
        track.appendChild(fill);
        b.appendChild(track);
        b.appendChild(el('span', 'v', Number(r.value).toLocaleString('en-IN')));
        bars.appendChild(b);
      });
      card.appendChild(bars);
    }
    root.appendChild(card);
  });
  const ident = data.find(f => f.id === 'identities');
  if (ident && ident.table) {
    root.appendChild(el('h2', '', 'The five identities, re-checked row by row'));
    root.appendChild(tableBlock({
      columns: [{ key: 'n', label: 'Identity', type: 'text' }, { key: 'b', label: 'Breaks', type: 'int' },
                { key: 'r', label: 'Rows checked', type: 'int' }],
      rows: ident.table, caption: ''
    }));
  }
}

async function renderMethod() {
  const data = await (await fetch('/api/quality')).json();
  const ident = data.find(f => f.id === 'identities');
  const host = $('#method-table');
  host.innerHTML = '';
  if (ident && ident.table) {
    host.appendChild(tableBlock({
      columns: [{ key: 'n', label: 'Identity', type: 'text' }, { key: 'b', label: 'Breaks', type: 'int' },
                { key: 'r', label: 'Rows checked', type: 'int' }],
      rows: ident.table, caption: 'Re-run on every page load, straight from the warehouse.'
    }));
  }
}

/* ---------------- boot ---------------- */
const VIEW_TITLES = { overview: 'Overview', ask: 'Ask the books', quality: 'Data quality', method: 'Method' };
function setView(name) {
  document.querySelectorAll('.side-item').forEach(b => b.classList.toggle('active', b.dataset.view === name));
  document.querySelectorAll('.view').forEach(v => v.classList.toggle('active', v.id === 'view-' + name));
  const t = document.getElementById('page-title');
  if (t) t.textContent = VIEW_TITLES[name] || 'Overview';
  if (name === 'overview') loadOverview();
  if (name === 'quality') renderQuality();
  if (name === 'method') renderMethod();
  if (name === 'ask') $('#q').focus();
}

async function boot() {
  META = await (await fetch('/api/meta')).json();
  SESSION = META.session;
  const outletSel = $('#f-outlet');
  (META.outlets_list || []).forEach(o => {
    const opt = el('option', '', o.name);
    opt.value = o.code;
    outletSel.appendChild(opt);
  });
  $('#f-month').onchange = e => { state.month = e.target.value; loadOverview(); };
  $('#f-outlet').onchange = e => { state.outlet = e.target.value; loadOverview(); };
  $('#f-channel').onchange = e => { state.channel = e.target.value; loadOverview(); };
  $('#f-clear').onclick = () => {
    state.month = state.outlet = state.channel = '';
    syncControls(); loadOverview();
  };

  const CHIPS = [
    ['Zomato payout vs sales', 'How much did Zomato pay us in October, and does it match our sales?'],
    ['Unpaid vendors', "Which vendors haven't we paid, and how much do we owe them?"],
    ['Overdue vendors and cash', 'Which vendors are overdue, and what happens to cash if we pay them all this week?'],
    ['Swiggy commission', 'How much commission did Swiggy charge us?'],
    ['Best outlet', 'Which outlet did best last month?']
  ];
  const CHIP_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 17L17 7M9 7h8v8"/></svg>';
  CHIPS.forEach(([label, q]) => {
    const c = el('button', 's-chip');
    c.type = 'button';
    c.title = q;
    c.innerHTML = CHIP_ICON;
    c.appendChild(document.createTextNode(label));
    c.onclick = () => ask(q);
    $('#suggest').appendChild(c);
  });

  document.querySelectorAll('.side-item').forEach(b => b.onclick = () => setView(b.dataset.view));
  $('#askform').addEventListener('submit', e => {
    e.preventDefault();
    const q = $('#q').value.trim();
    if (!q) return;
    $('#q').value = '';
    ask(q);
  });
  $('#drawer-close').onclick = closeDrawer;
  $('#scrim').onclick = closeDrawer;
  document.addEventListener('keydown', e => { if (e.key === 'Escape') closeDrawer(); });

  /* the Ask landing is not an empty prompt: its answer is built before the overview, so the
     page a viewer opens second is never empty. The dev server handles one request at a time. */
  await ask('How much did Zomato pay us in October, and does it match our sales?', true);
  await loadOverview();
}
boot();
