'use strict';

// Same rule symbols and labels as the marketing site.
const presentation = {
  campaign_named: [24,'Name'],
  subject_present: [22,'Subject line'],
  body_present: [23,'Message'],
  wa_template_chosen: [6,'Template'],
  wa_template_active: [7,'Approval'],
  opt_in_not_bypassed: [8,'Opt-in'],
  dnd_not_bypassed: [9,'DND'],
  fc_not_ignored: [10,'Frequency'],
  unresolved_tokens: [12,'Body tokens'],
  unresolved_tokens_subject: [19,'Title tokens'],
  unrecognised_tokens: [15,'Token names'],
  personalisation_fallback: [13,'Fallback'],
  sms_length: [16,'SMS length'],
  push_title_length: [14,'Push title'],
  whatsapp_length: [18,'WhatsApp'],
  links_resolve: [25,'Links'],
  link_tokens_unresolved: [26,'Link tokens'],
  deeplink_lands_on_content: [27,'Deeplinks'],
  sms_promo_on_trans_route: [11,'SMS route'],
  email_preview_text_present: [21,'Preview'],
  email_subject_length: [17,'Email subject'],
  sms_unicode_cost: [20,'SMS cost'],
  brief_channel_matches: [0,'Channel'],
  brief_segment_matches: [1,'Audience'],
  brief_offer_matches: [2,'Offer'],
  brief_subject_matches: [3,'Subject'],
  brief_copy_matches: [4,'Copy'],
  brief_send_time_matches: [5,'Send time']
};

const $ = selector => document.querySelector(selector);
const content = $('#content');
const verdicts = { clean: 'Clean', blocked_findings: 'Blocked', advisory_only: 'Advisory only' };
const statuses = {
  passed: ['passed', 'Passed'], failed: ['failed', 'Failed'],
  could_not_verify: ['skip-cell', 'Couldn’t verify'], not_applicable: ['absent', 'Not applicable']
};
const channelNames = {push: 'Push', whatsapp: 'WhatsApp', sms: 'SMS', email: 'Email', inapp: 'In-app'};
const channelIcons = {push: 'bell', whatsapp: 'g18', sms: 'g16', email: 'g17', inapp: 'phone'};
const sentence = value => value ? value.charAt(0).toUpperCase() + value.slice(1) : '';
const number = n => n.toLocaleString('en-US');
const pad = n => String(n).padStart(2, '0');
const plural = (n, noun) => n + ' ' + noun + (n === 1 ? '' : 's');
const label = id => presentation[id]?.[1] ?? id;
const icon = id => '<svg class="icon" aria-hidden="true"><use href="#' + id + '"/></svg>';
const bag = '<span class="bag">' + icon('bag') + '</span>';
const datePart = (value, options) => new Date(value).toLocaleString('en-GB', {timeZone: 'Asia/Kolkata', ...options});
const day = (value, year = true) => datePart(value, {day:'numeric', month:'short', year:year ? 'numeric' : undefined});
const time = value => datePart(value, {hour:'2-digit', minute:'2-digit'});
const when = value => day(value) + ' · ' + time(value) + ' IST';
const channel = c => icon(channelIcons[c.channel] ?? 'g0') + (channelNames[c.channel] ?? esc(c.channel_label));
const esc = value => String(value ?? '').replace(/[&<>"']/g, c =>
  ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));
const display = text => esc(sentence(text));

