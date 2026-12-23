import { hero } from '/hero.js';

const $ = s => document.querySelector(s);
const main = $('#main');
let S = null, pick = null, query = '', only = '', stopHero = null, polling = 0, toastTimer = 0;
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

const SITES = { linkedin: 'LinkedIn', reddit: 'Reddit', hubspot: 'HubSpot Community', hackernews: 'Hacker News', bluesky: 'Bluesky', stackexchange: 'Stack Exchange' };
const siteName = s => SITES[s] || s;
const oneLine = t => t.replace(/\s+/g, ' ').trim();
const title = l => l.wants || (oneLine(l.text).length > 110 ? oneLine(l.text).slice(0, 110) + '…' : oneLine(l.text));
const span = m => m == null ? '–' : m < 1 ? '<1 min' : m < 120 ? Math.round(m) + ' min' : m < 2880 ? (m / 60).toFixed(1) + ' h' : Math.round(m / 1440) + ' days';
const mins = d => (Date.now() - new Date(d)) / 60000;
const ago = d => { const m = mins(d); return m < 60 ? Math.max(0, Math.round(m)) + 'm ago' : m < 2880 ? Math.round(m / 60) + 'h ago' : Math.round(m / 1440) + 'd ago'; };
const pack = () => S.packs.find(p => p.name === S.pack) || S.packs[0];
const packLabel = p => p.sells;
const fresh = () => S.leads.filter(l => l.status === 'new');
const hasAI = () => S.provider !== 'free';

async function refresh() { S = await api('state'); render(); if (S.job.running) poll(); }
async function poll() {
  if (polling) return; polling = 1;
  try {
    while (S.job.running) { bar(); await new Promise(r => setTimeout(r, 1200)); S = await api('state'); }
    const j = S.job;
    if (j.error) toast(j.error);
    else if (j.result) toast(`${j.result.swept} posts read, ${j.result.leads} new ${j.result.leads === 1 ? 'lead' : 'leads'}.` + (j.result.problems.length ? ' Skipped: ' + j.result.problems.join('; ') : ''));
    const view = location.hash.slice(2) || 'radar';
    if (view === 'radar' || view === 'score') render(); else bar();  // never redraw a page someone may be typing in
  } catch (e) { toast(e.message); } finally { polling = 0; }
}
const hunt = days => act(async () => { await api('hunt', { pack: pack().name, days }); S.job.running = true; S.job.step = 'Searching'; bar(); poll(); });

