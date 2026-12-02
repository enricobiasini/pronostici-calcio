'use strict';

/* ================================================================ stato */
const SOGLIE = [1.0, 1.2, 1.3, 1.4, 1.5, 1.7, 2.0, 2.5];
const GRUPPI = ['Esito', 'Gol', 'Combo', 'Corner', 'Cartellini', 'Tiri', 'Tiri in porta', 'Parate', 'Falli'];
const ORDINE_STAT = ['gol', 'corner', 'cartellini', 'tiri', 'tiri_porta', 'parate', 'falli'];
const BOOK = { sisal: 'Sisal', eplay: 'eplay24' };

const LS = {
  get(k, d) { try { const v = localStorage.getItem('pc_' + k); return v === null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem('pc_' + k, JSON.stringify(v)); } catch { /* storage non disponibile */ } },
};

const S = {
  statico: false, // true = sito online (GitHub Pages), senza server locale
  dati: null, aff: null, quote: {}, quoteServer: true,
  vista: 'partite', giorno: null,
  comps: new Set(LS.get('comps', [])),
  cerca: '',
  quotaMinPartite: LS.get('quotaMinPartite', 1.5),
  quotaMinMigliori: LS.get('quotaMinMigliori', 1.5),
  gruppiMigliori: new Set(LS.get('gruppiMigliori', [])),
  unoPerPartita: LS.get('unoPerPartita', true),
  aperta: null,
  gruppoDettaglio: LS.get('gruppoDettaglio', 'Esito'),
  espansi: new Set(),
  mostraQuote: LS.get('mostraQuote', true),
  ordinaProb: LS.get('ordinaProb', false),
  aggInCorso: false,
};

const $ = (sel, el = document) => el.querySelector(sel);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

/* ================================================================ formati */
const TZ = 'Europe/Rome';
const fmtParti = new Intl.DateTimeFormat('it-IT', { timeZone: TZ, year: 'numeric', month: '2-digit', day: '2-digit' });
const fmtOra = new Intl.DateTimeFormat('it-IT', { timeZone: TZ, hour: '2-digit', minute: '2-digit' });
const fmtSett = new Intl.DateTimeFormat('it-IT', { timeZone: TZ, weekday: 'short' });
const fmtGiornoLungo = new Intl.DateTimeFormat('it-IT', { timeZone: TZ, weekday: 'long', day: 'numeric', month: 'long' });
const fmtGiornoCorto = new Intl.DateTimeFormat('it-IT', { timeZone: TZ, day: 'numeric', month: 'short' });
const fmtDataBreve = new Intl.DateTimeFormat('it-IT', { timeZone: TZ, day: '2-digit', month: '2-digit' });

function chiaveGiorno(d) {
  const g = Object.fromEntries(fmtParti.formatToParts(new Date(d)).map(x => [x.type, x.value]));
  return `${g.year}-${g.month}-${g.day}`;
}
const pct = p => p >= 0.995 ? '>99%' : p < 0.01 ? '<1%' : Math.round(p * 100) + '%';
const quotaEqua = p => p > 0.001 ? (1 / p).toFixed(2) : '—';
const num1 = x => (x == null ? '–' : (Math.round(x * 10) / 10).toLocaleString('it-IT'));

function logo(url, cls = '') {
  if (!url) return `<span class="logo-vuoto ${cls}"></span>`;
  let src = url;
  if (url.startsWith('https://a.espncdn.com/')) src = 'https://a.espncdn.com/combiner/i?img=' + url.slice(21) + '&w=80&h=80';
  return `<img src="${esc(src)}" alt="" loading="lazy" class="${cls}" onerror="this.style.visibility='hidden'">`;
}

/* ================================================================ mercati */
const cacheInfo = new Map();
function infoMercato(k) {
  let r = cacheInfo.get(k);
  if (r) return r;
  const p = k.split(':');
  const nomiStat = S.dati.statistiche;
  switch (p[0]) {
    case '1X2': r = { g: 'Esito', s: '1X2', l: p[1], n: `Esito finale ${p[1]}` }; break;
    case 'DC': r = { g: 'Esito', s: 'Doppia chance', l: p[1], n: `Doppia chance ${p[1]}` }; break;
    case 'OU': { const l = (p[1] === 'O' ? 'Over ' : 'Under ') + p[2]; r = { g: 'Gol', s: 'Under/Over', l, n: `${l} gol` }; break; }
    case 'GG': { const l = p[1] === 'S' ? 'Goal' : 'No Goal'; r = { g: 'Gol', s: 'Goal/No Goal', l, n: l }; break; }
    case 'MG': r = { g: 'Gol', s: 'Multigol', l: `Multigol ${p[1]}`, n: `Multigol ${p[1]}` }; break;
    case 'MGC': r = { g: 'Gol', s: 'Multigol casa', l: `Casa ${p[1]}`, n: `Multigol casa ${p[1]}` }; break;
    case 'MGA': r = { g: 'Gol', s: 'Multigol ospite', l: `Ospite ${p[1]}`, n: `Multigol ospite ${p[1]}` }; break;
    case 'TGC': case 'TGA': {
      const lato = p[0] === 'TGC' ? 'Casa' : 'Ospite';
      const ou = (p[1] === 'O' ? 'Over ' : 'Under ') + p[2];
      r = { g: 'Gol', s: `Gol ${lato.toLowerCase()}`, l: `${lato} ${ou}`, n: `Gol ${lato.toLowerCase()} ${ou}` }; break;
    }
    case 'PD': { const l = p[1] === 'P' ? 'Pari' : 'Dispari'; r = { g: 'Gol', s: 'Pari/Dispari', l, n: `Somma gol ${l.toLowerCase()}` }; break; }
    case 'CS': r = { g: 'Gol', s: 'Risultato esatto', l: p[1], n: `Risultato esatto ${p[1]}` }; break;
    case 'CB': {
      const c = { 'O1.5': 'Over 1.5', 'U2.5': 'Under 2.5', 'O2.5': 'Over 2.5', 'U3.5': 'Under 3.5', GG: 'Goal', NG: 'No Goal' }[p[2]];
      const s = (p[2] === 'GG' || p[2] === 'NG') ? 'Esito + Goal/No Goal' : 'Esito + Under/Over';
      r = { g: 'Combo', s, l: `${p[1]} + ${c}`, n: `${p[1]} + ${c}` }; break;
    }
    case 'S': {
      const nome = nomiStat[p[1]] || p[1];
      if (p[2] === 'X') { r = { g: nome, s: `1X2 ${nome.toLowerCase()}`, l: p[3], n: `1X2 ${nome.toLowerCase()}: ${p[3]}` }; break; }
      const lato = { T: 'Totale', C: 'Casa', A: 'Ospite' }[p[2]];
      const ou = (p[3] === 'O' ? 'Over ' : 'Under ') + p[4];
      r = { g: nome, s: lato, l: p[2] === 'T' ? ou : `${lato} ${ou}`, n: `${nome} ${p[2] === 'T' ? 'totali' : lato.toLowerCase()} ${ou}` };
      break;
    }
    default: r = { g: 'Altro', s: '', l: k, n: k };
  }
  cacheInfo.set(k, r);
  return r;
}

function candidati(partita, quotaMin, gruppi) {
  const out = [];
  for (const [k, p] of partita.m) {
    if (k.startsWith('CS:') || p <= 0) continue;
    if (1 / p < quotaMin - 1e-9) continue;
    if (gruppi && gruppi.size && !gruppi.has(infoMercato(k).g)) continue;
    out.push([k, p]);
  }
  return out.sort((a, b) => b[1] - a[1]);
}