async function get(path, sources, signal) {
  const url = '/api/workspace' + path;
  const sample = snapshot['GET ' + url];
  if (location.protocol !== 'file:') {
    const timeout = new AbortController();
    const cancel = () => timeout.abort();
    const timer = setTimeout(cancel, 6500);
    signal.addEventListener('abort', cancel);
    try {
      const response = await fetch(url, {signal: timeout.signal, headers: {Accept:'application/json'}});
      if (!response.ok) throw new Error('HTTP ' + response.status);
      const data = await response.json();
      const valid = path === '' ? data?.workspace && Array.isArray(data.runs) && data.totals?.by_verdict
        : path === '/rules' ? Array.isArray(data?.groups)
        : path === '/briefs' ? Array.isArray(data?.briefs)
        : data?.campaign && [data.checks, data.findings, data.not_verified].every(Array.isArray);
      if (!valid) throw new Error('Missing workspace data');
      sources.add('api');
      return data;
    } catch (error) {
      if (signal.aborted) throw error;
      console.warn('Could not load ' + url, error);
    } finally {
      clearTimeout(timer);
      signal.removeEventListener('abort', cancel);
    }
  }
  if (!sample) throw new Error('No saved response for ' + url);
  sources.add('sample');
  return sample;
}

function preview(c, shop) {
  const isChat = ['sms', 'whatsapp'].includes(c.channel);
  const heading = c.subject ? '<strong>' + esc(c.subject) + '</strong>' : '';
  const previewText = c.preview ? '<p class="muted">' + esc(c.preview) + '</p>' :
    c.channel === 'email' ? '<p class="muted">No preview text</p>' : '';
  return `<figure class="preview">
    <div class="stage ${esc(c.channel)}">
      <div class="message">
        <div class="sender">${bag}${esc(shop)}<span>${channel(c)}</span></div>
        ${isChat ? '' : heading}${previewText}<p class="copy">${esc(c.body)}</p>
      </div>
    </div>
    <figcaption>
      ${isChat && c.subject ? '<div><small>Subject</small>' + esc(c.subject) + '</div>' : ''}
      <div><small>Audience</small>${display(c.audience)} · ${number(c.audience_count)}</div>
      <div><small>Send time</small>${when(c.send_at)}</div>
    </figcaption>
  </figure>`;
}

function finding(f) {
  const e = f.evidence || {};
  const compare = e.brief_says != null && e.campaign_says != null;
  return `<article class="finding">
    <h3>${icon('g' + presentation[f.rule_id]?.[0])}${esc(label(f.rule_id))}
      <span class="severity ${esc(f.severity)}">${display(f.severity)} severity</span>
    </h3>
    <p>${display(f.message)}</p>
    ${compare ? `<dl class="evidence ${f.rule_id === 'brief_offer_matches' ? 'offer' : ''}">
      <div><dt>Brief</dt><dd>${esc(e.brief_says)}</dd></div>
      <div><dt>Campaign</dt><dd>${esc(e.campaign_says)}</dd></div>
    </dl>` : ''}
    <div class="fix"><b>Fix it in</b> ${f.fix_in ? esc(f.fix_in) : 'Not specified'}</div>
  </article>`;
}

function gaps(checks) {
  return `<section class="gaps"><h2><i class="skip-cell"></i>Couldn’t verify <sup>${checks.length}</sup></h2>
    <dl>${checks.map(c => `<div><dt>${esc(label(c.rule_id))}</dt><dd>${display(c.reason)}</dd></div>`).join('')}</dl>
  </section>`;
}