function bar() {
  const view = location.hash.slice(2) || 'radar', b = $('#hunt'), n = $('#note');
  for (const a of document.querySelectorAll('#nav a')) { const on = a.hash === '#/' + view; a.classList.toggle('on', on); on ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'); }
  b.disabled = S.job.running; b.classList.toggle('busy', S.job.running); b.hidden = !S.pack;
  b.firstElementChild.textContent = S.job.running ? S.job.step : 'Hunt now';
  document.title = fresh().length ? `(${fresh().length}) dibs` : 'dibs';
  n.hidden = !(S.job.error || S.demo); n.classList.toggle('bad', !!S.job.error);
  n.textContent = S.job.error || 'Demo: these posts are made up, and nothing is saved.';
}

function render() {
  stopHero?.(); stopHero = null; bar();
  const view = location.hash.slice(2) || 'radar';
  main.replaceChildren(!S.pack ? welcome() : ({ radar, patrol, packs, score, settings }[view] || radar)());
  const c = main.querySelector('canvas'); if (c) stopHero = hero(c);
}

function heroPage(...say) { return h('section', { class: 'hero' }, h('canvas', { 'aria-hidden': 'true' }), h('div', { class: 'say' }, say)); }

function welcome() {
  const box = h('textarea', { id: 'sells', placeholder: 'For example: payroll software for small companies in India', 'aria-label': 'What do you sell?' });
  return h('div', {}, heroPage(
    h('h1', {}, 'Someone just asked for what you sell.'),
    h('p', { class: 'lead' }, 'dibs finds the post. You reply first. Start by saying what you sell.'), box,
    h('div', { class: 'acts' }, pill('Set up my radar', () => { editing = { sells: box.value.trim() }; S.pack = S.packs[0].name; location.hash = '#/packs'; }, true))),
    h('div', { class: 'page' }, h('h2', {}, 'Or start with one of these'), h('div', { class: 'grid' }, S.packs.map(p =>
      h('button', { type: 'button', class: 'pick', onclick: act(async () => { await api('settings', { pack: p.name }); await refresh(); }) }, h('h3', {}, packLabel(p)), h('span', { class: 'dim small' }, 'Watches for ' + p.need.slice(0, 4).join(', ')))))));
}

/* Radar */
function shown() {
  const q = query.toLowerCase();
  return S.leads.filter(l => (only === 'claimed' ? l.status === 'claimed' : l.status === 'new' && (!only || l.pack === only)) && (!q || (l.text + l.wants + l.source).toLowerCase().includes(q)));
}
function radar() {
  if (!S.leads.length) return heroPage(
    h('h1', {}, 'Nobody on the radar yet.'),
    h('p', { class: 'lead' }, `Watching for people who need: ${pack().sells}. Real asks are rare on open sites, so look back a month, or go to Patrol for LinkedIn.`),
    h('div', { class: 'acts' }, pill('Hunt the last 30 days', hunt(30), true), h('a', { class: 'pill', href: '#/patrol' }, 'Patrol LinkedIn')));
  const list = h('div', {}), detail = h('div', { class: 'detail' }), box = h('section', { class: 'radar' }, list, detail);
  list.className = 'list';
  const search = h('input', { type: 'search', id: 'search', placeholder: 'Search leads', 'aria-label': 'Search leads', value: query, oninput: e => { query = e.target.value; fill(); } });
  const names = [...new Set(fresh().map(l => l.pack))];
  if (only && only !== 'claimed' && !names.includes(only)) only = '';
  const filter = h('select', { id: 'filter', 'aria-label': 'Show', onchange: e => { only = e.target.value; pick = null; fill(); } },
    h('option', { value: '' }, 'All open'), names.map(n => h('option', { value: n }, n)), h('option', { value: 'claimed' }, 'My dibs'));
  filter.value = only;
  const rows = h('div', { class: 'list' });
  list.append(h('div', { class: 'tools' }, search, filter), rows);
  const fill = () => {
    const ls = shown();
    if (!ls.some(l => l.n === pick)) { pick = ls[0]?.n ?? null; box.classList.remove('open'); }
    rows.replaceChildren(...ls.map(l => h('button', { type: 'button', class: 'row' + (l.score >= 75 ? ' hot' : '') + (l.n === pick ? ' on' : ''), 'data-n': l.n, 'aria-current': l.n === pick ? 'true' : null,
      onclick: () => { pick = l.n; box.classList.add('open'); fill(); if (innerWidth <= 860) scrollTo(0, 0); } },
      h('b', {}, String(l.score)), h('span', {}, h('strong', {}, title(l)), h('small', {}, `${siteName(l.source)} · ${ago(l.created_at)}`)))),
      ...(ls.length ? [] : [h('p', { class: 'dim card' }, only === 'claimed' ? 'No dibs called yet.' : 'Nothing matches.')]));
    const l = ls.find(x => x.n === pick);
    detail.replaceChildren(...(l ? show(l, box) : []));
  };
  radar.fill = fill; fill();
  return box;
}
async function mark(l, status) {
  const before = l.status;
  await api('status', { n: l.n, status });
  if (status === 'claimed') {
    const g = main.querySelector('.detail .glow'); g?.append(h('div', { class: 'stamp', 'aria-hidden': 'true' }, 'DIBS!'));
    if (g && !matchMedia('(prefers-reduced-motion: reduce)').matches) await new Promise(r => setTimeout(r, 900));
  }
  await refresh();
  const undo = () => act(async () => { await api('status', { n: l.n, status: before }); pick = l.n; await refresh(); })();
  toast(status === 'claimed' ? 'Dibs! It is yours. Go say hello.' : status === 'dropped' ? 'Dropped.' : 'Back on the radar.', undo);
}
function show(l, box) {
  const hot = l.score >= 75, mine = l.status === 'claimed';
  const why = l.why.map(w => w.match(/^\+(\d+) (.*)$/)).filter(Boolean);
  return [
    h('button', { type: 'button', class: 'pill back', onclick: () => box.classList.remove('open') }, 'Back to list'),
    h('article', { class: 'glow' + (hot ? '' : ' calm') },
      h('header', {}, h('div', {}, h('h1', {}, title(l)), h('p', { class: 'meta' }, `${siteName(l.source)}${l.author ? ' · ' + l.author : ''} · asked ${ago(l.created_at)} · ${l.replies} ${l.replies === 1 ? 'reply' : 'replies'}`)), h('span', { class: 'big', title: 'Score out of 100' }, String(l.score))),
      h('div', {}, h('footer', {}, mine ? h('strong', {}, `You called dibs ${span((new Date(l.claimed_at) - new Date(l.found_at)) / 60000)} after it was found.`) : pill('Call dibs', act(() => mark(l, 'claimed')), true),
          l.url && h('a', { class: 'pill', href: l.url, target: '_blank', rel: 'noopener noreferrer' }, 'Open post'),
          mine ? pill('Give it up', act(() => mark(l, 'new'))) : pill('Not for me', act(() => mark(l, 'dropped')))))),
    h('div', { class: 'two' },
      h('section', { class: 'card' }, h('h3', {}, 'What they wrote'), h('p', { class: 'post' }, l.text), l.must_haves.length > 0 && h('div', { class: 'chips' }, l.must_haves.map(m => h('span', {}, m)))),
      h('section', { class: 'card' }, h('h3', {}, 'Why this score'), h('div', { class: 'why' }, why.map(([, n, t]) => h('div', {}, h('span', {}, t), h('span', {}, '+' + n), h('i', { width: n / 40 * 100 + '%' })))))),
    reply(l),
    h('p', { class: 'dim small' }, h('kbd', {}, 'J'), ' ', h('kbd', {}, 'K'), ' move   ', h('kbd', {}, 'C'), ' call dibs   ', h('kbd', {}, 'X'), ' drop'),
  ];
}
function reply(l) {
  const write = pill(busyDraft === l.n ? 'Writing…' : l.draft ? 'Write another' : 'Draft a reply', act(async () => {
    busyDraft = l.n; radar.fill();
    try { l.draft = await api('draft', { n: l.n }); } finally { busyDraft = 0; if (pick === l.n && main.contains(document.querySelector('.radar'))) radar.fill(); }
  }));
  write.disabled = busyDraft > 0;
  if (!l.draft) return h('section', { class: 'card' }, h('h3', {}, 'Your reply'),
    hasAI() ? h('p', { class: 'dim' }, 'AI writes a first draft from the post and the facts in your pack. You edit it and send it yourself.') : h('p', { class: 'dim' }, 'Add an AI key in Settings to get a first draft here.'),
    h('div', { class: 'acts' }, hasAI() ? write : h('a', { class: 'pill', href: '#/settings' }, 'Open Settings')));
  const box = h('textarea', { id: 'reply', 'aria-label': 'Reply draft', value: l.draft.reply, oninput: e => { l.draft.reply = e.target.value; } });
  return h('section', { class: 'card' }, h('h3', {}, 'Your reply'), box,
    l.draft.gaps.length > 0 && h('p', { class: 'gaps' }, 'They asked for these, and your pack does not confirm them: ' + l.draft.gaps.join(', ') + '.'),
    h('div', { class: 'acts' }, pill('Copy', act(async () => { await navigator.clipboard.writeText(box.value); toast('Copied. Read it once more before you send it.'); })), hasAI() && write));
}

/* Patrol */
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
  const save = pill('Add to radar', act(async () => {
    const r = await api('add', { pack: p.name, text: f.text.value, url: f.url.value, hours_ago: f.hours.value, replies: f.replies.value, source: site });
    if (!r.lead) return toast('The AI thinks this is not a work buyer, so nothing was saved.');
    pick = r.lead.n; only = ''; query = ''; S = await api('state'); location.hash = '#/radar'; toast('On your radar.');
  }), true);
  return h('div', { class: 'page' }, h('h1', {}, 'Patrol'),
    h('p', { class: 'lead' }, 'Some sites do not allow bots, so you do the looking. Open a search, spot a real ask, copy it and paste it here.'),
    h('div', { class: 'two' }, h('section', { class: 'card' }, h('h3', {}, 'Searches for: ' + p.sells), tabs, links),
      h('section', { class: 'card' }, h('h3', {}, 'Found one?'), h('label', {}, 'The post', f.text), h('label', {}, 'Link to it', f.url),
        h('div', { class: 'two' }, h('label', {}, 'Hours since posted', f.hours), h('label', {}, 'Replies so far', f.replies)), h('div', { class: 'acts' }, save))));
}