/* ================================================================ quote inserite */
const chiaveQuota = (idPartita, k) => `${idPartita}|${k}`;
function valoreAtteso(p, q) { return q && q > 1 ? p * q - 1 : null; }
function migliorValore(idPartita, k, p) {
  const v = S.quote[chiaveQuota(idPartita, k)];
  if (!v) return null;
  let best = null;
  for (const b of Object.keys(BOOK)) {
    const ev = valoreAtteso(p, v[b]);
    if (ev != null && (!best || ev > best.ev)) best = { ev, book: b, q: v[b] };
  }
  return best;
}
async function salvaQuota(chiave, book, valore) {
  const voce = { ...(S.quote[chiave] || {}) };
  if (valore) voce[book] = valore; else delete voce[book];
  if (voce.sisal || voce.eplay) { voce.t = new Date().toISOString(); S.quote[chiave] = voce; } else delete S.quote[chiave];
  if (!S.statico && S.quoteServer) {
    try {
      const r = await fetch('api/quote', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ chiave, [book]: valore || null }) });
      if (!r.ok) throw new Error();
      return;
    } catch { S.quoteServer = false; }
  }
  LS.set('quote', S.quote);
}

/* ================================================================ arbitro: ricalcolo cartellini/falli */
function pmfNB(media, invR, n) {
  const out = new Array(n + 1).fill(0);
  if (media <= 0) { out[0] = 1; return out; }
  if (invR < 1e-4) {
    out[0] = Math.exp(-media);
    for (let k = 1; k <= n; k++) out[k] = out[k - 1] * media / k;
    return out;
  }
  const r = 1 / invR, q = media / (r + media);
  out[0] = Math.exp(r * Math.log(1 - q));
  for (let k = 1; k <= n; k++) out[k] = out[k - 1] * (k - 1 + r) / k * q;
  return out;
}
const nMax = (m, inv) => Math.floor(m + 9 * Math.sqrt(m + m * m * inv) + 8);
function convoluzione(a, b) {
  const out = new Array(a.length + b.length - 1).fill(0);
  a.forEach((x, i) => { if (x > 1e-12) b.forEach((y, j) => { out[i + j] += x * y; }); });
  return out;
}
function pOver(pmf, linea) {
  let s = 0;
  for (let i = Math.floor(linea) + 1; i < pmf.length; i++) s += pmf[i];
  return Math.min(1, Math.max(0, s));
}
function unoIcsDue(ph, pa) {
  let p1 = 0, px = 0, cum = 0;
  for (let i = 0; i < ph.length; i++) {
    if (i < pa.length) px += ph[i] * pa[i];
    p1 += ph[i] * cum;
    cum += i < pa.length ? pa[i] : 0;
  }
  return { 1: p1, X: px, 2: 1 - p1 - px };
}

const chiaveArbitro = id => `${id}|ARB`;
function arbitroScelto(p) { return S.quote[chiaveArbitro(p.id)]?.arbitro || null; }
function arbitroPartita(p) { return arbitroScelto(p) || p.arb || null; }

// Ricalcola valori attesi e probabilità delle statistiche che dipendono dall'arbitro
function applicaArbitro(p) {
  if (!p.ab) return;
  const nome = arbitroPartita(p);
  const info = nome ? S.dati.arbitri?.[nome] : null;
  const disp = S.dati.modello.dispersione || {};
  for (const [s, [bh, ba]] of Object.entries(p.ab)) {
    const f = info?.f?.[s] ?? 1;
    const eh = bh * f, ea = ba * f, inv = disp[s] || 0;
    p.att[s] = [eh, ea];
    const ph = pmfNB(eh, inv, nMax(eh, inv)), pa = pmfNB(ea, inv, nMax(ea, inv));
    const tot = convoluzione(ph, pa), x = unoIcsDue(ph, pa);
    for (const voce of p.m) {
      if (!voce[0].startsWith(`S:${s}:`)) continue;
      const q = voce[0].split(':');
      let pr;
      if (q[2] === 'X') pr = x[q[3]];
      else {
        const po = pOver(q[2] === 'T' ? tot : q[2] === 'C' ? ph : pa, parseFloat(q[4]));
        pr = q[3] === 'O' ? po : 1 - po;
      }
      voce[1] = Math.round(Math.min(1, Math.max(0, pr)) * 1e4) / 1e4;
    }
  }
}
function applicaArbitri() { for (const p of S.dati.partite) applicaArbitro(p); }

async function salvaArbitro(p, nome) {
  const chiave = chiaveArbitro(p.id);
  if (nome) S.quote[chiave] = { arbitro: nome, t: new Date().toISOString() }; else delete S.quote[chiave];
  applicaArbitro(p);
  if (!S.statico && S.quoteServer) {
    try {
      const r = await fetch('api/quote', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ chiave, arbitro: nome || null }) });
      if (!r.ok) throw new Error();
      return;
    } catch { S.quoteServer = false; }
  }
  LS.set('quote', S.quote);
}

/* ================================================================ caricamento */
async function caricaDati(versione) {
  const v = versione ? '?v=' + encodeURIComponent(versione) : '?t=' + Date.now();
  try {
    const r = await fetch('data/pronostici.json' + v, { cache: 'no-store' });
    if (!r.ok) throw new Error('non pronti');
    S.dati = await r.json();
    cacheInfo.clear();
  } catch {
    S.dati = null;
  }
  try {
    const r = await fetch('data/affidabilita.json' + v, { cache: 'no-store' });
    S.aff = r.ok ? await r.json() : null;
  } catch { S.aff = null; }
  if (S.statico) {
    S.quoteServer = false;
    S.quote = LS.get('quote', {});
  } else {
    try {
      const r = await fetch('api/quote', { cache: 'no-store' });
      if (!r.ok) throw new Error();
      S.quote = await r.json();
      S.quoteServer = true;
    } catch {
      S.quoteServer = false;
      S.quote = LS.get('quote', {});
    }
  }
  if (S.dati) {
    applicaArbitri();
    const valide = Object.keys(S.dati.competizioni);
    const salvate = [...S.comps].filter(c => valide.includes(c));
    S.comps = new Set(salvate.length ? salvate : valide);
  }
  renderTutto();
}

let ultimoStato = null;

// Sito online: i dati vengono rigenerati da GitHub ogni 3 ore; qui controlliamo solo se ci sono novità
async function controllaStatoStatico(manuale = false) {
  try {
    const r = await fetch('data/stato.json?t=' + Date.now(), { cache: 'no-store' });
    if (!r.ok) throw new Error();
    const st = await r.json();
    ultimoStato = { ultimo: st.generato, indirizzi: [], log: [] };
    $('#statoAgg').textContent = 'Agg. ' + fmtOra.format(new Date(st.generato));
    if (!S.dati || S.dati.generato !== st.generato) {
      await caricaDati(st.generato);
      if (manuale) toast('Dati aggiornati');
    } else {
      if (manuale) toast(`Dati già aggiornati alle ${fmtOra.format(new Date(st.generato))}: si aggiornano da soli ogni 3 ore`);
      renderInfo();
    }
  } catch {
    if (!S.dati) await caricaDati();
    $('#statoAgg').textContent = S.dati ? 'Agg. ' + fmtOra.format(new Date(S.dati.generato)) : 'Offline';
  }
  if (!manuale) setTimeout(controllaStatoStatico, 600000);
}

async function controllaStato() {
  try {
    const r = await fetch('api/stato', { cache: 'no-store' });
    const st = await r.json();
    const eraInCorso = S.aggInCorso;
    S.aggInCorso = st.in_corso;
    ultimoStato = st;
    const btn = $('#btnAggiorna');
    btn.classList.toggle('gira', st.in_corso);
    $('#statoAgg').textContent = st.in_corso ? 'Aggiorno…' : st.ultimo ? 'Agg. ' + fmtOra.format(new Date(st.ultimo)) : 'Nessun dato';
    if (eraInCorso && !st.in_corso) {
      await caricaDati();
      toast(st.errore ? 'Aggiornamento non riuscito: ' + st.errore : 'Dati aggiornati');
    } else if (!S.dati && st.ultimo) {
      await caricaDati();
    }
    if (S.vista === 'info') renderInfo();
  } catch {
    $('#statoAgg').textContent = 'Offline';
  }
  setTimeout(controllaStato, S.aggInCorso || !S.dati ? 3000 : 60000);
}

