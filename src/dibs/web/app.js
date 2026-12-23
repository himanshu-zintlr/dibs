import { hero } from '/hero.js';

const $ = s => document.querySelector(s);
const main = $('#main');
let S = null, pick = null, query = '', tab = '', from = '', stopHero = null, polling = 0, toastTimer = 0, onlyNew = false;
let opened = new Set(), site = 'linkedin', editing = null, busyDraft = 0;

// Everything from the internet goes in as text, never as markup.
function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'width') el.style.setProperty('--w', v);
    else if (k === 'value') el.value = v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  el.append(...kids.flat().filter(k => k != null && k !== false));
  return el;
}
const pill = (text, fn, go) => h('button', { type: 'button', class: go ? 'pill go' : 'pill', onclick: fn }, h('span', {}, text), go && h('i', { 'aria-hidden': 'true' }));

async function api(path, body) {
  let r;
  try { r = await fetch('/api/' + path, body ? { method: 'POST', headers: { 'X-Dibs': '1', 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}); }
  catch { throw new Error('dibs is not running. Start it again with: dibs ui'); }
  const data = await r.json();
  if (!r.ok) throw new Error(data.error || 'Something went wrong');
  return data;
}
function toast(text, undo) {
  const t = $('#toast');
  t.replaceChildren(h('span', {}, text), ...(undo ? [h('button', { type: 'button', onclick: () => { t.hidden = true; undo(); } }, 'Undo')] : []));
  t.hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.hidden = true; }, undo ? 7000 : 4500);
}
// Runs an action with its button switched off, and says so if it fails.
const act = fn => async e => {
  const b = e?.currentTarget; if (b) b.disabled = true;
  try { await fn(); } catch (err) { toast(err.message); } finally { if (b) b.disabled = false; }
};

const SITES = { linkedin: 'LinkedIn', reddit: 'Reddit', hubspot: 'HubSpot Community', hackernews: 'Hacker News', bluesky: 'Bluesky', stackexchange: 'Stack Exchange', quora: 'Quora', x: 'X', facebook: 'Facebook groups', threads: 'Threads', indiehackers: 'Indie Hackers', producthunt: 'Product Hunt', web: 'Web' };
const siteName = s => SITES[s] || s;
const oneLine = t => t.replace(/\s+/g, ' ').trim();
const title = l => (l.wants && l.wants[0].toUpperCase() + l.wants.slice(1)) || (oneLine(l.text).length > 110 ? oneLine(l.text).slice(0, 110) + '…' : oneLine(l.text));
const span = m => m == null ? '–' : m < 1 ? '<1 min' : m < 120 ? Math.round(m) + ' min' : m < 2880 ? (m / 60).toFixed(1) + ' h' : Math.round(m / 1440) + ' days';
const mins = d => (Date.now() - new Date(d)) / 60000;
const ago = d => { if (!d) return 'date unknown'; const m = mins(d); return m < 60 ? Math.max(0, Math.round(m)) + 'm ago' : m < 2880 ? Math.round(m / 60) + 'h ago' : Math.round(m / 1440) + 'd ago'; };
const pack = () => S.packs.find(p => p.name === S.pack) || S.packs[0];
const packLabel = p => p.company || p.sells;
const mine = () => S.leads.filter(l => l.pack === pack().name);
const waiting = l => l.status === 'new' && !l.doubt;
const fresh = () => mine().filter(waiting);
const when = l => l.created_at ? ago(l.created_at) : l.within ? 'in the last ' + l.within : 'date unknown';
// An old ask is not an ask for today, so those get their own group.
const old = l => l.created_at ? mins(l.created_at) > 45000 : l.within === 'year' || !!l.within && mins(l.found_at) > 45000;
const group = l => l.status === 'claimed' ? 'claimed' : l.doubt ? 'doubt' : l.stage === 'asking' && old(l) ? 'earlier' : l.stage;
// The groups, in plain words. This is what replaced the scores.
const STAGES = {
  asking: { name: 'Asking now', help: 'They want something like this today. Reply to these first.' },
  problem: { name: 'Has the problem', help: 'They describe the problem you solve, but have not asked for a product. Help first, then mention yours.' },
  maybe: { name: 'Worth a look', help: 'They do the kind of work you help with. A useful reply could start a conversation.' },
  earlier: { name: 'Asked earlier', help: 'They asked more than a month ago and may have chosen by now. Ask how it went, or check their latest posts first.' },
  claimed: { name: 'Replied', help: 'People you have already replied to.' },
  doubt: { name: 'Probably not', help: 'A second look says these are not buyers. If it got one wrong, press Keep.' },
};
const hasAI = () => S.provider !== 'free';
const people = n => `${n} ${n === 1 ? 'person' : 'people'}`;
const lastRun = name => S.runs[name];
// New means: found by the latest refresh.
const isNew = l => { const r = lastRun(l.pack); return waiting(l) && r?.kind === 'refresh' && l.found_at >= r.started_at; };
const newOnes = () => mine().filter(isNew);
const isDaily = name => S.daily.includes(name);
const looked = name => { const r = lastRun(name); return r ? 'Last checked ' + ago(r.started_at).replace(/^0m ago$/, 'just now') : 'Not checked yet'; };
const begin = (kind, name) => { S.job = { ...S.job, running: true, kind, pack: name, company: '', started: new Date().toISOString(), step: 'Starting', phase: kind === 'refresh' ? 'library' : 'search', result: null, error: '', swept: 0, read: 0, of: 0 }; };