function breakdown(run, rules) {
  const groups = rules.groups.map(g => ({question:g.question, checks:run.checks.filter(c => c.group === g.group)}));
  const rest = run.checks.filter(c => !rules.groups.some(g => g.group === c.group));
  if (rest.length) groups.push({question:'Other checks', checks:rest});
  const lookup = new Map(rules.groups.flatMap(g => g.checks.map(c => [c.rule_id, c.plain])));
  const cells = groups.flatMap((g, group) => g.checks.map(c => ({...c, group, plain:lookup.get(c.rule_id)})));
  const counts = Object.fromEntries(Object.keys(statuses).map(key => [key, cells.filter(c => c.status === key).length]));
  const first = cells.findIndex(c => c.status === 'failed' || c.status === 'could_not_verify');
  const start = Math.max(0, first);
  const detail = index => {
    const cell = cells[index];
    const message = run.findings.find(f => f.rule_id === cell.rule_id)?.message
      ?? run.not_verified.find(c => c.rule_id === cell.rule_id)?.reason;
    return `<b>${pad(index+1)} · ${esc(label(cell.rule_id))} · ${statuses[cell.status][1]}</b>
      <p>${message ? display(message) : 'Rule · ' + display(cell.plain)}</p>`;
  };
  let end = 0;
  const markup = `<aside class="breakdown">
    <div class="section-title"><h2>${cells.length} checks</h2><a href="#/checks">See rules ${icon('arrow')}</a></div>
    <div class="panel">
      <div class="board" role="group" aria-label="Check results by question">
        ${cells.map((c, i) => `<button class="square ${statuses[c.status][0]}" data-group="${c.group}"
          aria-label="${i+1}. ${display(groups[c.group].question)} ${esc(label(c.rule_id))}. ${statuses[c.status][1]}"
          aria-pressed="${i === start}"><span>${pad(i+1)}</span></button>`).join('')}
      </div>
      <div class="legend">${Object.entries(statuses).map(([key,[style,name]]) =>
        `<div><i class="${style}"></i>${name} <b>${counts[key]}</b></div>`).join('')}</div>
      <div class="detail" aria-live="polite">${detail(start)}</div>
      <div class="questions">${groups.map((g, i) => {
        const from = end + 1;
        end += g.checks.length;
        return `<button data-index="${from-1}" data-group="${i}"><small>${pad(from)}–${pad(end)}</small>
          ${display(g.question)}${icon('chevron')}</button>`;
      }).join('')}</div>
    </div>
  </aside>`;
  function bind() {
    const squares = [...document.querySelectorAll('.square')];
    const questions = [...document.querySelectorAll('.questions button')];
    function select(index, highlight = false) {
      squares.forEach((node, i) => {
        node.setAttribute('aria-pressed', i === index);
        node.classList.toggle('related', highlight && cells[index].group === cells[i].group);
      });
      questions.forEach((node, i) => node.classList.toggle('chosen', i === cells[index].group));
      $('.detail').innerHTML = detail(index);
    }
    squares.forEach((node, i) => node.onclick = () => select(i));
    questions.forEach(node => {
      node.onclick = () => {
        const next = squares.findIndex((s, i) => s.dataset.group === node.dataset.group && i > 0 && squares[i-1].ariaPressed === 'true');
        select(next < 0 ? Number(node.dataset.index) : next, true);
      };
    });
    select(start);
  }
  return {markup, bind};
}

function result(run, rules, workspace) {
  const {campaign, verdict, findings, not_verified: missing} = run;
  const board = breakdown(run, rules);
  const status = verdicts[verdict];
  const blocked = verdict === 'blocked_findings';
  content.innerHTML = `<div class="breadcrumbs">
      <a href="#/runs">${icon('arrow')} Run history</a><small>${esc(run.id)}</small>
      <span>Checked by ${esc(run.checked_by)} · ${when(run.checked_at)}</span>
    </div>
    <div class="overview">
      <section>
        <div class="eyebrow">${display(campaign.name)}</div>
        <h1 class="verdict ${esc(verdict)}">${blocked ? '<span>' + icon('cross') + '</span>' : ''}${esc(status)}</h1>
        <div class="summary"><b>${plural(findings.length,'finding')}</b><a href="#unverified"><i class="skip-cell"></i>Couldn’t verify ${plural(missing.length,'check')}${icon('down')}</a></div>
        <p class="story">${display(run.story)}</p>
        <div class="match ${run.brief_matched ? '' : 'missing'}">
          <a href="#/brief">${icon('file')}${run.brief_matched ? 'Brief row found' : 'No matching brief row'}</a>
          <span>${display(run.brief_match_reason)}</span>
        </div>
        ${blocked ? '<p class="readonly">Waffled flagged the draft. It can’t stop a send in MoEngage.</p>' : ''}
      </section>
      ${preview(campaign,workspace.name)}
    </div>
    <div class="analysis">
      <div>
        <section class="findings"><h2>Findings <sup>${findings.length}</sup></h2>
          ${findings.map(finding).join('') || '<p>No findings in the checks that ran.</p>'}
        </section>
        <div id="unverified" tabindex="-1">${gaps(missing)}</div>
      </div>
      ${board.markup}
    </div>`;
  board.bind();
  return status + ' · ' + sentence(campaign.name);
}