async function avviaAggiornamento() {
  if (S.statico) return controllaStatoStatico(true);
  try {
    await fetch('api/aggiorna', { method: 'POST' });
    S.aggInCorso = true;
    $('#btnAggiorna').classList.add('gira');
    $('#statoAgg').textContent = 'Aggiorno…';
    toast('Aggiornamento avviato: ci vuole circa un minuto');
  } catch { toast('Server non raggiungibile'); }
}

let timerToast;
function toast(msg) {
  const t = $('#toast');
  t.textContent = msg;
  t.hidden = false;
  clearTimeout(timerToast);
  timerToast = setTimeout(() => { t.hidden = true; }, 3500);
}

/* ================================================================ render generale */
function renderTutto() {
  renderPartite();
  renderMigliori();
  renderAffidabilita();
  renderInfo();
  if (S.aperta) {
    const p = S.dati?.partite.find(x => x.id === S.aperta);
    if (p) renderDettaglio(p); else chiudiDettaglio();
  }
}

function partitePerGiorno() {
  const giorni = new Map();
  for (const p of S.dati.partite) {
    if (!S.comps.has(p.comp)) continue;
    const g = chiaveGiorno(p.data);
    if (!giorni.has(g)) giorni.set(g, []);
    giorni.get(g).push(p);
  }
  return new Map([...giorni.entries()].sort((a, b) => a[0].localeCompare(b[0])));
}

function renderGiorni(contenitore, giorni) {
  const oggi = chiaveGiorno(new Date());
  const domani = chiaveGiorno(new Date(Date.now() + 864e5));
  if (!S.giorno || !giorni.has(S.giorno)) S.giorno = giorni.has(oggi) ? oggi : [...giorni.keys()][0] || null;
  contenitore.innerHTML = [...giorni.entries()].map(([g, lista]) => {
    const d = new Date(lista[0].data);
    const nome = g === oggi ? 'Oggi' : g === domani ? 'Domani' : fmtSett.format(d);
    return `<button class="giorno ${g === S.giorno ? 'attivo' : ''}" data-giorno="${g}">
      <small>${esc(nome)}</small><b>${esc(fmtGiornoCorto.format(d))}</b><small>${lista.length} partite</small></button>`;
  }).join('');
  const att = contenitore.querySelector('.attivo');
  // centra il giorno scelto (solo se la barra è visibile: da nascosta la larghezza è 0)
  if (att && contenitore.clientWidth > 0) contenitore.scrollLeft = Math.max(0, att.offsetLeft - contenitore.clientWidth / 2 + att.clientWidth / 2);
  else contenitore.scrollLeft = 0;
}

function renderChipsComp(contenitore) {
  const comps = S.dati.competizioni;
  contenitore.innerHTML = `<button class="chip ${S.comps.size === Object.keys(comps).length ? 'attivo' : ''}" data-comp="*">Tutte</button>` +
    Object.entries(comps).map(([k, n]) => `<button class="chip ${S.comps.has(k) ? 'attivo' : ''}" data-comp="${k}">${esc(n)}</button>`).join('');
}

function opzioniSoglia(sel, valore) {
  sel.innerHTML = SOGLIE.map(s => `<option value="${s}" ${s === valore ? 'selected' : ''}>${s === 1 ? 'nessuna' : s.toFixed(2)}</option>`).join('');
}

function nomeSquadra(id, corto = false) {
  const t = S.dati.squadre[id];
  return t ? (corto ? t.c : t.n) : '?';
}

function rigaOra(p) {
  if (p.stato === 'in_corso') return `<div class="ora live">LIVE</div>`;
  if (p.stato === 'finita') return `<div class="ora">Finale</div>`;
  if (p.stato === 'rinviata') return `<div class="ora">Rinv.</div>`;
  return `<div class="ora num">${fmtOra.format(new Date(p.data))}</div>`;
}

/* ================================================================ vista Partite */
function renderPartite() {
  const lista = $('#listaPartite');
  if (!S.dati) {
    lista.innerHTML = `<div class="vuoto">Sto preparando i dati per la prima volta: ci vuole circa un minuto…</div>`;
    return;
  }
  const giorni = partitePerGiorno();
  renderGiorni($('#giorni'), giorni);
  renderChipsComp($('#filtroComp'));
  opzioniSoglia($('#quotaMinPartite'), S.quotaMinPartite);
  const filtro = S.cerca.trim().toLowerCase();
  let partite = (giorni.get(S.giorno) || []).filter(p => !filtro ||
    nomeSquadra(p.casa).toLowerCase().includes(filtro) || nomeSquadra(p.ospite).toLowerCase().includes(filtro));
  if (!partite.length) {
    lista.innerHTML = `<div class="vuoto">Nessuna partita per questo giorno con i filtri scelti.</div>`;
    return;
  }
  const ordineComp = Object.keys(S.dati.competizioni);
  partite = partite.sort((a, b) => ordineComp.indexOf(a.comp) - ordineComp.indexOf(b.comp) || a.data.localeCompare(b.data));
  let html = '';
  let compCorrente = null;
  for (const p of partite) {
    if (p.comp !== compCorrente) {
      compCorrente = p.comp;
      html += `<div class="gruppo-comp"><span class="pallino"></span>${esc(S.dati.competizioni[p.comp])}</div>`;
    }
    html += cardPartita(p);
  }
  lista.innerHTML = html;
}

function cardPartita(p) {
  const m = Object.fromEntries(p.m.filter(x => x[0].startsWith('1X2:')));
  const c = S.dati.squadre[p.casa] || {}, o = S.dati.squadre[p.ospite] || {};
  const top = candidati(p, S.quotaMinPartite)[0];
  const punteggio = p.gc != null ? `<div class="punteggio num"><span>${p.gc}</span><span>${p.go}</span></div>` : '<div></div>';
  const seg = (cls, et, v) => `<div class="${cls}" style="flex:${Math.max(v, 0.06)}">${et} ${Math.round(v * 100)}%</div>`;
  let topHtml = '';
  if (top) {
    const info = infoMercato(top[0]);
    const val = migliorValore(p.id, top[0], top[1]);
    const esito = p.esiti && top[0] in p.esiti ? (p.esiti[top[0]] ? ' <span class="scost-ok">✓</span>' : ' <span class="scost-ko">✗</span>') : '';
    topHtml = `<div class="top-pick"><span class="etichetta">Più probabile</span><b>${esc(info.n)}</b>${esito}
      <span class="num">${pct(top[1])}</span><span class="num" style="color:var(--testo-2)">q. equa ${quotaEqua(top[1])}</span>
      ${val ? `<span class="ev ${val.ev >= 0 ? 'pos' : 'neg'}">${BOOK[val.book]} ${val.q} (${val.ev >= 0 ? '+' : ''}${Math.round(val.ev * 100)}%)</span>` : ''}</div>`;
  }
  const a = p.att;
  return `<button class="partita" data-id="${p.id}">
    <div class="partita-alto">${rigaOra(p)}
      <div class="squadre">
        <div class="squadra">${logo(c.l)}<span>${esc(c.n)}</span></div>
        <div class="squadra">${logo(o.l)}<span>${esc(o.n)}</span></div>
      </div>${punteggio}
    </div>
    <div class="prob-1x2 num">${seg('p1', '1', m['1X2:1'])}${seg('px', 'X', m['1X2:X'])}${seg('p2', '2', m['1X2:2'])}</div>
    ${topHtml}
    <div class="attesi-mini num">Gol attesi ${num1(a.gol[0])}–${num1(a.gol[1])} · Corner ${num1(a.corner[0] + a.corner[1])} · Cartellini ${num1(a.cartellini[0] + a.cartellini[1])} · Tiri ${num1(a.tiri[0] + a.tiri[1])}${arbitroPartita(p) ? ` · Arbitro ${esc(arbitroPartita(p))}` : ''}${p.mq ? ' · con quote di mercato' : ''}</div>
  </button>`;
}