async function refresh() { S = await api('state'); render(); if (S.job.running) poll(); }
async function poll() {
  if (polling) return; polling = 1;
  try {
    while (S.job.running) { live(); await new Promise(r => setTimeout(r, 1500)); S = await api('state'); }
    const j = S.job, r = j.result, view = route();
    if (!r && !j.error) return;
    if (j.kind === 'refresh' && !j.error && j.pack === S.pack && newOnes().length) { onlyNew = true; tab = from = query = ''; pick = null; }
    if (j.error) toast(j.error);
    else toast(r.leads ? `Done. ${r.leads} new ${r.leads === 1 ? 'person' : 'people'} found.` : 'Done. Nobody new this time.');
    if (view === 'find' && fresh().length) { tab = from = query = ''; pick = null; location.hash = '#/leads'; }
    else if (view === 'find' || !main.querySelector('.leads')) { if (view === 'find' || view === 'leads') render(); else bar(); }  // never redraw a page someone may be typing in
    else live();
  } catch (e) { toast(e.message); } finally { polling = 0; }
}
// While a hunt runs: update the numbers in place, without redrawing the page.
function live() { bar(); main.querySelector('.leads') ? leads.fill(true) : route() === 'find' && (main.querySelector('.hunting') ? hunting.fill() : S.job.running && render()); }
const route = () => { const v = location.hash.slice(2); return ({ radar: 'leads', '': S?.pack ? 'leads' : 'find' })[v] || v; };
const hunt = deep => act(async () => { await api('hunt', { pack: pack().name, deep }); begin('deep', pack().name); live(); poll(); });
// Who is new since last time? Works for any company, from any page.
const renew = name => act(async () => {
  await api('refresh', { pack: name });
  if (name !== S.pack) { await api('settings', { pack: name }); S.pack = name; tab = from = query = ''; pick = null; }
  onlyNew = false; begin('refresh', name); location.hash === '#/find' ? render() : location.hash = '#/find'; poll();
});
const daily = name => h('button', { type: 'button', class: 'switch', role: 'switch', 'aria-checked': String(isDaily(name)), onclick: act(async () => {
  const on = !isDaily(name); await api('daily', { pack: name, on }); S = await api('state');
  for (const b of main.querySelectorAll('.switch')) if (b.dataset.pack === name) b.setAttribute('aria-checked', String(on));
  toast(on ? 'On. dibs checks once a day while it is open, or as soon as you next open it.' : 'Off. Press Refresh whenever you like.'); }), 'data-pack': name }, h('i', { 'aria-hidden': 'true' }), 'Every day');