/* Packs */
const LISTS = [['queries', 'Searches', 'What Hunt types into open sites. Up to 8.'], ['need', 'Must mention one of', 'Posts without any of these are ignored.'], ['boost', 'Better if it mentions', 'Your niche: places, industries, sizes.'],
  ['exclude', 'Skip if it mentions', 'Words that mean something else.'], ['patrol', 'Patrol searches', 'What you search on LinkedIn.']];
function packs() {
  if (editing) return editor();
  return h('div', { class: 'page' }, h('h1', {}, 'What are you selling?'), h('p', { class: 'lead' }, 'A pack tells dibs who your buyers are and how they ask. Hunt and Patrol use the one you pick.'),
    h('div', { class: 'acts' }, pill('Make my own pack', () => { editing = { sells: '' }; render(); }, true)),
    h('div', { class: 'grid' }, S.packs.map(p => h('div', { class: 'card' + (p.name === S.pack ? ' used' : '') }, h('h3', {}, packLabel(p)),
      h('div', { class: 'chips' }, p.need.slice(0, 7).map(t => h('span', {}, t)), p.need.length > 7 && h('span', {}, `+${p.need.length - 7}`)),
      h('div', { class: 'acts' }, p.name === S.pack ? h('strong', {}, 'In use') : pill('Use this pack', act(async () => { await api('settings', { pack: p.name }); await refresh(); }), true), pill(p.custom ? 'Edit' : 'Copy and edit', () => { editing = { ...structuredClone(p), name: p.custom ? p.name : 'my-' + p.name }; render(); }))))));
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
  return h('div', { class: 'page' }, h('h1', {}, e.name ? 'Edit pack' : 'Your own pack'),
    h('div', { class: 'two' }, h('section', { class: 'card' }, h('label', {}, 'What do you sell?', sells), hasAI() ? h('div', { class: 'acts' }, fill) : h('p', { class: 'dim small' }, 'With an AI key in Settings, dibs can fill in everything below for you.')),
      h('section', { class: 'card' }, h('label', {}, 'Facts AI may use in replies (optional)', facts), h('label', {}, 'Pack name', name))),
    lists,
    h('div', { class: 'acts' }, pill('Save pack', act(async () => {
      await api('pack', { ...e, name: name.value || sells.value.split(/\s+/).slice(0, 4).join(' '), sells: sells.value, facts: facts.value }); editing = null; await refresh(); toast('Saved. Hunt now uses this pack.');
    }), true), pill('Cancel', () => { editing = null; refresh().catch(x => toast(x.message)); })));
}