/* ================================================================ dettaglio partita */
function apriDettaglio(id, gruppo) {
  const p = S.dati.partite.find(x => x.id === id);
  if (!p) return;
  if (gruppo) S.gruppoDettaglio = gruppo;
  if (S.aperta !== id) S.espansi.clear();
  if (!S.aperta) history.pushState({ dettaglio: id }, '');
  S.aperta = id;
  renderDettaglio(p);
  const pan = $('#pannello');
  pan.hidden = false;
  document.body.style.overflow = 'hidden';
  $('.pannello-corpo').scrollTop = 0;
}

function chiudiDettaglio(daHistory = false) {
  if (!S.aperta) return;
  S.aperta = null;
  $('#pannello').hidden = true;
  document.body.style.overflow = '';
  if (!daHistory && history.state && history.state.dettaglio) history.back();
}

function renderDettaglio(p) {
  const c = S.dati.squadre[p.casa] || {}, o = S.dati.squadre[p.ospite] || {};
  const d = new Date(p.data);
  const centro = p.gc != null
    ? `${p.gc} – ${p.go}<small>${p.stato === 'in_corso' ? 'in corso' : 'finale'}</small>`
    : `${fmtOra.format(d)}<small>${esc(fmtGiornoLungo.format(d))}</small>`;

  // valori attesi
  let righe = '';
  for (const s of ORDINE_STAT) {
    const [h, a] = p.att[s];
    const mc = c.medie?.[s], mo = o.medie?.[s];
    const reale = p.st && p.st[s] && p.st[s][0] != null ? `<small>reale ${num1(p.st[s][0])}–${num1(p.st[s][1])}</small>` : '';
    const tot = h + a || 1;
    righe += `<tr>
      <td class="v num">${num1(h)}<small>${mc ? `media ${num1(mc[0])} · sub. ${num1(mc[1])}` : ''}</small></td>
      <td class="c">${esc(S.dati.statistiche[s])}<small class="num">totale ${num1(h + a)}</small>${reale}
        <div class="barretta"><i style="width:${(h / tot) * 100}%"></i><i style="width:${(a / tot) * 100}%"></i></div></td>
      <td class="v num">${num1(a)}<small>${mo ? `media ${num1(mo[0])} · sub. ${num1(mo[1])}` : ''}</small></td></tr>`;
  }

  const forma = (t) => {
    if (!t.forma || !t.forma.length) return '<span style="color:var(--testo-3)">nessun dato</span>';
    return t.forma.map(([data, comp, avv, dove, gf, gs]) => {
      const r = gf > gs ? 'V' : gf === gs ? 'N' : 'P';
      return `<span class="pill ${r}" title="${esc(fmtDataBreve.format(new Date(data)))} ${dove === 'C' ? 'in casa' : 'in trasferta'} vs ${esc(avv)}: ${gf}-${gs}">${r}</span>`;
    }).join('');
  };

  const gruppiPresenti = GRUPPI.filter(g => p.m.some(([k]) => infoMercato(k).g === g));
  if (!gruppiPresenti.includes(S.gruppoDettaglio)) S.gruppoDettaglio = gruppiPresenti[0];
  const avvisi = [...p.avv];
  if (S.gruppoDettaglio === 'Cartellini') avvisi.push('Conteggio = numero di cartellini (gialli + rossi). Alcuni bookmaker usano i "punti cartellino": controlla il regolamento. Secondo la verifica è uno dei mercati meno affidabili.');
  if (S.gruppoDettaglio === 'Tiri') avvisi.push('Secondo la verifica, sui tiri le probabilità alte sono un po\' ottimistiche: usale con cautela.');
  if (S.gruppoDettaglio === 'Parate') avvisi.push('Parate = parate ufficiali del portiere (dato ESPN): non includono i salvataggi sulla linea dei difensori.');

  $('#dettaglio').innerHTML = `
    <div class="det-testa">
      <div class="det-nav"><button class="btn-chiudi" data-chiudi>← Indietro</button><span>${esc(S.dati.competizioni[p.comp])}</span></div>
      <div class="det-squadre">
        <div class="det-sq">${logo(c.l)}<span>${esc(c.n)}</span></div>
        <div class="det-centro num">${centro}</div>
        <div class="det-sq">${logo(o.l)}<span>${esc(o.n)}</span></div>
      </div>
    </div>
    <div class="det-corpo">
      ${p.avv.map(a => `<div class="avviso">${esc(a)}</div>`).join('')}
      ${boxMercato(p)}
      <div class="box"><h3>Valori attesi</h3><table class="tab-attesi">${righe}</table>
        <p style="font-size:12px;color:var(--testo-3);margin:8px 0 0">"media / sub." = media fatti e subiti nelle ultime 10 partite.</p></div>
      ${boxForma(p, c, o, forma)}
      ${boxCasaTrasferta(p, c, o)}
      ${boxArbitro(p)}
      <div class="box">
        <h3>Probabilità e quote</h3>
        <div class="gruppi-mercato">${gruppiPresenti.map(g => `<button class="chip ${g === S.gruppoDettaglio ? 'attivo' : ''}" data-gruppo="${esc(g)}">${esc(g)}</button>`).join('')}</div>
        <div class="opzioni-mercato">
          <label class="spunta"><input type="checkbox" id="optQuote" ${S.mostraQuote ? 'checked' : ''}> inserisci quote Sisal / eplay24${eMobile() ? ' (tocca una riga)' : ''}</label>
          <label class="spunta"><input type="checkbox" id="optOrdina" ${S.ordinaProb ? 'checked' : ''}> ordina per probabilità</label>
        </div>
        ${avvisi.slice(p.avv.length).map(a => `<div class="avviso">${esc(a)}</div>`).join('')}
        <div id="righeMercati">${righeMercati(p)}</div>
      </div>
    </div>`;
}

/* -- riquadro quote di mercato */
const INDICE_MERCATO = { '1X2:1': 0, '1X2:X': 1, '1X2:2': 2, 'OU:O:2.5': 3, 'OU:U:2.5': 4 };
const COPPE = ['uefa.champions', 'uefa.europa'];