let current;
async function route() {
  current?.abort();
  current = new AbortController();
  const {signal} = current;
  const sources = new Set();
  const load = path => get(path, sources, signal);
  const hash = location.hash || '#/';
  const id = /^#\/runs\/([a-zA-Z0-9_-]+)$/.exec(hash)?.[1];
  for (const link of document.querySelectorAll('nav a')) {
    if (link.hash === (id ? '#/runs' : hash)) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  content.innerHTML = '<p role="status">Loading workspace…</p>';
  $('#source').textContent = '';
  window.scrollTo({top:0,behavior:'instant'});
  try {
    const [home, rules, run, briefs] = await Promise.all([
      load(''), (id || hash === '#/checks') && load('/rules'),
      id && load('/runs/' + id), hash === '#/brief' && load('/briefs')
    ]);
    if (signal.aborted) return;
    $('#workspace').textContent = home.workspace.name;
    let title;
    if (id) title = result(run, rules, home.workspace);
    else if (hash === '#/' || hash === '#/runs') title = runList(home, hash === '#/');
    else if (hash === '#/brief') title = briefPage(briefs);
    else if (hash === '#/checks') title = checksPage(rules);
    else if (hash === '#/capture') title = capture(home);
    else throw new Error('Unknown page');
    document.title = title + ' · ' + home.workspace.name + ' · Waffled';
    if (sources.has('sample')) $('#source').textContent = sources.has('api') ? 'Some saved data' : 'Saved data';
  } catch (error) {
    if (signal.aborted) return;
    console.error(error);
    document.title = 'Page unavailable · Waffled';
    content.innerHTML = '<h1>Page unavailable</h1><p>This page couldn’t be loaded. <a class="link" href="#/runs">Back to run history</a></p>';
  }
  content.focus({preventScroll:true});
}

document.addEventListener('click', event => {
  const link = event.target.closest('a[href="#unverified"], a[href="#content"]');
  if (!link) return;
  event.preventDefault();
  $(link.hash).focus({preventScroll:true});
  $(link.hash).scrollIntoView();
});

// Summary grids describe totals only. Rule order belongs to the detail response.
function mini(counts) {
  const accessible = Object.entries(statuses).map(([key,[,name]]) => name + ' ' + Number(counts[key])).join(', ');
  return `<span class="mini" role="img" aria-label="${accessible}">${Object.entries(statuses)
    .map(([key,[style]]) => ('<span class="' + style + '"></span>').repeat(counts[key])).join('')}</span>`;
}

function row(run) {
  return `<a class="run" href="#/runs/${encodeURIComponent(run.id)}">
    <span class="campaign"><span class="channel-icon">${icon(channelIcons[run.channel] ?? 'g0')}</span>
      <span>${display(run.campaign_name)}<span class="sub">${channelNames[run.channel] ?? esc(run.channel_label)}</span></span>
    </span>
    <span class="checked">${esc(run.checked_by)}<span class="sub">${day(run.checked_at,false)} · ${time(run.checked_at)} IST</span></span>
    <span class="decision"><b class="${esc(run.verdict)}">${esc(verdicts[run.verdict])}</b>
      <span class="sub"><i class="skip-cell"></i>Couldn’t verify ${esc(run.counts.could_not_verify)}</span>
    </span>
    <span class="count">${esc(run.findings)}<span> ${run.findings === 1 ? 'finding' : 'findings'}</span></span>
    ${mini(run.counts)}${icon('arrow')}
  </a>`;
}

function totalsPanel(totals) {
  const drawings = [
    '<path fill="#fffef9" d="m14 11 33-5 6 44-33 5z"/><path fill="#f6c445" d="M19 14h33v43H19z"/><path d="M26 24h18M26 31h13M26 38h8"/><path fill="#fffef9" d="M38 44h20v16H38z"/><path d="m44 48 7 4-7 4z" fill="currentColor"/>',
    '<path fill="#fffef9" d="m8 18 31-9 12 41-31 9z"/><path fill="#fffef9" d="M20 10h32v42H20z"/><path d="M26 18h19M26 25h12"/><path fill="#b12a20" d="M40 31h13l9 9v12l-9 9H40l-9-9V40z"/><path stroke="#fffef9" stroke-width="3" d="m41 40 11 11m0-11L41 51"/>',
    '<path fill="#fffef9" d="M9 8h35v47H9z"/><path d="M16 16h21M16 23h13M16 30h9M16 37h7"/><path fill="#171714" d="m47 46 4-4 13 13-5 5-13-13z"/><circle cx="39" cy="35" r="17" fill="#f6c445"/><circle cx="39" cy="35" r="13" fill="#fffef9"/><path d="m33 41 12-12" stroke-width="2.5"/><circle cx="34" cy="30" r="2"/><circle cx="44" cy="40" r="2"/>'
  ];
  const items = [['Total runs', totals.runs], ['Blocked runs', totals.by_verdict.blocked_findings ?? 0], ['Findings caught', totals.findings]];
  return `<dl class="totals panel">${items.map(([name, count], i) =>
    `<div><dt>${name}</dt><dd>${number(count)}</dd>
      <svg aria-hidden="true" viewBox="0 0 72 68" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8">${drawings[i]}</svg>
    </div>`).join('')}</dl>`;
}

const filters = {verdict:'', channel:''};
function selectFilter(key, options) {
  return `<label>${sentence(key)}<select name="${key}"><option value="">All ${key}s</option>
    ${Object.entries(options).map(([value, name]) =>
      `<option value="${esc(value)}" ${filters[key] === value ? 'selected' : ''}>${esc(name)}</option>`).join('')}</select></label>`;
}

function runList(data, home) {
  const {workspace, totals} = data;
  const runs = [...data.runs].sort((a,b) => Date.parse(b.checked_at) - Date.parse(a.checked_at));
  const channels = Object.fromEntries(runs.map(r => [r.channel, channelNames[r.channel] ?? r.channel_label]));
  content.innerHTML = (home ? `
    <div class="welcome"><h1>Welcome to <em>${esc(workspace.name)}</em></h1>
      <p>The campaigns are made up. The checks are real.</p></div>
    ${totalsPanel(totals)}
    <div class="section-title recent"><h2>Recent runs</h2><a href="#/runs">View all runs ${icon('arrow')}</a></div>` :
    `<div class="history"><h1>Run history</h1>
      <div class="filters">${selectFilter('verdict',verdicts)}${selectFilter('channel',channels)}</div></div>
      <p class="filter-count" role="status"></p>`) + `
    <div class="list-head" aria-hidden="true"><span>Campaign</span><span>Checked by</span>
      <span>Verdict</span><span>Findings</span><span>Checks</span></div>
    <div class="rows"></div>
    <p class="list-note"><i class="skip-cell"></i>Couldn’t verify means a check lacked the information it needed. Open a run to see why.</p>`;
  function refresh() {
    const shown = home ? runs.slice(0, 4) : runs.filter(run =>
      Object.entries(filters).every(([key, value]) => !value || run[key] === value));
    if (!home) $('.filter-count').textContent = shown.length + ' of ' + plural(runs.length,'run');
    $('.rows').innerHTML = shown.map(row).join('') || '<p class="empty">No runs match these filters.</p>';
  }
  document.querySelectorAll('select').forEach(select => {
    select.onchange = () => {
      filters[select.name] = select.value;
      refresh();
    };
  });
  refresh();
  return home ? 'Home' : 'Run history';
}

function briefPage(data) {
  const headings = ['Campaign','Channel','Subject','Approved copy','Audience','Send time','Status'];
  content.innerHTML = `<div class="intro"><h1>Brief</h1><p>The signed-off campaign plan Waffled checks against.</p></div>` +
    data.briefs.map(b => `<section class="sheet">
      <div class="section-title"><h2>${esc(b.name)}</h2><small>Uploaded by ${esc(b.uploaded_by)} · ${when(b.uploaded_at)}</small></div>
      <div class="panel"><table aria-label="${esc(b.name)}"><thead><tr>${headings.map(h => '<th scope="col">' + h + '</th>').join('')}</tr></thead>
      <tbody>${b.rows.map(r => {
        const values = [display(r.campaign_name), '<span class="channel">' + channel(r) + '</span>',
          esc(r.subject) || 'No subject', esc(r.copy), display(r.audience), when(r.send_at),
          '<span class="approval">' + display(r.status) + '</span>'];
        return '<tr>' + values.map((value,i) => `<td data-label="${headings[i]}"><div>${value}</div></td>`).join('') + '</tr>';
      }).join('')}</tbody></table></div></section>`).join('');
  return 'Brief';
}

function checksPage(data) {
  let n = 0;
  content.innerHTML = `<div class="intro"><h1>${data.total} checks</h1>
    <p>Four questions, one fixed set of rules. No AI decides the result.</p></div>
    ${data.groups.map(group => `<section class="rules">
      <h2>${display(group.question)} <sup>${group.checks.length}</sup></h2>
      <div class="rule heading"><span>Rule</span><span>Severity</span><span>Channels</span></div>
      ${group.checks.map(check => `<div class="rule">
        <div><small>${pad(++n)}</small>${icon('g' + presentation[check.rule_id]?.[0])}<p>${display(check.plain)}</p></div>
        <span class="severity ${esc(check.severity)}">${display(check.severity)}</span>
        <span>${check.channels.map(key => channelNames[key] ?? esc(key)).join(', ') || 'All channels'}</span></div>`).join('')}
    </section>`).join('')}`;
  return 'Checks';
}

function capture(home) {
  const run = home.runs.find(r => r.channel === 'push' && r.verdict === 'blocked_findings') ?? home.runs[0];
  content.innerHTML = `<div class="intro"><h1>How capture works</h1>
    <p>Waffled reads the draft you have open in MoEngage.</p></div>
    <div class="capture">
      <ol>
        <li><h2>Open a campaign</h2><p>The Chrome extension watches the responses your MoEngage dashboard already loads. The draft stays in your browser.</p></li>
        <li><h2>Click <em>Check</em></h2><p>In this example, the extension sends nothing until you click Check. Waffled then compares the draft with the approved brief using 28 fixed rules.</p></li>
        <li><h2>Read the result</h2><p>The panel shows what failed and what Waffled couldn’t verify. The extension never clicks, edits or sends a campaign for you.</p></li>
      </ol>
      <figure><div class="drawing" role="img" aria-label="Illustration of a read-only Waffled panel beside a MoEngage campaign">
        <div class="browser-bar"><i></i><i></i><i></i>MoEngage</div>
        <div class="draft"><b>Campaign</b><div></div><div></div><div></div><div></div></div>
        <div class="extension panel">
          <div class="brand"><img alt="" src="mark.svg">waffled</div>
          ${run ? `<p>${display(run.campaign_name)}</p>
            <h2 class="${esc(run.verdict)}">${esc(verdicts[run.verdict])}</h2>
            ${mini(run.counts)}<b>${plural(run.findings,'finding')}</b>
            <span><i class="skip-cell"></i>Couldn’t verify ${plural(run.counts.could_not_verify,'check')}</span>` : ''}
        </div>
      </div><figcaption>Chrome extension · Panel illustration</figcaption></figure>
    </div>`;
  return 'How capture works';
}

window.addEventListener('hashchange', route);
route();