/* Scoreboard */
function score() {
  const s = S.stats, dead = fresh().filter(l => mins(l.found_at) > 72 * 60);
  const num = (n, label, hot) => h('div', { class: 'glow' + (hot ? '' : ' calm') }, h('b', {}, String(n)), h('span', {}, label));
  return h('div', { class: 'page' }, h('h1', {}, 'Scoreboard'), h('div', { class: 'nums' }, num(s.claimed, s.claimed === 1 ? 'lead you called dibs on' : 'leads you called dibs on', true), num(span(s.fastest), `fastest dibs. Average: ${span(s.average)}`), num(s.streak, s.streak === 1 ? 'week in a row' : 'weeks in a row')),
    h('div', { class: 'acts' }, h('a', { class: 'pill', href: '/api/export.csv', download: 'dibs-leads.csv' }, 'Download leads as CSV')),
    h('h2', {}, 'The graveyard'), h('p', { class: 'lead' }, 'Leads nobody called dibs on within three days.'),
    h('div', { class: 'grave' }, dead.length ? dead.map(l => h('div', {}, h('span', {}, title(l)), pill('Dig up', () => { pick = l.n; only = ''; query = ''; location.hash = '#/radar'; }))) : h('p', { class: 'dim' }, 'Empty. Nice work.')));
}