function boxMercato(p) {
  if (!p.mq) {
    const testo = COPPE.includes(p.comp)
      ? 'Per Champions ed Europa League non ci sono quote di mercato gratuite: probabilità di esito e gol solo dal modello statistico.'
      : 'Quote di mercato non ancora disponibili per questa partita (di solito escono 2-4 giorni prima): per ora probabilità solo dal modello statistico.';
    return `<div class="box"><h3>Quote di mercato</h3><p class="nota" style="margin:0">${testo}</p></div>`;
  }
  const mq = p.mq;
  const m = Object.fromEntries(p.m);
  const voci = [['1', '1X2:1'], ['X', '1X2:X'], ['2', '1X2:2'], ['Over 2.5', 'OU:O:2.5'], ['Under 2.5', 'OU:U:2.5']];
  const prob = (arr, i) => {
    if (i < 3) return arr[i];
    if (arr[3] == null) return null;
    return i === 3 ? arr[3] : 1 - arr[3];
  };
  const q = v => (v ? v.toFixed(2) : '–');
  const righe = voci.map(([nome, k], i) => `<tr>
      <td>${nome}</td><td class="num">${q(mq.media[i])}</td><td class="num">${q(mq.max[i])}</td><td class="num solo-desktop">${q(mq.betfair[i])}</td>
      <td class="num">${prob(mq.pm, i) == null ? '–' : pct(prob(mq.pm, i))}</td><td class="num">${pct(prob(mq.pmod, i))}</td>
      <td class="num"><b>${m[k] != null ? pct(m[k]) : '–'}</b></td></tr>`).join('');
  const nomi = ['1', 'X', '2'];
  let scarto = 0, quale = 0;
  for (let i = 0; i < 3; i++) {
    const d = Math.abs(mq.pmod[i] - mq.pm[i]);
    if (d > scarto) { scarto = d; quale = i; }
  }
  // soglia 15 punti: scatta in circa il 6% delle partite; in quei casi il mercato è stato molto più preciso del modello
  const allarme = scarto >= 0.15
    ? `<div class="avviso" style="margin-top:10px">Modello statistico e mercato sono molto in disaccordo (esito ${nomi[quale]}: modello ${pct(mq.pmod[quale])}, mercato ${pct(mq.pm[quale])}). In casi così, nelle partite passate il mercato ha avuto ragione molto più spesso: di solito sa qualcosa che i dati non dicono (infortuni, squalifiche, formazioni, motivazioni). Le probabilità finali seguono già il mercato; controlla le notizie prima di giocare.</div>`
    : '';
  const peso = Math.round((S.dati.modello.mercato?.peso ?? 0.9) * 100);
  return `<div class="box"><h3>Quote di mercato</h3>
    <table class="dati"><tr><th>Esito</th><th>Media</th><th>Migliore</th><th class="solo-desktop">Betfair</th><th>Mercato</th><th>Modello</th><th>Finale</th></tr>${righe}</table>
    ${allarme}
    <p class="nota">Le probabilità finali di esito e gol usano per il ${peso}% il mercato (quota media dei bookmaker, senza margine) e per il ${100 - peso}% il modello statistico: nella verifica su circa 1.500 partite è la combinazione più precisa. Quote rilevate da football-data.co.uk 1-2 volte a settimana: nel frattempo possono essere cambiate.</p></div>`;
}

/* -- riquadri forma, casa/trasferta, arbitro */
function variazione(f, buonoSeAlto) {
  const d = Math.round((f - 1) * 100);
  if (Math.abs(d) < 2) return '<span style="color:var(--testo-2)">nella norma</span>';
  const buono = buonoSeAlto ? d > 0 : d < 0;
  return `<span class="${buono ? 'scost-ok' : 'scost-ko'}">${d > 0 ? '+' : '−'}${Math.abs(d)}%</span>`;
}
function variazioneNeutra(f) {
  const d = Math.round((f - 1) * 100);
  if (Math.abs(d) < 2) return '<b>nella media</b>';
  return `<b>${d > 0 ? '+' : '−'}${Math.abs(d)}%</b> rispetto a un arbitro medio`;
}
const fattoreUsato = (s, tipo) => !!S.dati.modello.fattori_usati?.[s]?.[tipo];

function boxForma(p, c, o, pills) {
  let modello = '';
  if (fattoreUsato('gol', 'forma') && p.fat?.forma) {
    const riga = (t, [fa, fd]) => `<div class="forma-riga"><b>${esc(t.c)}</b><span>gol fatti ${variazione(fa, true)} · gol subiti ${variazione(fd, false)}</span></div>`;
    modello = `<p class="nota">Rendimento delle ultime settimane rispetto al livello abituale della squadra (usato nel calcolo):</p>
      <div class="forma">${riga(c, p.fat.forma.casa)}${riga(o, p.fat.forma.ospite)}</div>`;
  } else {
    const usata = Object.keys(S.dati.statistiche).filter(s => fattoreUsato(s, 'forma')).map(s => S.dati.statistiche[s].toLowerCase());
    modello = `<p class="nota">Un peso extra alla forma recente peggiora le previsioni di gol ed esito (verificato sulle partite passate), quindi qui è solo informativa${usata.length ? `; viene invece usata, in versione leggera, per ${usata.join(' e ')}` : ''}.</p>`;
  }
  return `<div class="box"><h3>Forma recente</h3><div class="forma">
      <div class="forma-riga"><b>${esc(c.c)}</b>${pills(c)}</div>
      <div class="forma-riga"><b>${esc(o.c)}</b>${pills(o)}</div></div>${modello}</div>`;
}

function boxCasaTrasferta(p, c, o) {
  const stat = ['gol', 'corner', 'cartellini', 'tiri', 'tiri_porta'];
  const cella = (m, s) => m?.[s] ? `${num1(m[s][0])} <small>/ ${num1(m[s][1])}</small>` : '–';
  const righe = stat.map(s => `<tr><td class="v num">${cella(c.medie_casa, s)}</td><td class="c">${esc(S.dati.statistiche[s])}</td><td class="v num">${cella(o.medie_trasf, s)}</td></tr>`).join('');
  let nota = '';
  if (fattoreUsato('gol', 'casa') && p.fat) {
    nota = `<p class="nota">Fattore casa di ${esc(c.c)} usato nel calcolo (rispetto a una squadra media che gioca in casa): gol fatti ${variazione(p.fat.casa_att, true)}, gol subiti ${variazione(p.fat.casa_dif, false)}.</p>`;
  } else {
    nota = '<p class="nota">Il calcolo usa il vantaggio di giocare in casa medio (uguale per tutte le squadre). Un fattore casa diverso per ogni squadra è stato provato ma peggiora le previsioni: le differenze casa/trasferta delle singole squadre sono in gran parte casuali. Questi numeri sono quindi solo informativi.</p>';
  }
  return `<div class="box"><h3>Casa / trasferta</h3>
    <table class="tab-attesi"><tr><td class="v"><small>${esc(c.c)} in casa</small></td><td class="c"><small>ultime 10 · fatti / subiti</small></td><td class="v"><small>${esc(o.c)} in trasferta</small></td></tr>${righe}</table>${nota}</div>`;
}

function boxArbitro(p) {
  const arbitri = S.dati.arbitri || {};
  const scelto = arbitroScelto(p);
  const nome = arbitroPartita(p);
  const info = nome ? arbitri[nome] : null;
  const usato = fattoreUsato('cartellini', 'arbitro') || fattoreUsato('falli', 'arbitro');
  let dettagli = '';
  if (nome && info) {
    const effetti = Object.entries(info.f || {}).map(([s, f]) => `${esc(S.dati.statistiche[s].toLowerCase())} ${variazioneNeutra(f)}`).join(', ');
    dettagli = `<p><b>${esc(nome)}</b>: ${info.n} partite nei dati (${info.comp.map(x => esc(S.dati.competizioni[x] || x)).join(', ')}), ultima il ${esc(fmtDataBreve.format(new Date(info.ultima)))}.
      Media a partita: <b>${num1(info.cart)}</b> cartellini e <b>${num1(info.falli)}</b> falli.${effetti ? ` Effetto stimato: ${effetti}.` : ''}</p>`;
  } else if (nome) {
    dettagli = `<p><b>${esc(nome)}</b>: non ho partite di questo arbitro nei dati, quindi il suo effetto è considerato neutro.</p>`;
  }
  const ordine = Object.keys(arbitri).sort((a, b) => {
    const pa = arbitri[a].comp.includes(p.comp) ? 0 : 1, pb = arbitri[b].comp.includes(p.comp) ? 0 : 1;
    return pa - pb || a.localeCompare(b);
  });
  const scelta = p.arb && !scelto
    ? `<p>Designato: <b>${esc(p.arb)}</b> (fonte ESPN).</p>`
    : `<div class="riga-filtri"><input class="campo" id="sceltaArbitro" list="listaArbitri" autocomplete="off" placeholder="Scrivi o scegli l'arbitro designato…" value="${esc(scelto || '')}">
        ${scelto ? '<button class="btn-chiudi" id="togliArbitro">Rimuovi</button>' : ''}</div>
       <datalist id="listaArbitri">${ordine.map(a => `<option value="${esc(a)}">`).join('')}</datalist>`;
  return `<div class="box"><h3>Arbitro</h3>${scelta}${dettagli}
    <p class="nota">${usato
      ? 'Le probabilità di cartellini e falli tengono conto dell\'arbitro scelto. ESPN non pubblica più le designazioni (le ultime sono di settembre 2026): inseriscilo quando viene annunciato, di solito 1-2 giorni prima della partita.'
      : 'La verifica sulle partite passate non ha mostrato vantaggi usando l\'arbitro: i suoi dati sono solo informativi.'}</p></div>`;
}