function bar() {
  const view = route(), l = $('#live'), n = $('#note'), c = S.pack ? fresh().length : 0;
  for (const a of document.querySelectorAll('#nav a')) { const on = a.hash === '#/' + view; a.classList.toggle('on', on); on ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'); }
  $('#count').textContent = c || '';
  l.hidden = !S.job.running || view === 'find'; l.lastElementChild.textContent = S.job.step || 'Working';
  document.title = c ? `(${c}) dibs` : 'dibs';
  const trouble = S.job.error || (S.job.result?.problems || []).join('. ');
  n.hidden = !(trouble || S.demo); n.classList.toggle('bad', !!S.job.error);
  n.textContent = trouble || 'Demo: these posts are made up, and nothing is saved.';
}

function render() {
  stopHero?.(); stopHero = null; bar();
  const view = route();
  main.replaceChildren((view === 'find' || !S.pack && !['settings', 'packs'].includes(view) ? find : { leads, patrol, packs, score, settings }[view] || leads)());
  const c = main.querySelector('canvas'); if (c) stopHero = hero(c);
}

function heroPage(...say) { return h('section', { class: 'hero' }, h('canvas', { 'aria-hidden': 'true' }), h('div', { class: 'say' }, say)); }

// The most costly mistake is hunting Google with the AI off, so say it where it matters and fix it in one press.
function aiOff() {
  const v = ['gemini', 'deepseek', 'claude'].find(p => S.ready[p]);
  if (hasAI() || S.demo) return null;
  const raw = S.pack && fresh().some(l => !l.ai);
  return h('section', { class: 'card warn' }, h('h3', {}, 'AI is off'), h('p', {}, 'Without it, most people found through Google are wrong: job ads, sellers and other topics. The daily check also skips Google until AI is on.'),
    h('div', { class: 'acts' }, v ? pill(`Turn on ${AIS[v].name}${raw ? ' and check this list' : ''}`, act(async () => { await api('settings', { provider: v }); S = await api('state'); raw ? await renew(pack().name)() : render(); }), true) : h('a', { class: 'pill', href: '#/settings' }, 'Open Settings')));
}

/* Find: type a company, watch it work */
function find() {
  if (S.job.running) return hunting();
  const box = h('input', { id: 'company', placeholder: S.ready.serper ? 'Company name or website' : 'Company website, like example.com', 'aria-label': 'Company name or website', autocomplete: 'off', onkeydown: e => { if (e.key === 'Enter') go.click(); } });
  const go = pill('Find people', act(async () => { await api('find', { company: box.value }); S.job = { ...S.job, running: true, company: box.value, step: 'Starting', phase: 'learn', result: null, error: '', swept: 0, read: 0, of: 0 }; render(); poll(); }), true);
  const missing = !hasAI() ? 'First, add an AI key. Gemini has a free plan.' : !S.ready.serper ? 'To search LinkedIn, Reddit, Quora, X and Facebook groups, add a free search key first.' : '';
  const used = p => p.custom || lastRun(p.name), ready = S.packs.filter(used), rest = S.packs.filter(p => !used(p));
  const open = p => act(async () => { await api('settings', { pack: p.name }); tab = from = query = ''; pick = null; onlyNew = false; await refresh(); location.hash = '#/leads'; });
  const mineCard = p => { const n = S.leads.filter(l => l.pack === p.name && waiting(l)).length, fresh = S.leads.filter(l => l.pack === p.name && isNew(l)).length;
    return h('section', { class: 'card company' }, h('div', {}, h('h3', {}, packLabel(p)), h('p', { class: 'dim small' }, p.company ? p.sells : 'Ready-made')),
      h('p', {}, people(n) + ' waiting', fresh > 0 && h('span', { class: 'tag asking' }, fresh + ' new')), h('p', { class: 'dim small' }, looked(p.name)),
      h('div', { class: 'acts' }, pill('See them', open(p)), pill('Refresh', renew(p.name)), daily(p.name))); };
  const card = p => { const n = S.leads.filter(l => l.pack === p.name && waiting(l)).length;
    return h('button', { type: 'button', class: 'pick', onclick: open(p) }, h('h3', {}, packLabel(p)), h('span', { class: 'dim small' }, p.company ? p.sells : 'Ready-made'), h('span', { class: 'small' }, n ? `${n} ${n === 1 ? 'person' : 'people'} waiting` : 'Not searched yet')); };
  return h('div', {}, heroPage(
    h('h1', {}, 'Who needs what you sell?'),
    h('p', { class: 'lead' }, 'Type a company. dibs finds people online who are asking for what it sells.'), box,
    h('div', { class: 'acts' }, go, missing && h('a', { class: 'pill', href: '#/settings' }, 'Open Settings')),
    h('p', { class: 'dim small' }, missing || `Aims for ${S.goal} people. Takes a few minutes and uses up to ${S.most_searches} Google searches.${S.credits == null ? '' : ` You have ${S.credits.toLocaleString('en')} left.`}`)),
    h('div', { class: 'page' }, aiOff(), ready.length > 0 && h('h2', {}, 'Your companies'), ready.length > 0 && h('div', { class: 'grid' }, ready.map(mineCard)),
      h('h2', {}, 'Or pick a market'), h('div', { class: 'grid' }, rest.map(card)), h('div', { class: 'acts' }, h('a', { class: 'pill', href: '#/packs' }, 'See or edit the searches'))));
}
const PHASES = [['learn', 'Learn what they sell'], ['write', 'Write the searches'], ['library', 'Check posts dibs already has'], ['open', 'Search the open sites'], ['think', 'Think of new searches'], ['google', 'Search LinkedIn, Reddit and the rest'], ['search', 'Search every site'], ['read', 'Read each post and keep the real ones']];
const STEPS = { refresh: ['library', 'open', 'think', 'google'], company: ['learn', 'write', 'search', 'read'], other: ['search', 'read'] };
function hunting() {
  const count = h('b', {}), note = h('p', { class: 'dim', role: 'status' }), track = h('div', { class: 'track' }, h('i')), sites = h('div', { class: 'chips' }), steps = h('ol', { class: 'steps' }), last = h('div', { class: 'just' }), art = h('canvas', { 'aria-hidden': 'true' });
  const renewing = S.job.kind === 'refresh';
  hunting.fill = () => {
    const j = S.job, all = !S.pack || j.phase === 'learn' || j.phase === 'write' ? [] : j.kind === 'refresh' ? fresh().filter(l => l.found_at >= j.started) : fresh(), at = PHASES.findIndex(p => p[0] === j.phase), by = {};
    for (const l of all) by[l.source] = (by[l.source] || 0) + 1;
    count.textContent = all.length;
    count.nextSibling.textContent = renewing ? ` new ${all.length === 1 ? 'person' : 'people'} so far` : ` of ${S.job.goal} people found`;
    track.hidden = renewing; track.firstChild.style.setProperty('--w', Math.min(100, all.length / S.job.goal * 100) + '%');
    note.textContent = j.of ? `Read ${j.read} of ${j.of} posts` : j.step + '…';
    sites.replaceChildren(...Object.entries(by).sort((a, b) => b[1] - a[1]).map(([s, n]) => h('span', {}, `${siteName(s)} ${n}`)));
    steps.replaceChildren(...PHASES.filter(p => STEPS[renewing ? 'refresh' : j.company ? 'company' : 'other'].includes(p[0])).map(p => { const i = PHASES.indexOf(p); return h('li', { class: i < at ? 'done' : i === at ? 'now' : '' }, p[1]); }));
    last.replaceChildren(...[...all].sort((a, b) => b.n - a.n).slice(0, 4).map(l => h('div', { class: 'peek' }, h('span', { class: 'tag ' + group(l) }, STAGES[group(l)].name), h('strong', {}, title(l)), h('small', { class: 'dim' }, siteName(l.source)))));
    see.hidden = !all.length; art.hidden = !!all.length;
  };
  const see = h('a', { class: 'pill', href: '#/leads' }, 'Start reading them');
  const page = h('div', { class: 'hunting' }, h('section', {}, h('h1', {}, count, ' '), renewing && h('p', { class: 'lead' }, `Checking who is new for ${packLabel(pack())}.`), track, sites, note, steps, h('div', { class: 'acts' }, see, pill('Stop here', act(async () => { await api('stop', {}); toast('Stopping. Everyone found so far is kept.'); })))), h('div', { class: 'side' }, art, last));
  hunting.fill();
  return page;
}

/* Leads */
const inTab = (l, t) => group(l) === t && (!onlyNew || isNew(l));
function shown() {
  const q = query.toLowerCase();
  return mine().filter(l => inTab(l, tab) && (!from || l.source === from) && (!q || (l.text + l.wants + l.fit).toLowerCase().includes(q)));
}
const firstTab = () => Object.keys(STAGES).find(t => mine().some(l => inTab(l, t))) || 'asking';
function switcher() {
  const s = h('select', { id: 'pack', class: 'big', 'aria-label': 'Show leads for', onchange: act(async () => { await api('settings', { pack: s.value }); tab = from = query = ''; pick = null; onlyNew = false; await refresh(); }) }, S.packs.map(p => h('option', { value: p.name }, packLabel(p).length > 48 ? packLabel(p).slice(0, 47) + '…' : packLabel(p))));
  s.value = pack().name; return s;
}
function leads() {
  if (!mine().length && !S.job.running) return heroPage(h('h1', {}, 'Nobody here yet.'), switcher(),
    h('p', { class: 'lead' }, `Look for people who need: ${pack().sells}.`),
    h('div', { class: 'acts' }, pill('Find people', hunt(true), true), h('a', { class: 'pill', href: '#/find' }, 'Try another company')));
  if (onlyNew && !newOnes().length) onlyNew = false;
  if (!tab || !mine().some(l => inTab(l, tab))) tab = firstTab();
  const tabs = h('div', { class: 'stages', role: 'group', 'aria-label': 'Groups' }), sites = h('div', { class: 'tabs sites', role: 'group', 'aria-label': 'Sites' }), help = h('p', { class: 'dim' });
  const rows = h('div', { class: 'list' }), detail = h('div', { class: 'detail' }), box = h('section', { class: 'radar' }, rows, detail);
  const search = h('input', { type: 'search', id: 'search', placeholder: 'Search these', 'aria-label': 'Search leads', value: query, oninput: e => { query = e.target.value; fill(); } });
  const again = pill('Refresh', renew(pack().name), true), more = pill('Dig deeper', hunt(true)), news = h('div', { class: 'news' });
  again.title = `Who is new since last time? Uses up to ${S.per_refresh} Google searches`; more.title = `Look further back for about 50 more. Uses up to ${S.most_searches} Google searches`;
  let drawn = null;
  const fill = quiet => {
    const all = mine(), here = all.filter(l => inTab(l, tab)), by = {};
    for (const l of here) by[l.source] = (by[l.source] || 0) + 1;
    if (from && !by[from]) from = '';
    more.hidden = again.hidden = S.job.running;
    if (onlyNew && !all.some(isNew)) onlyNew = false;
    const n = all.filter(isNew).length, r = lastRun(pack().name);
    news.replaceChildren(h('p', {}, S.job.running ? 'Looking for more people now…' : n ? h('strong', {}, people(n) + (n === 1 ? ' is' : ' are') + ' new. ') : r?.kind === 'refresh' && !r.error ? 'Nobody new waiting. ' : '', h('span', { class: 'dim' }, looked(pack().name) + '.')),
      ...(n ? [h('button', { type: 'button', class: 'pill', 'aria-pressed': String(onlyNew), onclick: () => { onlyNew = !onlyNew; from = ''; pick = null; tab = firstTab(); fill(); } }, onlyNew ? 'Show everyone' : 'Show only new')] : []), daily(pack().name));
    tabs.replaceChildren(...Object.entries(STAGES).filter(([t]) => t !== 'doubt' || all.some(l => l.doubt)).map(([t, s]) => h('button', { type: 'button', class: t, 'aria-pressed': String(t === tab), onclick: () => { tab = t; from = ''; pick = null; fill(); } }, h('b', {}, String(all.filter(l => inTab(l, t)).length)), h('span', {}, s.name))));
    help.textContent = STAGES[tab].help;
    const names = Object.entries(by).sort((a, b) => b[1] - a[1]);
    sites.replaceChildren(...(names.length > 1 ? [['', 'All sites', here.length], ...names.map(([s, n]) => [s, siteName(s), n])] : []).map(([s, name, n]) => h('button', { type: 'button', 'aria-pressed': String(s === from), onclick: () => { from = s; pick = null; fill(); } }, `${name} ${n}`)));
    const ls = shown();
    if (!ls.some(l => l.n === pick)) { pick = ls[0]?.n ?? null; box.classList.remove('open'); }
    const top = rows.scrollTop;
    rows.replaceChildren(...ls.map(l => h('button', { type: 'button', class: 'row ' + l.stage + (l.n === pick ? ' on' : ''), 'aria-current': l.n === pick ? 'true' : null,
      onclick: () => { pick = l.n; box.classList.add('open'); fill(); if (innerWidth <= 860) scrollTo(0, 0); } },
      h('strong', {}, isNew(l) && !onlyNew && h('span', { class: 'dot' }, 'New'), title(l)), (l.doubt || l.fit) && h('span', { class: 'fit' }, l.doubt || l.fit), h('small', {}, `${siteName(l.source)} · ${when(l)}`))),
      ...(ls.length ? [] : [h('p', { class: 'dim card' }, query ? 'Nothing matches.' : tab === 'claimed' ? 'Reply to someone, then press I replied. They will show up here.' : 'Nobody in this group yet.')]));
    rows.scrollTop = top;
    const l = ls.find(x => x.n === pick);
    if (!quiet || drawn !== pick) detail.replaceChildren(...(l ? show(l, box) : []));  // a live update never touches the reply being typed
    drawn = pick;
  };
  leads.fill = fill; fill();
  return h('div', { class: 'leads' }, h('header', { class: 'head' }, h('div', {}, switcher(), pack().company && h('p', { class: 'dim' }, pack().sells)),
    h('div', { class: 'acts' }, again, more, h('a', { class: 'pill', href: '#/packs' }, 'Edit searches'), h('a', { class: 'pill', href: '/api/export.csv', download: 'dibs-leads.csv' }, 'Download'))),
    aiOff(), news, tabs, h('div', { class: 'under' }, help, search), sites, box);
}
async function mark(l, status) {
  const before = l.status;
  await api('status', { n: l.n, status });
  if (status === 'claimed') {
    const g = main.querySelector('.detail .ask'); g?.append(h('div', { class: 'stamp', 'aria-hidden': 'true' }, 'DIBS!'));
    if (g && !matchMedia('(prefers-reduced-motion: reduce)').matches) await new Promise(r => setTimeout(r, 900));
  }
  const order = shown(), at = order.findIndex(x => x.n === l.n), next = order[at + 1] || order[at - 1];
  S = await api('state'); pick = next?.n ?? null; main.querySelector('.leads') && mine().length ? leads.fill() : render(); bar();
  const undo = () => act(async () => { await api('status', { n: l.n, status: before }); pick = l.n; tab = before === 'claimed' ? 'claimed' : group({ ...l, status: 'new' }); await refresh(); })();
  toast(status === 'claimed' ? 'Dibs! Moved to Replied.' : status === 'dropped' ? 'Skipped.' : 'Moved back.', undo);
}
function show(l, box) {
  const done = l.status === 'claimed', keywords = !l.ai && l.why.map(w => w.match(/mentions (.*)$/)?.[1]).find(Boolean);
  const open = l.url && h('a', { class: 'pill go', href: l.url, target: '_blank', rel: 'noopener noreferrer' }, h('span', {}, 'Open the post'), h('i', { 'aria-hidden': 'true' }));
  return [
    h('button', { type: 'button', class: 'pill back', onclick: () => box.classList.remove('open') }, 'Back to list'),
    h('article', { class: 'glow ask ' + group(l) },
      h('div', {}, h('span', { class: 'tag' }, STAGES[group(l)].name), h('h1', {}, title(l)),
        h('p', { class: 'meta' }, `${siteName(l.source)}${l.author ? ' · ' + l.author : ''} · ${when(l)}${l.replies == null ? '' : ` · ${l.replies} ${l.replies === 1 ? 'reply' : 'replies'}`}`)),
      h('footer', {}, open, done ? pill('Undo replied', act(() => mark(l, 'new'))) : l.doubt ? pill('Keep', act(async () => { await api('keep', { n: l.n }); S = await api('state'); pick = null; leads.fill(); bar(); toast('Kept. Moved back to your list.'); })) : [pill('I replied', act(() => mark(l, 'claimed'))), pill('Skip', act(() => mark(l, 'dropped')))])),
    h('div', { class: 'two' },
      h('section', { class: 'card' }, h('h3', {}, 'What they wrote'), h('p', { class: 'post' }, l.text), l.replies == null && h('p', { class: 'dim small' }, 'This is a short preview. Open the post to read all of it.')),
      h('section', { class: 'card' }, h('h3', {}, l.doubt ? 'Why not' : 'Why them'), h('p', {}, l.doubt || l.fit || (keywords ? `They mention ${keywords}. Not checked by AI, so read it first.` : 'Read the post and decide for yourself.')),
        l.must_haves.length > 0 && h('div', { class: 'chips' }, l.must_haves.map(m => h('span', {}, m))))),
    reply(l),
    h('p', { class: 'dim small keys' }, h('kbd', {}, 'J'), ' ', h('kbd', {}, 'K'), ' next and previous   ', h('kbd', {}, 'O'), ' open   ', h('kbd', {}, 'R'), ' I replied   ', h('kbd', {}, 'S'), ' skip'),
  ];
}
function reply(l) {
  const write = pill(busyDraft === l.n ? 'Writing…' : l.draft ? 'Write another' : 'Write a reply for me', act(async () => {
    busyDraft = l.n; leads.fill();
    try { const d = await api('draft', { n: l.n }); l.draft = d; const now = S.leads.find(x => x.n === l.n); if (now) now.draft = d; } finally { busyDraft = 0; if (pick === l.n && main.querySelector('.leads')) leads.fill(); }
  }));
  write.disabled = busyDraft > 0;
  if (!l.draft) return h('section', { class: 'card' }, h('h3', {}, 'Your reply'),
    h('p', { class: 'dim' }, hasAI() ? 'Get a first draft, change what you like, and send it yourself. dibs never posts for you.' : 'Add an AI key in Settings to get a first draft here.'),
    h('div', { class: 'acts' }, hasAI() ? write : h('a', { class: 'pill', href: '#/settings' }, 'Open Settings')));
  const box = h('textarea', { id: 'reply', 'aria-label': 'Reply draft', value: l.draft.reply, oninput: e => { l.draft.reply = e.target.value; } });
  return h('section', { class: 'card' }, h('h3', {}, 'Your reply'), box,
    l.draft.gaps.length > 0 && h('p', { class: 'gaps' }, 'They asked about these, and dibs does not know your answer: ' + l.draft.gaps.join(', ') + '.'),
    h('div', { class: 'acts' }, pill(l.url ? 'Copy and open the post' : 'Copy', act(async () => { await navigator.clipboard.writeText(box.value); if (l.url) window.open(l.url, '_blank', 'noopener'); toast('Copied. Paste it, read it once more, then send.'); })), hasAI() && write));
}

/* Search by hand */
function patrol() {
  const links = h('div', { class: 'links' }), p = pack();
  const f = {
    text: h('textarea', { id: 'p-text', placeholder: 'Paste the whole post here' }), url: h('input', { id: 'p-url', type: 'url', placeholder: 'https://' }),
    hours: h('input', { id: 'p-hours', type: 'number', min: 0, step: 'any', value: 1 }), replies: h('input', { id: 'p-replies', type: 'number', min: 0, value: 0 }),
  };
  const tabs = h('div', { class: 'tabs' }, ['linkedin', 'reddit', 'hubspot'].map(s => h('button', { type: 'button', 'data-s': s, onclick: () => { site = s; load(); } }, siteName(s))));
  const load = act(async () => {
    for (const b of tabs.children) b.setAttribute('aria-pressed', b.dataset.s === site);
    const all = await api('patrol?pack=' + encodeURIComponent(p.name));
    links.replaceChildren(...all[site].map(x => h('a', { href: x.url, target: '_blank', rel: 'noopener noreferrer', class: opened.has(x.url) ? 'done' : '', onclick: e => { opened.add(x.url); e.currentTarget.classList.add('done'); } }, h('span', {}, x.phrase), h('span', { 'aria-hidden': 'true' }, '↗'))));
  });
  load();
  const save = pill('Add to leads', act(async () => {
    const r = await api('add', { pack: p.name, text: f.text.value, url: f.url.value, hours_ago: f.hours.value, replies: f.replies.value, source: site });
    if (!r.lead) return toast('The AI thinks this is not a work buyer, so nothing was saved.');
    pick = r.lead.n; tab = group(r.lead); from = query = ''; S = await api('state'); location.hash = '#/leads'; toast('Added to your leads.');
  }), true);
  return h('div', { class: 'page' }, h('h1', {}, 'Search by hand'),
    h('p', { class: 'lead' }, 'Optional. Open a search in your own browser, and if you spot someone dibs missed, paste the post here.'),
    h('div', { class: 'two' }, h('section', { class: 'card' }, h('h3', {}, 'Searches for: ' + p.sells), tabs, links),
      h('section', { class: 'card' }, h('h3', {}, 'Found one?'), h('label', {}, 'The post', f.text), h('label', {}, 'Link to it', f.url),
        h('div', { class: 'two' }, h('label', {}, 'Hours since posted', f.hours), h('label', {}, 'Replies so far', f.replies)), h('div', { class: 'acts' }, save))));
}

/* Searches (packs) */
const LISTS = [['nouns', 'What buyers call it', 'Everyday names, like data vendor or lead list. dibs builds searches from these.'], ['rivals', 'Rivals', 'People unhappy with these are your best leads.'], ['google', 'Extra Google searches', 'Written for this company. Each one uses a search credit.'], ['queries', 'Open site searches', 'For Hacker News, Bluesky and Stack Exchange. Up to 8.'], ['need', 'Must mention one of', 'Only for open sites, and when AI is off.'], ['boost', 'Better if it mentions', 'Your niche: places, industries, sizes.'],
  ['exclude', 'Skip if it mentions', 'Words that mean something else.'], ['patrol', 'Search by hand', 'Searches you open yourself on LinkedIn.']];
function packs() {
  if (editing) return editor();
  return h('div', { class: 'page' }, h('h1', {}, 'Searches'), h('p', { class: 'lead' }, 'What dibs looks for, for each company or market. The easy way to add one is to type a company on the Find page.'),
    h('div', { class: 'acts' }, pill('Write my own', () => { editing = { sells: '' }; render(); }), h('a', { class: 'pill', href: '#/patrol' }, 'Search by hand')),
    h('div', { class: 'grid' }, S.packs.map(p => h('div', { class: 'card' + (p.name === S.pack ? ' used' : '') }, h('h3', {}, packLabel(p)), p.company && h('p', { class: 'dim' }, p.sells),
      h('div', { class: 'chips' }, (p.nouns?.length ? p.nouns : p.need).slice(0, 7).map(t => h('span', {}, t))),
      h('div', { class: 'acts' }, p.name === S.pack ? h('strong', {}, 'In use') : pill('Use this', act(async () => { await api('settings', { pack: p.name }); tab = from = ''; await refresh(); })), pill(p.custom ? 'Edit' : 'Copy and edit', () => { editing = { ...structuredClone(p), name: p.custom ? p.name : 'my-' + p.name }; render(); }))))));
}
function editor() {
  const e = editing, name = h('input', { id: 'k-name', value: e.name || '', placeholder: 'my-product' });
  const sells = h('textarea', { id: 'k-sells', value: e.sells || '', placeholder: 'For example: payroll software for small companies in India' });
  const facts = h('textarea', { id: 'k-facts', value: e.facts || '', placeholder: 'For example: covers PF and ESI filings, starts at ₹999 a month, free 14-day trial' });
  const lists = h('div', { class: 'grid' });
  const draw = () => lists.replaceChildren(...LISTS.map(([k, label, hint]) => {
    e[k] ||= [];
    const chips = h('div', { class: 'chips' }), input = h('input', { id: 'k-' + k, 'aria-label': label, placeholder: 'Type and press Enter', onkeydown: ev => { if (ev.key === 'Enter') { ev.preventDefault(); add(); } }, onblur: () => add() });
    const add = () => { const v = input.value.trim(); if (v && !e[k].includes(v)) e[k].push(v); input.value = ''; put(); };
    const put = () => chips.replaceChildren(...e[k].map((t, i) => h('button', { type: 'button', title: 'Remove', onclick: () => { e[k].splice(i, 1); put(); } }, t)));
    put();
    return h('section', { class: 'card' }, h('h3', {}, label), h('p', { class: 'dim small' }, hint), chips, input);
  }));
  draw();
  const fill = pill('Fill it in with AI', act(async () => {
    toast('Thinking like your buyers…'); Object.assign(e, await api('suggest', { sells: sells.value })); draw(); toast('Done. Check the words, then save.');
  }), true);
  return h('div', { class: 'page' }, h('h1', {}, e.name ? 'Edit searches' : 'Your own searches'),
    h('div', { class: 'two' }, h('section', { class: 'card' }, h('label', {}, 'What do you sell?', sells), hasAI() ? h('div', { class: 'acts' }, fill) : h('p', { class: 'dim small' }, 'With an AI key in Settings, dibs can fill in everything below for you.')),
      h('section', { class: 'card' }, h('label', {}, 'Facts AI may use in replies (optional)', facts), h('label', {}, 'Name', name))),
    lists,
    h('div', { class: 'acts' }, pill('Save', act(async () => {
      await api('pack', { ...e, name: name.value || sells.value.split(/\s+/).slice(0, 4).join(' '), sells: sells.value, facts: facts.value }); editing = null; await refresh(); toast('Saved. Press Dig deeper on the Leads page to use it.');
    }), true), pill('Cancel', () => { editing = null; refresh().catch(x => toast(x.message)); })));
}

/* Scoreboard */
function score() {
  const s = S.stats, dead = S.leads.filter(waiting).filter(l => mins(l.found_at) > 72 * 60);
  const num = (n, label, hot) => h('div', { class: 'glow' + (hot ? '' : ' calm') }, h('b', {}, String(n)), h('span', {}, label));
  return h('div', { class: 'page' }, h('h1', {}, 'Scoreboard'), h('div', { class: 'nums' }, num(s.claimed, s.claimed === 1 ? 'person you replied to' : 'people you replied to', true), num(span(s.fastest), `fastest reply. Average: ${span(s.average)}`), num(s.streak, s.streak === 1 ? 'week in a row' : 'weeks in a row')),
    h('h2', {}, 'The graveyard'), h('p', { class: 'lead' }, 'People you did not reply to within three days.'),
    h('div', { class: 'grave' }, dead.length ? dead.map(l => h('div', {}, h('span', {}, title(l)), pill('Dig up', act(async () => { await api('settings', { pack: l.pack }); S = await api('state'); pick = l.n; tab = group(l); from = query = ''; location.hash = '#/leads'; })))) : h('p', { class: 'dim' }, 'Empty. Nice work.')));
}

/* Settings */
const AIS = { gemini: { name: 'Gemini', to: 'Google', where: 'aistudio.google.com/apikey' }, deepseek: { name: 'DeepSeek', to: 'DeepSeek', where: 'platform.deepseek.com' }, claude: { name: 'Claude', to: 'Anthropic' } };
function settings() {
  const ai = AIS[S.provider], keyed = ai?.where, has = S.ready[S.provider], field = S.provider + '_key';
  const key = h('input', { id: 'key', type: 'password', autocomplete: 'off', placeholder: has ? 'A key is saved. Paste a new one to replace it' : `Paste your ${ai?.name} key` });
  const serper = h('input', { id: 'serper', type: 'password', autocomplete: 'off', placeholder: S.ready.serper ? 'A key is saved. Paste a new one to replace it' : 'Paste your Serper key' });
  const choose = v => act(async () => { await api('settings', { provider: v }); await refresh(); });
  const opt = (v, name, text) => h('button', { type: 'button', class: 'pick', 'aria-pressed': String(S.provider === v), onclick: choose(v) }, h('h3', {}, name), h('span', { class: 'dim small' }, text));
  const result = h('p', { class: 'dim', role: 'status' });
  const test = pill('Test the AI', act(async () => { result.textContent = 'Asking it to tell a buyer from a vendor…'; try { const r = await api('test', {}); result.textContent = r.ok ? 'Works. It told the buyer from the vendor.' : 'It answered, but got the test wrong: ' + r.labels.join(', ') + '.'; } catch (e) { result.textContent = e.message; } }));
  const auto = h('select', { id: 'auto', onchange: act(async () => { await api('settings', { auto_minutes: +auto.value }); S.auto_minutes = +auto.value; toast('Saved.'); }) }, [[0, 'Never'], [60, 'Every hour'], [360, 'Every 6 hours']].map(([v, t]) => h('option', { value: v }, t)));
  auto.value = S.auto_minutes;
  return h('div', { class: 'page' }, h('h1', {}, 'Settings'), h('h2', {}, 'Who checks the posts?'),
    h('div', { class: 'grid' }, opt('free', 'Free rules', 'No key, no cost. In our test about 4 in 10 alerts were wrong, and on Google results most are.'), opt('gemini', 'Gemini (free plan)', 'Checks posts, drafts replies and builds packs, within a daily limit. In our test about 1 in 9 alerts were wrong. Can be slow when Google is busy, and Google may use what you send to improve its products.'), opt('deepseek', 'DeepSeek', 'Checks posts, drafts replies and builds packs. You pay DeepSeek for what you use. Accuracy not measured yet.'), opt('claude', 'Claude', 'Same jobs, with your Anthropic account. In our test about 1 in 7 alerts were wrong.')),
    keyed && h('section', { class: 'card' }, h('h3', {}, ai.name + ' key'),
      S.key_from_env.includes(S.provider) ? h('p', { class: 'dim' }, `Using the ${S.provider.toUpperCase()}_API_KEY set on this computer.`) : h('div', { class: 'acts' }, key, pill('Save key', act(async () => { if (!key.value.trim()) throw new Error('Paste a key first'); await api('settings', { [field]: key.value }); key.value = ''; await refresh(); toast('Saved on this computer.'); }), true), has && pill('Remove key', act(async () => { await api('settings', { [field]: '' }); await refresh(); toast('Removed.'); }))),
      h('p', { class: 'dim small' }, `The key is stored in a plain file in your .dibs folder and is only sent to ${ai.to}. Get one at ${ai.where}.`)),
    S.provider === 'claude' && h('section', { class: 'card' }, h('h3', {}, 'Claude account'), h('p', { class: 'dim' }, 'Close dibs, set ANTHROPIC_API_KEY or run ant auth login, then start it again. Needs the extra install: dibs-radar[ai].')),
    hasAI() && h('div', { class: 'acts' }, test, result),
    hasAI() && h('p', { class: 'dim small' }, `With AI on, the text of posts it checks and what you say you sell go to ${ai.to}. Everything else stays on this computer.`),
    h('h2', {}, 'Where should it look?'), h('section', { class: 'card' }, h('h3', {}, 'Google search key (optional)'),
      h('p', { class: 'dim' }, 'Lets dibs find posts on LinkedIn, Reddit, Quora, X and Facebook groups through Google. Without it, dibs searches Hacker News, Bluesky and Stack Exchange.'),
      S.key_from_env.includes('serper') ? h('p', { class: 'dim' }, 'Using the SERPER_API_KEY set on this computer.') : h('div', { class: 'acts' }, serper, pill('Save key', act(async () => { if (!serper.value.trim()) throw new Error('Paste a key first'); await api('settings', { serper_key: serper.value }); await refresh(); toast('Saved on this computer.'); }), true), S.ready.serper && pill('Remove key', act(async () => { await api('settings', { serper_key: '' }); await refresh(); toast('Removed.'); }))),
      h('p', { class: 'dim small' }, 'From serper.dev: 2,500 free searches, no card. A full hunt uses up to ' + S.most_searches + ', a daily refresh up to ' + S.per_refresh + '. ' + (S.credits == null ? '' : `You have ${S.credits.toLocaleString('en')} left. `) + 'The key is stored in a plain file in your .dibs folder and is only sent to Serper.')),
    h('h2', {}, 'How often should it look for new people?'), h('section', { class: 'card' }, h('h3', {}, 'Refresh every day'), h('p', { class: 'dim' }, `Once a day while dibs is open, or as soon as you next open it. Each one uses up to ${S.per_refresh} Google searches.`),
      h('div', { class: 'days' }, S.packs.filter(p => p.custom || lastRun(p.name)).map(p => h('div', {}, h('span', {}, packLabel(p)), daily(p.name))))),
    h('section', { class: 'card' }, h('label', {}, 'Also check the free sites', auto), h('p', { class: 'dim small' }, 'Hacker News, Bluesky and Stack Exchange, for the company you have open. Uses no Google searches.')),
    h('h2', {}, 'Use it from your own tools'), h('section', { class: 'card' }, h('p', { class: 'dim' }, 'dibs has its own API on this computer. Scripts and tools running here can read leads and search every post dibs has seen.'),
      h('div', { class: 'links' }, [['/api/v1/leads', 'Your leads'], ['/api/v1/posts?q=apollo', 'Search every post dibs has seen'], ['/api/v1/status', 'What it is doing now']].map(([u, t]) => h('a', { href: u, target: '_blank', rel: 'noopener' }, h('span', {}, t), h('span', { class: 'dim small' }, u))))));
}

addEventListener('hashchange', () => { if (!S) return; if (location.hash !== '#/packs') editing = null; render(); if (S.job.running) poll(); main.focus({ preventScroll: true }); scrollTo(0, 0); });
addEventListener('keydown', e => {
  if (e.ctrlKey || e.metaKey || e.altKey || e.repeat || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || !main.querySelector('.leads')) return;
  const ls = shown(), i = ls.findIndex(l => l.n === pick), l = ls[i], k = e.key.toLowerCase();
  if (k === 'j' || k === 'k') { const next = ls[i + (k === 'j' ? 1 : -1)]; if (next) { pick = next.n; leads.fill(); main.querySelector('.row.on')?.scrollIntoView({ block: 'nearest' }); } }
  else if (k === 'o' && l?.url) window.open(l.url, '_blank', 'noopener');
  else if (l?.status === 'new' && (k === 'r' || k === 's')) act(() => mark(l, k === 'r' ? 'claimed' : 'dropped'))();
});
refresh().catch(e => main.replaceChildren(h('div', { class: 'page' }, h('h1', {}, 'dibs could not start'), h('p', { class: 'lead' }, e.message))));