/* Settings */
function settings() {
  const key = h('input', { id: 'key', type: 'password', autocomplete: 'off', placeholder: S.ready.deepseek ? 'A key is saved. Paste a new one to replace it' : 'Paste your DeepSeek key' });
  const choose = v => act(async () => { await api('settings', { provider: v }); await refresh(); });
  const opt = (v, name, text) => h('button', { type: 'button', class: 'pick', 'aria-pressed': String(S.provider === v), onclick: choose(v) }, h('h3', {}, name), h('span', { class: 'dim small' }, text));
  const result = h('p', { class: 'dim', role: 'status' });
  const test = pill('Test the AI', act(async () => { result.textContent = 'Asking it to tell a buyer from a vendor…'; try { const r = await api('test', {}); result.textContent = r.ok ? 'Works. It told the buyer from the vendor.' : 'It answered, but got the test wrong: ' + r.labels.join(', ') + '.'; } catch (e) { result.textContent = e.message; } }));
  const auto = h('select', { id: 'auto', onchange: act(async () => { await api('settings', { auto_minutes: +auto.value }); S.auto_minutes = +auto.value; toast('Saved.'); }) }, [[0, 'Only when I press Hunt'], [60, 'Every hour'], [360, 'Every 6 hours'], [1440, 'Once a day']].map(([v, t]) => h('option', { value: v }, t)));
  auto.value = S.auto_minutes;
  return h('div', { class: 'page' }, h('h1', {}, 'Settings'), h('h2', {}, 'Who checks the posts?'),
    h('div', { class: 'grid' }, opt('free', 'Free rules', 'No key, no cost. In our test about 4 in 10 alerts were wrong.'), opt('deepseek', 'DeepSeek', 'Checks posts, drafts replies and builds packs. You pay DeepSeek for what you use. Accuracy not measured yet.'), opt('claude', 'Claude', 'Same jobs, with your Anthropic account. In our test about 1 in 7 alerts were wrong.')),
    S.provider === 'deepseek' && h('section', { class: 'card' }, h('h3', {}, 'DeepSeek key'),
      S.key_from_env ? h('p', { class: 'dim' }, 'Using the DEEPSEEK_API_KEY set on this computer.') : h('div', { class: 'acts' }, key, pill('Save key', act(async () => { if (!key.value.trim()) throw new Error('Paste a key first'); await api('settings', { deepseek_key: key.value }); key.value = ''; await refresh(); toast('Saved on this computer.'); }), true), S.ready.deepseek && pill('Remove key', act(async () => { await api('settings', { deepseek_key: '' }); await refresh(); toast('Removed.'); }))),
      h('p', { class: 'dim small' }, 'The key is stored in a plain file in your .dibs folder and is only sent to DeepSeek. Get one at platform.deepseek.com.')),
    S.provider === 'claude' && h('section', { class: 'card' }, h('h3', {}, 'Claude account'), h('p', { class: 'dim' }, 'Close dibs, set ANTHROPIC_API_KEY or run ant auth login, then start it again. Needs the extra install: dibs-radar[ai].')),
    hasAI() && h('div', { class: 'acts' }, test, result),
    hasAI() && h('p', { class: 'dim small' }, `With AI on, the text of posts it checks and what you say you sell go to ${S.provider === 'deepseek' ? 'DeepSeek' : 'Anthropic'}. Everything else stays on this computer.`),
    h('h2', {}, 'How often should it hunt?'), h('section', { class: 'card' }, h('label', {}, 'While dibs is open', auto), hasAI() && h('p', { class: 'dim small' }, 'Each hunt with new posts uses a little AI credit.')));
}

addEventListener('hashchange', () => { if (!S) return; if (location.hash !== '#/packs') editing = null; render(); main.focus({ preventScroll: true }); scrollTo(0, 0); });
addEventListener('keydown', e => {
  if (e.ctrlKey || e.metaKey || e.altKey || e.repeat || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || !main.querySelector('.radar')) return;
  const ls = shown(), i = ls.findIndex(l => l.n === pick), l = ls[i], k = e.key.toLowerCase();
  if (k === 'j' || k === 'k') { const next = ls[i + (k === 'j' ? 1 : -1)]; if (next) { pick = next.n; radar.fill(); main.querySelector('.row.on')?.scrollIntoView({ block: 'nearest' }); } }
  else if (l?.status === 'new' && (k === 'c' || k === 'x')) act(() => mark(l, k === 'c' ? 'claimed' : 'dropped'))();
});
$('#hunt').addEventListener('click', () => hunt(7)());
refresh().catch(e => main.replaceChildren(h('div', { class: 'page' }, h('h1', {}, 'dibs could not start'), h('p', { class: 'lead' }, e.message))));