function righeMercati(p) {
  const sotto = new Map();
  for (const [k, pr] of p.m) {
    const info = infoMercato(k);
    if (info.g !== S.gruppoDettaglio) continue;
    if (!sotto.has(info.s)) sotto.set(info.s, []);
    sotto.get(info.s).push([k, pr, info]);
  }
  let html = '';
  for (const [nome, righe] of sotto) {
    if (S.ordinaProb) righe.sort((a, b) => b[1] - a[1]);
    html += `<div class="sottogruppo">${esc(nome)}</div>`;
    for (const [k, pr, info] of righe) html += rigaMercato(p, k, pr, info);
  }
  return html;
}

const eMobile = () => window.matchMedia('(max-width: 719px)').matches;

function rigaMercato(p, k, pr, info) {
  const chiave = chiaveQuota(p.id, k);
  const q = S.quote[chiave] || {};
  const esito = p.esiti && k in p.esiti ? (p.esiti[k] ? ' <span class="esito-ok" title="uscito">✓</span>' : ' <span class="esito-ko" title="non uscito">✗</span>') : '';
  // su telefono le caselle delle quote compaiono toccando la riga (o se ci sono già quote)
  const conInput = S.mostraQuote && (!eMobile() || S.espansi.has(k) || q.sisal || q.eplay);
  const apribile = S.mostraQuote && !conInput;
  const inputs = conInput ? '<div class="quote-riga">' + Object.entries(BOOK).map(([b, nome]) => {
    const ev = valoreAtteso(pr, q[b]);
    const cls = ev == null ? '' : ev >= 0.02 ? 'buona' : ev < 0 ? 'scarsa' : '';
    return `<label class="q-input ${b}"><span>${nome}</span><input inputmode="decimal" autocomplete="off" data-k="${esc(k)}" data-book="${b}" value="${q[b] ? q[b].toFixed(2) : ''}" class="${cls}" placeholder="–"></label>`;
  }).join('') + cellaValore(p.id, k, pr) + '</div>' : '';
  return `<div class="mercato ${conInput ? 'con-quote' : ''} ${apribile ? 'apribile' : ''}" data-k="${esc(k)}">
    <div class="m-nome">${esc(info.l)}${esito}${apribile ? ' <span class="matita" aria-hidden="true">✎</span>' : ''}</div>
    <div class="m-prob num"><span>${pct(pr)}</span><div class="bar"><i style="width:${(pr * 100).toFixed(1)}%"></i></div></div>
    <div class="m-equa num">${quotaEqua(pr)}<small>q. equa</small>${p.mq && k in INDICE_MERCATO && p.mq.media[INDICE_MERCATO[k]] ? `<small title="Quota media dei bookmaker">media ${p.mq.media[INDICE_MERCATO[k]].toFixed(2)}</small>` : ''}</div>
    ${inputs}
  </div>`;
}

function cellaValore(id, k, pr) {
  const v = migliorValore(id, k, pr);
  if (!v) return `<div class="ev" title="Inserisci una quota per vedere il valore"></div>`;
  const testo = `${v.ev >= 0 ? '+' : ''}${Math.round(v.ev * 100)}%`;
  return `<div class="ev ${v.ev >= 0 ? 'pos' : 'neg'}" title="Valore atteso con la quota migliore (${BOOK[v.book]})">${testo}</div>`;
}

/* ================================================================ vista Migliori */
function renderMigliori() {
  const lista = $('#listaMigliori');
  if (!S.dati) { lista.innerHTML = ''; return; }
  const giorni = partitePerGiorno();
  renderGiorni($('#giorniMigliori'), giorni);
  renderChipsComp($('#filtroCompMigliori'));
  opzioniSoglia($('#quotaMinMigliori'), S.quotaMinMigliori);
  $('#unoPerPartita').checked = S.unoPerPartita;
  $('#filtroGruppi').innerHTML = `<button class="chip ${S.gruppiMigliori.size === 0 ? 'attivo' : ''}" data-gruppo="*">Tutti i mercati</button>` +
    GRUPPI.map(g => `<button class="chip ${S.gruppiMigliori.has(g) ? 'attivo' : ''}" data-gruppo="${esc(g)}">${esc(g)}</button>`).join('');

  const partite = giorni.get(S.giorno) || [];
  let righe = [];
  for (const p of partite) {
    const c = candidati(p, S.quotaMinMigliori, S.gruppiMigliori);
    righe.push(...c.slice(0, S.unoPerPartita ? 1 : 5).map(([k, pr]) => ({ p, k, pr })));
  }
  righe.sort((a, b) => b.pr - a.pr);
  righe = righe.slice(0, 150);
  lista.innerHTML = `<div class="titolo-sezione">Pronostici più probabili · ${esc(S.giorno ? fmtGiornoLungo.format(new Date(partite[0]?.data || Date.now())) : '')}</div>` +
    (righe.length ? righe.map(rigaMigliore).join('') : `<div class="vuoto">Nessun pronostico con questi filtri.</div>`);

  // value bet con le quote inserite (tutti i giorni)
  const value = [];
  for (const p of S.dati.partite) {
    for (const [k, pr] of p.m) {
      const v = migliorValore(p.id, k, pr);
      if (v && v.ev > 0) value.push({ p, k, pr, v });
    }
  }
  value.sort((a, b) => b.v.ev - a.v.ev);
  $('#valueBet').innerHTML = value.length
    ? `<div class="titolo-sezione">Value bet dalle quote che hai inserito</div>` + value.map(rigaMigliore).join('')
    : '';
}

function rigaMigliore({ p, k, pr, v }) {
  const info = infoMercato(k);
  const val = v || migliorValore(p.id, k, pr);
  const esito = p.esiti && k in p.esiti ? (p.esiti[k] ? ' <span class="scost-ok">✓</span>' : ' <span class="scost-ko">✗</span>') : '';
  return `<button class="migliore" data-id="${p.id}" data-gruppo="${esc(info.g)}">
    <div class="match">${esc(S.dati.competizioni[p.comp])} · ${fmtOra.format(new Date(p.data))} · ${esc(nomeSquadra(p.casa))} – ${esc(nomeSquadra(p.ospite))}</div>
    <div><div class="mk">${esc(info.n)}${esito}</div>
      ${val ? `<div class="ev ${val.ev >= 0 ? 'pos' : 'neg'}" style="text-align:left">${BOOK[val.book]} ${val.q.toFixed(2)} → valore ${val.ev >= 0 ? '+' : ''}${Math.round(val.ev * 100)}%</div>` : ''}</div>
    <div class="pr num">${pct(pr)}<small>q. equa ${quotaEqua(pr)}</small></div>
  </button>`;
}

