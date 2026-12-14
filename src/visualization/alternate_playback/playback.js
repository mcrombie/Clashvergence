/* Plain language: Replay turns and inspect a selected region.
 * Technical role: Use the embedded WORLD data to redraw the map, standings, events and sparklines. */
let currentTurn = 0;
let selectedRegion = null;
let playTimer = null;

// Color helpers
function hexToRgb(h) {
  const n = parseInt(h.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}
function rgbToHex(r, g, b) {
  return '#' + [r, g, b].map(v => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2,'0')).join('');
}
function mixWhite(hex, t) {
  const [r, g, b] = hexToRgb(hex);
  return rgbToHex(r + (255-r)*t, g + (255-g)*t, b + (255-b)*t);
}
function mixRed(hex, t) {
  const [r, g, b] = hexToRgb(hex);
  return rgbToHex(r+(210-r)*t, g*(1-t*0.6), b*(1-t*0.6));
}
function regionFill(owner, status, unrest) {
  if (!owner) return '#cdc8bf';
  const meta = WORLD.factions[owner];
  if (!meta) return '#bfbab2';
  let c = meta.color;
  if (status === 'frontier')    c = mixWhite(c, 0.44);
  else if (status === 'core')   c = mixWhite(c, 0.18);
  if (unrest > 0.45) c = mixRed(c, Math.min(0.55, (unrest - 0.45) * 0.9));
  return c;
}

const SYM = { city: '◆ ', town: '▪ ', rural: '· ', wild: '' };

// Map rendering
function renderMap(td) {
  for (const [rname, rd] of Object.entries(td.regions)) {
    const el = document.getElementById('r-' + rname);
    if (el) el.style.fill = regionFill(rd.owner, rd.status, rd.unrest);
    const lbl = document.getElementById('lbl-' + rname);
    if (lbl) lbl.textContent = (SYM[rd.settlement] || '') + (rd.name || rname);
  }
  // Re-apply selection highlight
  if (selectedRegion) {
    const sel = document.getElementById('r-' + selectedRegion);
    if (sel) sel.classList.add('sel');
  }
}

// Sparkline
function sparkline(fname, upTo) {
  const vals = (WORLD.sparklines[fname] || []).slice(0, upTo);
  if (vals.length < 2) return '';
  const W = 56, H = 16;
  const mn = Math.min(...vals), mx = Math.max(...vals);
  const rng = mx - mn || 1;
  const pts = vals.map((v, i) => {
    const x = (i / (vals.length - 1)) * W;
    const y = H - ((v - mn) / rng) * (H - 1);
    return x.toFixed(1) + ',' + y.toFixed(1);
  }).join(' ');
  const color = WORLD.factions[fname]?.color || '#9ca3af';
  return `<svg width="${W}" height="${H}" style="display:block;overflow:visible">` +
    `<polyline points="${pts}" fill="none" stroke="${color}" stroke-width="1.5" stroke-linecap="round"/></svg>`;
}

// Standings
function renderStandings(td) {
  const sorted = [...WORLD.factions_ordered].sort((a, b) => {
    return (td.factions[b]?.treasury ?? -1) - (td.factions[a]?.treasury ?? -1);
  });
  document.getElementById('standings').innerHTML = sorted.map(fn => {
    const meta = WORLD.factions[fn];
    if (!meta) return '';
    const fd = td.factions[fn] || {};
    const treas = fd.treasury != null ? fd.treasury : '—';
    const regs  = fd.regions  != null ? fd.regions  : '—';
    const pop   = fd.pop      != null ? (fd.pop >= 1000 ? (fd.pop/1000).toFixed(1)+'k' : fd.pop) : '—';
    const net   = fd.net      != null ? fd.net : null;
    const netCls = net != null ? (net > 0 ? 'pos' : net < 0 ? 'neg' : '') : '';
    const netStr = net != null ? (net > 0 ? '+'+net : String(net)) : '';
    const spark = sparkline(fn, td.turn);
    return `<div class="fc">
      <div class="fc-top">
        <div class="fc-swatch" style="background:${meta.color}"></div>
        <div class="fc-name">${meta.display_name}</div>
        <div class="fc-gov">${meta.government}</div>
        <div class="fc-treasury">${treas}</div>
      </div>
      <div class="fc-row2">
        <span>${regs} rgns</span>
        <span>·</span>
        <span>${pop} pop</span>
        ${net != null ? `<span class="fc-net ${netCls}">${netStr}/turn</span>` : ''}
        <span class="fc-spark">${spark}</span>
      </div>
    </div>`;
  }).join('');
}