/* ================================================================ vista Affidabilità */
function renderAffidabilita() {
  const el = $('#affidabilita');
  const a = S.aff;
  if (!a) { el.innerHTML = `<div class="vuoto">La verifica del modello non è ancora disponibile.</div>`; return; }
  const e = a.esito_1x2;
  const migl = ((1 - e.log_loss_modello / e.log_loss_base) * 100).toFixed(1);
  const scarto = (prev, freq) => {
    if (prev == null) return '';
    const d = (freq - prev) * 100;
    const cls = Math.abs(d) <= 3 ? 'scost-ok' : 'scost-ko';
    return `<span class="${cls}">${d >= 0 ? '+' : ''}${d.toFixed(1)}</span>`;
  };
  const top = a.pronostico_top.map(r => `<tr><td>${r.quota_min === 1 ? 'nessuna' : '≥ ' + r.quota_min.toFixed(2)}</td><td class="num">${r.n}</td>
    <td class="num">${pct(r.prob_media)}</td><td class="num">${pct(r.frequenza)}</td><td class="num">${scarto(r.prob_media, r.frequenza)}</td></tr>`).join('');
  const perGruppo = a.pronostico_top_per_gruppo.map(r => `<tr><td>${esc(r.gruppo)}</td><td class="num">${r.n}</td>
    <td class="num">${pct(r.prob_media)}</td><td class="num">${pct(r.frequenza)}</td><td class="num">${scarto(r.prob_media, r.frequenza)}</td></tr>`).join('');
  const calib = Object.entries(a.calibrazione).map(([g, bins]) => `<details><summary><b>${esc(g)}</b></summary>
    <table class="dati"><tr><th>Probabilità prevista</th><th>Casi</th><th>Media prevista</th><th>Uscita davvero</th><th>Scarto</th></tr>
    ${bins.filter(b => b.n).map(b => `<tr><td>${Math.round(b.da * 100)}–${Math.round(b.a * 100)}%</td><td class="num">${b.n}</td><td class="num">${pct(b.prob_media)}</td><td class="num">${pct(b.frequenza)}</td><td class="num">${scarto(b.prob_media, b.frequenza)}</td></tr>`).join('')}
    </table></details>`).join('');

  el.innerHTML = `
    <div class="box testo"><h3>Come leggo questi numeri</h3>
      <p>Per ognuna delle ultime ${a.settimane} settimane il modello è stato ricalcolato usando <b>solo i dati precedenti</b>, poi le sue previsioni sono state confrontate con quello che è successo davvero (${a.partite} partite delle tue competizioni). Se il modello dice 70%, idealmente quell'evento deve uscire circa 70 volte su 100: lo "scarto" in punti percentuali misura quanto ci si allontana (verde = entro 3 punti).</p></div>
    <div class="kpi">
      <div><b class="num">${a.partite}</b><span>partite verificate</span></div>
      <div><b class="num">${pct(e.esito_piu_probabile_giusto)}</b><span>esito 1X2 più probabile indovinato</span></div>
      <div><b class="num">${migl}%</b><span>errore 1X2 più basso rispetto alle sole medie storiche</span></div>
    </div>
    <div class="box"><h3>Il "più probabile" di ogni partita</h3>
      <table class="dati"><tr><th>Quota equa minima</th><th>Partite</th><th>Prevista</th><th>Uscita</th><th>Scarto</th></tr>${top}</table>
      <p style="font-size:12px;color:var(--testo-3)">Scegliendo il massimo tra centinaia di mercati, la probabilità del "più probabile" tende a essere un po' ottimistica: tienine conto.</p></div>
    <div class="box"><h3>Il più probabile per tipo di mercato (quota ≥ 1.50)</h3>
      <table class="dati"><tr><th>Mercato</th><th>Partite</th><th>Prevista</th><th>Uscita</th><th>Scarto</th></tr>${perGruppo}</table></div>
    <div class="box"><h3>Calibrazione per mercato</h3>${calib}</div>
    <p style="font-size:12px;color:var(--testo-3)">Verifica del ${new Date(a.generato).toLocaleString('it-IT', { timeZone: TZ })}.</p>`;
}

/* ================================================================ vista Info */
function fattoriUsatiTesto() {
  const fu = S.dati?.modello?.fattori_usati;
  if (!fu) return '';
  const elenco = tipo => Object.entries(fu).filter(([, v]) => v[tipo]).map(([s]) => S.dati.statistiche[s].toLowerCase());
  const parti = [['casa', 'fattore casa'], ['forma', 'forma'], ['arbitro', 'arbitro']].map(([t, n]) => {
    const l = elenco(t);
    return `${n}: ${l.length ? l.join(', ') : 'nessuna statistica'}`;
  });
  return 'Attualmente in uso — ' + parti.join(' · ') + '.';
}
function renderInfo() {
  const st = ultimoStato || {};
  const indirizzi = (st.indirizzi || []).map(u => `<div class="link-tel">${esc(u)}</div>`).join('') || '<p>Indirizzo non disponibile.</p>';
  const mod = S.dati?.modello;
  const ultimo = st.ultimo ? new Date(st.ultimo).toLocaleString('it-IT', { timeZone: TZ }) : '—';
  const boxApertura = S.statico
    ? `<div class="box testo"><h3>Usarla come un'app</h3>
        <p>Questo è il sito online: funziona ovunque, anche senza PC acceso. Indirizzo:</p>
        <div class="link-tel">${esc(location.origin + location.pathname)}</div>
        <p>Dal menu del browser del telefono scegli <b>"Aggiungi a schermata Home"</b> (Android) o <b>Condividi → "Aggiungi alla schermata Home"</b> (iPhone).</p></div>`
    : `<div class="box testo"><h3>Aprire l'app sul telefono</h3>
        <p>Collega il telefono alla <b>stessa rete Wi-Fi</b> del PC (con l'app avviata sul PC) e apri nel browser:</p>${indirizzi}
        <p>Poi dal menu del browser scegli <b>"Aggiungi a schermata Home"</b> per averla come un'app.</p></div>`;
  const boxDati = S.statico
    ? `<div class="box testo"><h3>Dati</h3>
        <p>Ultimo aggiornamento: <b>${ultimo}</b>. I dati vengono ricalcolati automaticamente ogni 3 ore sui server di GitHub.</p>
        <button class="btn" id="btnAggiorna2">Controlla aggiornamenti</button></div>`
    : `<div class="box testo"><h3>Dati</h3>
        <p>Ultimo aggiornamento: <b>${ultimo}</b>. L'app si aggiorna da sola ogni 3 ore e ogni mattina finché è aperta sul PC.</p>
        <button class="btn" id="btnAggiorna2">Aggiorna adesso</button>
        ${st.log && st.log.length ? `<div class="log" style="margin-top:10px">${esc(st.log.join('\n'))}</div>` : ''}</div>`;
  const notaQuote = S.statico
    ? 'Sul sito online le quote che inserisci restano salvate solo su questo dispositivo.'
    : 'Vengono salvate e condivise tra PC e telefono collegati all\'app del PC.';
  $('#info').innerHTML = `${boxApertura}${boxDati}
    <div class="box testo"><h3>Come funziona</h3>
      <ul>
        <li><b>Fonte dati:</b> ESPN (calendario, risultati, tiri, tiri in porta, corner, falli, cartellini) per le 8 competizioni più altri 15 campionati usati solo per stimare meglio le squadre straniere e le neopromosse${mod ? ` — ${mod.partite_usate.toLocaleString('it-IT')} partite nel modello` : ''}.</li>
        <li><b>Modello:</b> per ogni statistica stima quanto ogni squadra produce (attacco) e quanto concede (difesa), tenendo conto della forza degli avversari affrontati e dando più peso alle partite recenti. Gol: Poisson con correzione per i punteggi bassi (Dixon-Coles) e una quota di stima dai tiri in porta. Corner, cartellini, tiri, parate, falli: distribuzione Binomiale Negativa.</li>
        <li><b>Quote di mercato:</b> per i campionati (non per le coppe europee) le quote medie dei bookmaker rilevate da football-data.co.uk vengono combinate con il modello: ${Math.round((S.dati?.modello?.mercato?.peso ?? 0.9) * 100)}% mercato e il resto modello per esito e gol, la combinazione più precisa nella verifica sulle partite passate. Gli altri mercati gol (multigol, goal/no goal, risultato esatto) vengono ricalcolati di conseguenza.</li>
        <li><b>Fattori aggiuntivi</b> (usati solo dove la verifica sulle partite passate mostra che migliorano le previsioni): rendimento in casa specifico di ogni squadra, forma delle ultime settimane, arbitro per cartellini e falli. ${fattoriUsatiTesto()}</li>
        <li><b>Quota equa</b> = 1 / probabilità. Se la quota del bookmaker è <b>più alta</b> della quota equa, la scommessa ha valore atteso positivo secondo il modello.</li>
        <li><b>Valore</b> = probabilità × quota − 1. Esempio: 60% a quota 1.85 → +11%.</li>
        <li><b>Quote Sisal ed eplay24:</b> i due siti bloccano la lettura automatica (protezione anti-bot), quindi le quote si inseriscono a mano nel dettaglio partita. ${notaQuote}</li>
      </ul></div>
    <div class="box testo"><h3>Da sapere</h3>
      <ul>
        <li>Le probabilità sono stime statistiche: non tengono conto di infortuni, squalifiche, turnover o motivazioni dell'ultimo minuto. Controlla sempre le formazioni.</li>
        <li>Il pronostico "più probabile" non è per forza quello che conviene: conta il confronto con la quota.</li>
        <li>Il bookmaker ha un margine su ogni quota: nessun modello garantisce di guadagnare. Gioca solo cifre che puoi permetterti di perdere.</li>
      </ul></div>`;
}

/* ================================================================ eventi */
function cambiaVista(v) {
  S.vista = v;
  document.querySelectorAll('#schede button').forEach(b => b.classList.toggle('attiva', b.dataset.vista === v));
  document.querySelectorAll('.vista').forEach(s => s.classList.toggle('attiva', s.id === 'vista-' + v));
  if (v === 'migliori') renderMigliori();
  if (v === 'partite') renderPartite();
  window.scrollTo(0, 0);
}

document.addEventListener('click', (ev) => {
  const t = ev.target;
  const tab = t.closest('#schede button');
  if (tab) return cambiaVista(tab.dataset.vista);
  if (t.closest('#btnAggiorna') || t.closest('#btnAggiorna2')) return avviaAggiornamento();
  if (t.closest('[data-chiudi]')) return chiudiDettaglio();
  if (t.closest('#togliArbitro')) {
    const p = S.dati.partite.find(x => x.id === S.aperta);
    salvaArbitro(p, null);
    renderDettaglio(p); renderPartite(); renderMigliori();
    toast('Arbitro rimosso');
    return;
  }

  const giorno = t.closest('[data-giorno]');
  if (giorno) { S.giorno = giorno.dataset.giorno; renderPartite(); renderMigliori(); return; }

  const comp = t.closest('[data-comp]');
  if (comp) {
    const tutte = Object.keys(S.dati.competizioni);
    if (comp.dataset.comp === '*') S.comps = new Set(tutte);
    else if (S.comps.size === tutte.length) S.comps = new Set([comp.dataset.comp]);
    else {
      S.comps.has(comp.dataset.comp) ? S.comps.delete(comp.dataset.comp) : S.comps.add(comp.dataset.comp);
      if (!S.comps.size) S.comps = new Set(tutte);
    }
    LS.set('comps', [...S.comps]);
    renderPartite(); renderMigliori();
    return;
  }

  const grMigl = t.closest('#filtroGruppi [data-gruppo]');
  if (grMigl) {
    const g = grMigl.dataset.gruppo;
    if (g === '*') S.gruppiMigliori.clear();
    else S.gruppiMigliori.has(g) ? S.gruppiMigliori.delete(g) : S.gruppiMigliori.add(g);
    LS.set('gruppiMigliori', [...S.gruppiMigliori]);
    renderMigliori();
    return;
  }

  const grDet = t.closest('#dettaglio [data-gruppo]');
  if (grDet) {
    S.gruppoDettaglio = grDet.dataset.gruppo;
    LS.set('gruppoDettaglio', S.gruppoDettaglio);
    renderDettaglio(S.dati.partite.find(x => x.id === S.aperta));
    return;
  }

  const riga = t.closest('.mercato.apribile');
  if (riga) {
    const k = riga.dataset.k;
    S.espansi.add(k);
    const p = S.dati.partite.find(x => x.id === S.aperta);
    const pr = p.m.find(x => x[0] === k)[1];
    riga.outerHTML = rigaMercato(p, k, pr, infoMercato(k));
    const nuova = document.querySelector(`#righeMercati .mercato[data-k="${CSS.escape(k)}"] input`);
    if (nuova) nuova.focus();
    return;
  }

  const card = t.closest('.partita, .migliore');
  if (card) return apriDettaglio(card.dataset.id, card.dataset.gruppo);
});

document.addEventListener('change', (ev) => {
  const t = ev.target;
  if (t.id === 'quotaMinPartite') { S.quotaMinPartite = +t.value; LS.set('quotaMinPartite', S.quotaMinPartite); renderPartite(); }
  if (t.id === 'quotaMinMigliori') { S.quotaMinMigliori = +t.value; LS.set('quotaMinMigliori', S.quotaMinMigliori); renderMigliori(); }
  if (t.id === 'unoPerPartita') { S.unoPerPartita = t.checked; LS.set('unoPerPartita', S.unoPerPartita); renderMigliori(); }
  if (t.id === 'optQuote' || t.id === 'optOrdina') {
    if (t.id === 'optQuote') { S.mostraQuote = t.checked; LS.set('mostraQuote', t.checked); }
    else { S.ordinaProb = t.checked; LS.set('ordinaProb', t.checked); }
    const p = S.dati.partite.find(x => x.id === S.aperta);
    $('#righeMercati').innerHTML = righeMercati(p);
  }
  if (t.id === 'sceltaArbitro') {
    const p = S.dati.partite.find(x => x.id === S.aperta);
    salvaArbitro(p, t.value.trim() || null);
    renderDettaglio(p);
    renderPartite();
    renderMigliori();
    toast(t.value.trim() ? 'Probabilità di cartellini e falli ricalcolate' : 'Arbitro rimosso');
    return;
  }
  if (t.matches('.q-input input')) {
    const p = S.dati.partite.find(x => x.id === S.aperta);
    const k = t.dataset.k, book = t.dataset.book;
    let v = parseFloat(t.value.replace(',', '.'));
    if (!(v > 1 && v < 1000)) { v = null; if (t.value.trim()) toast('Quota non valida: deve essere maggiore di 1'); t.value = ''; }
    else t.value = v.toFixed(2);
    salvaQuota(chiaveQuota(p.id, k), book, v);
    const pr = p.m.find(x => x[0] === k)[1];
    const ev2 = valoreAtteso(pr, v);
    t.className = ev2 == null ? '' : ev2 >= 0.02 ? 'buona' : ev2 < 0 ? 'scarsa' : '';
    const riga = t.closest('.mercato');
    riga.querySelector('.ev').outerHTML = cellaValore(p.id, k, pr);
    renderPartite();
    renderMigliori();
  }
});

$('#cerca').addEventListener('input', (ev) => { S.cerca = ev.target.value; renderPartite(); });
document.addEventListener('keydown', (ev) => { if (ev.key === 'Escape') chiudiDettaglio(); });
window.addEventListener('popstate', () => { if (S.aperta) chiudiDettaglio(true); });

async function avvio() {
  if (location.hostname.endsWith('github.io')) {
    S.statico = true;
  } else {
    try {
      const r = await fetch('api/stato', { cache: 'no-store' });
      S.statico = !r.ok || !(r.headers.get('content-type') || '').includes('json');
    } catch { S.statico = true; }
  }
  if (S.statico) {
    await controllaStatoStatico();
  } else {
    await caricaDati();
    controllaStato();
  }
}
avvio();