// Events
function renderEvents(td) {
  const el = document.getElementById('ev-list');
  if (!td.events || td.events.length === 0) {
    el.innerHTML = '<div class="ev-empty">No notable events this turn.</div>';
    return;
  }
  el.innerHTML = td.events.map(ev => {
    const color = WORLD.factions[ev.faction]?.color || '#9ca3af';
    return `<div class="ev">
      <div class="ev-dot" style="background:${color}"></div>
      <div class="ev-txt">${ev.title}</div>
    </div>`;
  }).join('');
}

// Region detail
function showDetail(rname) {
  selectedRegion = rname;
  document.querySelectorAll('.rpoly, .rnode').forEach(e => e.classList.remove('sel'));
  const el = document.getElementById('r-' + rname);
  if (el) el.classList.add('sel');

  const td = WORLD.turns[currentTurn];
  const rd = td.regions[rname];
  const rs = WORLD.region_static[rname] || {};
  if (!rd) return;

  const owner  = rd.owner ? (WORLD.factions[rd.owner]?.display_name || rd.owner) : 'Unclaimed';
  const ocolor = rd.owner ? (WORLD.factions[rd.owner]?.color || '#9ca3af') : '#9ca3af';
  const uLabel = rd.unrest > 0.65 ? 'HIGH' : rd.unrest > 0.35 ? 'elevated' : rd.unrest > 0.12 ? 'low' : 'stable';

  document.getElementById('det-name').innerHTML =
    `${rd.name || rname} <span style="color:${ocolor};font-size:11px;font-weight:400"> ▸ ${owner}</span>`;
  document.getElementById('det-meta').textContent =
    [rs.terrain, rs.climate, rd.settlement !== 'wild' ? rd.settlement : null].filter(Boolean).join(' · ');
  document.getElementById('det-stats').textContent =
    `Pop: ${(rd.pop||0).toLocaleString()}  ·  Unrest: ${uLabel}  ·  Tax value: ${rd.taxable}  ·  Status: ${rd.status}`;
  document.getElementById('det-res').textContent =
    rd.res ? 'Output: ' + rd.res : '';

  document.getElementById('detail').classList.add('vis');
}

function closeDetail() {
  selectedRegion = null;
  document.querySelectorAll('.rpoly, .rnode').forEach(e => e.classList.remove('sel'));
  document.getElementById('detail').classList.remove('vis');
}

// Navigation
function goTurn(t) {
  currentTurn = Math.max(0, Math.min(WORLD.total_turns, t));
  const td = WORLD.turns[currentTurn];
  document.getElementById('scrubber').value = currentTurn;
  document.getElementById('tl-counter').textContent = currentTurn + ' / ' + WORLD.total_turns;
  document.getElementById('turn-display').textContent =
    currentTurn === 0 ? 'Initial State' : 'Turn ' + currentTurn + ' — ' + td.date;
  renderMap(td);
  renderStandings(td);
  renderEvents(td);
  if (selectedRegion) showDetail(selectedRegion);
}

function stepTurn(d) { goTurn(currentTurn + d); }

function togglePlay() {
  const btn = document.getElementById('btn-play');
  if (playTimer) {
    clearInterval(playTimer);
    playTimer = null;
    btn.innerHTML = '&#9654;';
  } else {
    if (currentTurn >= WORLD.total_turns) goTurn(0);
    btn.innerHTML = '&#9646;&#9646;';
    playTimer = setInterval(() => {
      if (currentTurn >= WORLD.total_turns) {
        togglePlay();
      } else {
        stepTurn(1);
      }
    }, 800);
  }
}

// Keyboard
document.addEventListener('keydown', e => {
  if (e.key === 'ArrowLeft')  { stepTurn(-1); e.preventDefault(); }
  if (e.key === 'ArrowRight') { stepTurn(1);  e.preventDefault(); }
  if (e.key === ' ')          { togglePlay();  e.preventDefault(); }
  if (e.key === 'Escape')     { closeDetail(); }
});

// Map click
document.getElementById('map-svg').addEventListener('click', e => {
  const rname = e.target.dataset.r;
  if (!rname) { closeDetail(); return; }
  if (selectedRegion === rname) { closeDetail(); return; }
  showDetail(rname);
});

goTurn(0);
