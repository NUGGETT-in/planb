const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const ext = path.resolve(__dirname, '../../extension');
const source = (file) => fs.readFileSync(path.join(ext, file), 'utf8');
const MOE = 'https://dashboard-01.moengage.com';
const SERVER = 'http://127.0.0.1:8321';
const clone = (value) => structuredClone(value);
function event() {
  const listeners = [];
  return { listeners, addListener: (fn) => listeners.push(fn),
    removeListener: (fn) => { const i = listeners.indexOf(fn); if (i >= 0) listeners.splice(i, 1); },
    emit: (...args) => Promise.all(listeners.map((fn) => fn(...args))) };
}
function storage() {
  const data = {}, onChanged = event();
  return { data, onChanged,
    get: async (keys) => clone(keys == null ? data : Object.fromEntries(
      (Array.isArray(keys) ? keys : [keys]).filter((key) => key in data).map((key) => [key, data[key]]))),
    set: async (values) => {
      const changes = {};
      for (const [key, value] of Object.entries(values)) {
        if (JSON.stringify(data[key]) === JSON.stringify(value)) continue;
        changes[key] = { oldValue: clone(data[key]), newValue: clone(value) };
        data[key] = clone(value);
      }
      if (Object.keys(changes).length) await onChanged.emit(changes);
    },
    remove: async (keys) => {
      const changes = {};
      for (const key of Array.isArray(keys) ? keys : [keys]) {
        if (!(key in data)) continue;
        changes[key] = { oldValue: data[key] }; delete data[key];
      }
      if (Object.keys(changes).length) await onChanged.emit(changes);
    },
  };
}
function harness(config) {
  const tabs = [{ id: 7, active: true, url: MOE + '/v4/campaigns/push/create/a' },
    { id: 8, url: SERVER + '/history' }, { id: 9, url: 'https://example.org' }];
  const scripts = new Map(), panelOptions = new Map(), injections = [], opens = [], messages = [], badge = new Map();
  const cookieJar = new Map(), cookieWrites = [];
  const chrome = {
    runtime: { getURL: (p) => 'chrome-extension://test/' + p,
      onStartup: event(), onInstalled: event(), onMessage: event() },
    sidePanel: { setOptions: async (o) => panelOptions.set(o.tabId || 'global', clone(o)),
      setPanelBehavior: async (o) => assert.equal(o.openPanelOnActionClick, false),
      open: async (o) => opens.push(o) },
    action: { onClicked: event(), enable: async () => {}, disable: async () => {},
      setBadgeBackgroundColor: async () => {}, setBadgeText: async (o) => badge.set(o.tabId, o.text) },
    tabs: { onUpdated: event(), onRemoved: event(), onActivated: event(),
      query: async (q) => clone(q.active ? tabs.filter((t) => t.active) : tabs),
      get: async (id) => clone(tabs.find((t) => t.id === id)),
      sendMessage: async (id, msg) => messages.push({ id, ...msg }),
      create: () => { throw Error('unexpected automatic navigation'); },
      reload: async () => { throw Error('unexpected reload'); } },
    scripting: {
      getRegisteredContentScripts: async () => clone([...scripts.values()]),
      registerContentScripts: async (items) => items.forEach((s) => scripts.set(s.id, clone(s))),
      unregisterContentScripts: async ({ ids }) => ids.forEach((id) => scripts.delete(id)),
      executeScript: async (o) => injections.push(clone(o)),
    },
    storage: { local: storage(), session: storage() },
    cookies: { onChanged: event(),
      get: async ({ url, name }) => clone(cookieJar.get(new URL(url).hostname + ':' + name)),
      set: async (cookie) => {
        cookieWrites.push(clone(cookie));
        const item = { ...cookie, hostOnly: !cookie.domain, domain: new URL(cookie.url).hostname };
        cookieJar.set(item.domain + ':' + item.name, item);
        return item;
      } },
  };
  const requests = [];
  const ctx = vm.createContext({ chrome, URL, URLSearchParams, Headers, AbortSignal, Blob, FormData,
    console, self: {}, setTimeout, clearTimeout,
    fetch: async (url, options) => { requests.push({ url, options }); throw Error('unexpected network request'); } });
  ctx.importScripts = (file) => vm.runInContext(config && file === 'config.js' ? source(file).replace(/const PLANB_CONFIG = [\s\S]*?;/, 'const PLANB_CONFIG = ' + JSON.stringify(config) + ';') : source(file), ctx, { filename: file });
  const load = (...files) => files.forEach((file) => ctx.importScripts(file));
  const run = (code) => vm.runInContext(code, ctx);
  const drain = () => run('typeof writes === "undefined" ? Promise.resolve() : writes');
  const send = async (message, sender = { tab: tabs[0], frameId: 0 }) => {
    let reply;
    for (const fn of chrome.runtime.onMessage.listeners) {
      const pending = fn(message, sender, (value) => { reply = value; });
      if (pending === true) {
        for (let i = 0; i < 100 && reply === undefined; i++) await new Promise((r) => setTimeout(r, 1));
      }
    }
    await drain(); return reply;
  };
  const panelSender = { url: chrome.runtime.getURL('panel.html') + '?tab=7' };
  chrome.runtime.sendMessage = (message) => send(message, panelSender);
  const cookie = (name, value, host = '127.0.0.1') => cookieJar.set(host + ':' + name,
    { name, value, domain: host, path: '/', httpOnly: true, secure: false, sameSite: 'lax', hostOnly: true });
  return { chrome, ctx, load, run, tabs, scripts, panelOptions, injections, opens, messages,
    badge, cookieJar, cookieWrites, requests, send, panelSender, drain, cookie };
}
const draft = (id, inapp = false) => ({ type: 'planb_captured', body: JSON.stringify({ data: { name: id } }),
  url: MOE + (inapp ? '/v3/campaigns/inapp/draft/' + id + '/partial' : '/draft/campaigns/get/' + id) });
const reply = (data, status = 200) => ({ ok: status >= 200 && status < 300, status, json: async () => clone(data) });
const me = { email: 'demo@example.test', org_id: 'a', orgs: [{ id: 'a', name: 'alpha' }, { id: 'b', name: 'beta' }] };

test('fresh install captures automatically and only enables a tab-specific MoEngage panel', async () => {
  const h = harness(); h.load('background.js');
  await h.chrome.runtime.onInstalled.emit({ reason: 'install' });
  assert.equal(h.panelOptions.get('global').enabled, false);
  assert.equal(h.panelOptions.get(7).path, 'panel.html?tab=7');
  assert.equal(h.panelOptions.get(8).enabled, false);
  assert.equal(h.panelOptions.get(9).enabled, false);
  assert.equal(h.scripts.size, 2);
  for (const script of h.scripts.values()) {
    assert.equal(script.persistAcrossSessions, true);
    assert.equal(script.runAt, 'document_start');
    assert.deepEqual(script.matches, ['*://*.moengage.com/*']);
  }
  assert(h.injections.length > 0);
  assert(h.injections.every((item) => item.target.tabId === 7));
  assert.equal(h.opens.length, 0);
  await h.chrome.action.onClicked.emit(h.tabs[1]);
  assert.equal(h.opens.length, 0);
  await h.chrome.action.onClicked.emit(h.tabs[0]);
  assert.equal(h.opens[0].tabId, 7);
  h.tabs[0].url = 'https://example.org';
  await h.chrome.tabs.onUpdated.emit(7, { url: h.tabs[0].url }, h.tabs[0]);
  assert.equal(h.panelOptions.get(7).enabled, false);
});

test('pause survives restart, stops already loaded observers and can resume', async () => {
  const h = harness(); h.chrome.storage.local.data.autocapture = false; h.load('background.js');
  await h.chrome.runtime.onStartup.emit();
  assert.equal(h.scripts.size, 0);
  await h.send(draft('a')); assert.equal(h.chrome.storage.session.data.cap_7, undefined);
  await h.send({ type: 'planb_capture_setting', enabled: true }, h.panelSender);
  await h.send(draft('a')); assert.equal(h.chrome.storage.session.data.cap_7.length, 1);
  await h.send({ type: 'planb_capture_setting', enabled: false }, h.panelSender);
  await h.send(draft('b'));
  assert(h.chrome.storage.session.data.cap_7[0].url.endsWith('/a'));
  assert(h.messages.some((m) => m.type === 'planb_capture_control' && m.enabled === false));
  await h.chrome.runtime.onStartup.emit(); assert.equal(h.scripts.size, 0);
});

test('capturing refuses other hosts, child frames, malformed data and privileged page messages', async () => {
  const h = harness(); h.load('background.js'); await h.chrome.runtime.onStartup.emit();
  await h.send(draft('a'), { tab: h.tabs[1], frameId: 0 });
  await h.send(draft('a'), { tab: h.tabs[0], frameId: 1 });
  await h.send({ ...draft('a'), body: '<html>login</html>' });
  await h.send({ ...draft('a'), url: 'https://attacker.example/draft/campaigns/get/a' });
  await h.send(draft('a'), { tab: h.tabs[0], frameId: 0, documentLifecycle: 'prerender' });
  assert.equal(h.chrome.storage.session.data.cap_7, undefined);
  assert.equal(await h.send({ type: 'planb_session' }), undefined);
  assert.equal(await h.send({ type: 'planb_capture_setting', enabled: false }), undefined);
  assert.equal(h.scripts.size, 2);
  await h.send(draft('a')); assert.equal(h.chrome.storage.session.data.cap_7.length, 1);
});

test('classic and in-app campaign changes evict old data; query variants replace old drafts', async () => {
  const h = harness(); h.load('background.js'); await h.chrome.runtime.onStartup.emit();
  await h.send(draft('a'));
  await h.send({ ...draft('a'), url: MOE + '/template_meta/' + 'a'.repeat(24) });
  await h.send(draft('b', true));
  assert.equal(h.chrome.storage.session.data.cap_7.length, 1);
  assert(h.chrome.storage.session.data.cap_7[0].url.includes('/b/'));
  await h.send(draft('c', true));
  assert.equal(h.chrome.storage.session.data.cap_7.length, 1);
  await h.send({ ...draft('c', true), url: draft('c', true).url + '?version=2' });
  assert.equal(h.chrome.storage.session.data.cap_7.length, 1);
  assert(h.chrome.storage.session.data.cap_7[0].url.endsWith('version=2'));
});

test('reload and tab close clear stale buffers; storage pressure reports eviction', async () => {
  const h = harness(); h.load('background.js'); await h.chrome.runtime.onStartup.emit();
  await h.send(draft('a'));
  await h.chrome.tabs.onUpdated.emit(7, { status: 'loading' }, h.tabs[0]); await h.drain();
  assert.equal(h.chrome.storage.session.data.cap_7, undefined);
  h.chrome.storage.session.data.cap_10 = [{ ...draft('old'), body: 'x'.repeat(1800000), at: 1 }];
  await h.send({ ...draft('new'), body: JSON.stringify({ data: 'y'.repeat(1800000) }) });
  assert.equal(h.chrome.storage.session.data.cap_10, undefined);
  assert.match(h.chrome.storage.session.data.meta_10.error, /make room/);
  await h.chrome.tabs.onRemoved.emit(7); await h.drain();
  assert.equal(h.chrome.storage.session.data.cap_7, undefined);
});

test('late responses from older requests cannot replace the current campaign', async () => {
  const h = harness(); h.load('background.js'); await h.chrome.runtime.onStartup.emit();
  await h.send({ ...draft('current'), startedAt: Date.now() - 10 });
  await h.send({ ...draft('old'), startedAt: Date.now() - 1000 });
  assert.equal(h.chrome.storage.session.data.cap_7.length, 1);
  assert(h.chrome.storage.session.data.cap_7[0].url.endsWith('/current'));
});

test('SPA step changes preserve the draft and route switches reject late old drafts', async () => {
  const h = harness(); h.load('background.js'); await h.chrome.runtime.onStartup.emit();
  await h.send(draft('a'));
  h.tabs[0].url = MOE + '/v4/campaigns/push/create/a?step=content';
  await h.chrome.tabs.onUpdated.emit(7, {url:h.tabs[0].url}, h.tabs[0]); await h.drain();
  assert.equal(h.chrome.storage.session.data.cap_7.length, 1);
  h.tabs[0].url = MOE + '/v4/campaigns/push/create/b';
  await h.chrome.tabs.onUpdated.emit(7, {url:h.tabs[0].url}, h.tabs[0]); await h.drain();
  assert.equal(h.chrome.storage.session.data.cap_7, undefined);
  await h.send(draft('a')); assert.equal(h.chrome.storage.session.data.cap_7, undefined);
  await h.send({...draft('b'),startedAt:Date.now()-1000});
  assert(h.chrome.storage.session.data.cap_7[0].url.endsWith('/b'));
  await h.chrome.tabs.onUpdated.emit(7, {status:'loading',url:h.tabs[0].url}, h.tabs[0]); await h.drain();
  assert.equal(h.chrome.storage.session.data.cap_7, undefined);
});

test('draft captured before route notification survives and completion repairs observers without reload', async () => {
  const h = harness(); h.load('background.js'); await h.chrome.runtime.onStartup.emit();
  await h.send(draft('b'));
  h.tabs[0].url = MOE + '/v4/campaigns/push/create/b';
  await h.chrome.tabs.onUpdated.emit(7, {url:h.tabs[0].url}, h.tabs[0]); await h.drain();
  assert(h.chrome.storage.session.data.cap_7[0].url.endsWith('/b'));
  h.injections.length = 0;
  await h.chrome.tabs.onUpdated.emit(7, {status:'complete'}, h.tabs[0]);
  await new Promise(r=>setTimeout(r,10));
  assert(h.injections.some(x=>x.files.includes('tap.js')));
});

test('panel imports a private sheet and pins its snapshot to checks, clearing it on logout', async () => {
  const h = await panelHarness();
  h.get('sheet-select').value = 'private-sheet';
  h.pctx.fetch = async (url, options) => {
    h.submitted.push({url,options});
    if (url.endsWith('/import')) return reply({brief_id:'chosen-snapshot',filename:'approved plan',campaigns:5});
    return reply(h.result);
  };
  await h.click('sheet-load');
  assert.equal(h.submitted[0].options.body.get('sheet_id'),'private-sheet');
  await h.click('run');
  assert.equal(h.submitted[1].options.body.get('brief_id'),'chosen-snapshot');
  vm.runInContext('setSignedOut()',h.pctx);
  assert.equal(vm.runInContext('selectedBriefId',h.pctx),'');
  assert.equal(h.get('sheet-select').children.length,0);
});

test('account changes discard an in-flight sheet import and clear the previous picker', async () => {
  const h = await panelHarness();
  let finishImport;
  h.get('sheet-select').value = 'private-sheet';
  h.pctx.fetch = async (url) => {
    if (url.endsWith('/import')) return new Promise(resolve => { finishImport = resolve; });
    return reply({connection:{connected:true},files:[],snapshot:null});
  };
  const importing = h.click('sheet-load');
  await h.settle();
  vm.runInContext('setSignedIn({email:"other@example.test",org_id:"other-workspace"})',h.pctx);
  assert.equal(h.get('sheet-select').children.length,0);
  assert.equal(vm.runInContext('selectedBriefId',h.pctx),'');
  finishImport(reply({brief_id:'old-account-snapshot',filename:'old plan',campaigns:1}));
  await importing;
  assert.equal(vm.runInContext('selectedBriefId',h.pctx),'');
  assert.doesNotMatch(h.get('sheet-status').textContent,/old plan/);
});

test('website session supports any login provider, synchronizes workspace and stores no token copy', async () => {
  const h = harness(); h.load('session.js');
  h.cookie('sb-access-token', 'google-or-password-access'); h.cookie('sb-refresh-token', 'refresh');
  h.cookie('sb-active-org', 'b');
  h.ctx.fetch = async (url, options) => {
    assert.equal(url, SERVER + '/api/me');
    assert.equal(options.headers.Authorization, 'Bearer google-or-password-access');
    return reply(me);
  };
  const session = await h.run('planbWebsiteSession()');
  assert.equal(session.me.org_id, 'b');
  assert.deepEqual(h.chrome.storage.local.data, { server: SERVER });
  assert.equal(session.refresh_token, undefined);
  await h.run('planbSelectOrg("a")');
  assert.equal(h.cookieJar.get('127.0.0.1:sb-active-org').value, 'a');
  await assert.rejects(h.run('planbSelectOrg("outsider")'), /not available/);
  h.cookieJar.delete('127.0.0.1:sb-refresh-token');
  assert.equal(await h.run('planbWebsiteSession()'), null);
});

test('expired website session refreshes once for concurrent panels and updates HttpOnly cookies', async () => {
  const h = harness(); h.load('session.js');
  h.cookie('sb-access-token', 'expired'); h.cookie('sb-refresh-token', 'old-refresh');
  let refreshes = 0;
  h.ctx.fetch = async (url, options) => {
    if (url.endsWith('/api/auth-config')) return reply({ supabase_url: 'https://test.supabase.co', supabase_anon_key: 'public' });
    if (url.includes('grant_type=refresh_token')) {
      refreshes++; assert.equal(JSON.parse(options.body).refresh_token, 'old-refresh');
      await new Promise((r) => setTimeout(r, 10));
      return reply({ access_token: 'new-access', refresh_token: 'new-refresh' });
    }
    return options.headers.Authorization === 'Bearer expired' ? reply({}, 401) : reply(me);
  };
  const [a, b] = await Promise.all([h.run('planbWebsiteSession()'), h.run('planbWebsiteSession()')]);
  assert.equal(refreshes, 1); assert.equal(a.access_token, 'new-access'); assert.equal(b.access_token, a.access_token);
  assert.equal(h.cookieJar.get('127.0.0.1:sb-refresh-token').value, 'new-refresh');
  assert(h.cookieWrites.every((c) => c.httpOnly && c.path === '/' && c.sameSite === 'lax'));
});

test('a logout during token refresh is never undone', async () => {
  const h = harness(); h.load('session.js');
  h.cookie('sb-access-token', 'expired'); h.cookie('sb-refresh-token', 'old-refresh');
  h.ctx.fetch = async (url) => {
    if (url.endsWith('/api/auth-config')) return reply({ supabase_url: 'https://test.supabase.co', supabase_anon_key: 'public' });
    if (url.includes('grant_type=refresh_token')) {
      h.cookieJar.clear(); return reply({ access_token: 'new-access', refresh_token: 'new-refresh' });
    }
    return reply({}, 401);
  };
  assert.equal(await h.run('planbWebsiteSession()'), null);
  assert.equal(h.cookieWrites.length, 0);
});

test('localhost website login is discovered without accepting arbitrary destinations', async () => {
  const h = harness(); h.load('session.js');
  h.cookie('sb-access-token', 'access', 'localhost'); h.cookie('sb-refresh-token', 'refresh', 'localhost');
  h.ctx.fetch = async (url) => { assert(url.startsWith('http://localhost:8321/')); return reply(me); };
  assert.equal((await h.run('planbWebsiteSession()')).server, 'http://localhost:8321');
  for (const url of ['http://localhost.attacker.org', 'https://moengage.com', 'http://user@localhost:8321', SERVER + '/evil']) {
    h.ctx.input = url; assert.throws(() => h.run('planbServer(input)'), /waffled website address/);
  }
});

test('panel API calls use website account and refuse workspace drift', async () => {
  const h = harness(); h.load('auth.js');
  let sent = 0;
  h.chrome.runtime.sendMessage = async () => ({ session: { server: SERVER, access_token: 'token', me } });
  h.ctx.fetch = async (url, options) => {
    sent++; assert.equal(url, SERVER + '/api/check');
    assert.equal(options.headers.get('Authorization'), 'Bearer token');
    assert.equal(options.headers.get('X-Org-Id'), 'a'); return reply({ run_id: 'saved' });
  };
  assert.equal((await h.run(`planbAuthedFetch('${SERVER}', '/api/check', {method:'POST'}, 'demo@example.test:a')`)).ok, true);
  await assert.rejects(h.run(`planbAuthedFetch('${SERVER}', '/api/check', {}, 'demo@example.test:b')`), /workspace changed/);
  assert.equal(sent, 1);
  h.chrome.runtime.sendMessage = async () => ({ session: null });
  await assert.rejects(h.run(`planbAuthedFetch('${SERVER}', '/api/check')`), /website/);
  assert.equal(sent, 1);
});

test('observer forwards successful fetches unchanged and pause/resume does not duplicate captures', async () => {
  const posted = [], listeners = [], xhrListeners = new Map(); let calls = 0;
  const response = { ok: true, url: MOE + '/draft/campaigns/get/a', clone: () => ({ text: async () => '{"data":{}}' }) };
  class XHR {
    open() {} addEventListener(type, fn) { xhrListeners.set(fn, type); }
    removeEventListener(type, fn) { xhrListeners.delete(fn); }
  }
  const window = { fetch: async () => { calls++; return response; },
    addEventListener: (_, fn) => listeners.push(fn), postMessage: (msg) => posted.push(msg) };
  const ctx = vm.createContext({ window, location: { href: MOE + '/edit', origin: MOE }, URL, XMLHttpRequest: XHR });
  vm.runInContext(source('tap.js'), ctx); vm.runInContext(source('tap.js'), ctx);
  assert.equal(await window.fetch(new URL(response.url)), response);
  await new Promise((r) => setTimeout(r, 1));
  assert.equal(calls, 1); assert.equal(posted.filter((m) => m.body).length, 1);
  const control = (enabled) => listeners.forEach((fn) => fn({ source: window, origin: MOE, data: { source: 'planb-control', enabled } }));
  control(false); await window.fetch(response.url); assert.equal(posted.filter((m) => m.body).length, 1);
  control(true); await window.fetch(response.url); await new Promise((r) => setTimeout(r, 1));
  assert.equal(calls, 3); assert.equal(posted.filter((m) => m.body).length, 2);
  const xhr = new XHR(); xhr.open('GET', response.url); xhr.open('GET', response.url);
  assert.equal(xhrListeners.size, 1);
});

test('bridge injection is idempotent, ignores foreign messages and stops forwarding when paused', async () => {
  const posted = [], listeners = [], control = event();
  const window = { addEventListener: (_, fn) => listeners.push(fn), postMessage() {} };
  const ctx = vm.createContext({ window, location: { origin: MOE },
    chrome: { runtime: { onMessage: control, sendMessage: async (m) => posted.push(m) } } });
  vm.runInContext(source('bridge.js'), ctx); vm.runInContext(source('bridge.js'), ctx);
  assert.equal(listeners.length, 1);
  const data = { source: 'planb-tap', url: draft('a').url, body: '{}' };
  listeners[0]({ source: window, origin: 'https://attacker.example', data }); assert.equal(posted.length, 0);
  listeners[0]({ source: window, origin: MOE, data }); assert.equal(posted.length, 1);
  await control.emit({ type: 'planb_capture_control', enabled: false });
  listeners[0]({ source: window, origin: MOE, data }); assert.equal(posted.length, 1);
});

for (const asynchronous of [false, true]) {
  test(`invalidated bridge retires safely (${asynchronous ? 'rejection' : 'synchronous throw'})`, async () => {
    const listeners = [], control = event(); let calls = 0;
    const window = { addEventListener: (_, fn) => listeners.push(fn), postMessage() {} };
    const ctx = vm.createContext({ window, location: { origin: MOE },
      chrome: { runtime: { onMessage: control, sendMessage: () => {
        calls++;
        const error = new Error('Extension context invalidated.');
        if (asynchronous) return Promise.reject(error);
        throw error;
      } } } });
    vm.runInContext(source('bridge.js'), ctx);
    const msg = {source:window,origin:MOE,data:{source:'planb-tap',url:draft('a').url,body:'{}'}};
    assert.doesNotThrow(() => listeners[0](msg));
    await new Promise(resolve => setImmediate(resolve));
    await control.emit({type:'planb_capture_control',enabled:true});
    listeners[0](msg);
    assert.equal(calls,1, 'an invalidated bridge cannot resume or repeatedly send');
  });
}

test('badge handles synchronous context invalidation with a visible manual-reload hint', async () => {
  const made = [];
  const element = () => {
    const classes = new Set(), children = new Map();
    const item = { handlers:{}, style:{}, appendChild() {}, attachShadow:() => element(),
      querySelector:(key) => { if (!children.has(key)) children.set(key,element()); return children.get(key); },
      addEventListener:(key,fn) => { item.handlers[key]=fn; },
      classList:{add:(key) => classes.add(key),remove:(key) => classes.delete(key),
        toggle:(key,on) => on ? classes.add(key) : classes.delete(key)} };
    made.push(item); return item;
  };
  const ctx = vm.createContext({window:{innerHeight:800,innerWidth:1200},document:{getElementById:() => null,createElement:element,body:element()},
    chrome:{runtime:{getURL:(p) => p,onMessage:event(),sendMessage:() => {throw Error('Extension context invalidated.');}}},
    setTimeout,clearTimeout});
  vm.runInContext(source('badge.js'),ctx);
  await new Promise(resolve => setImmediate(resolve));
  const badge = made.find(item => item.handlers.click);
  await badge.handlers.click();
  assert.match(badge.title,/save your draft, then reload/);
  assert.match(badge.querySelector('.text').textContent,/reload this tab/);
});

test('manifest assets resolve and the panel contains no separate login form', () => {
  const manifest = JSON.parse(source('manifest.json'));
  assert.equal(manifest.side_panel, undefined);
  assert.equal(manifest.permissions.includes('cookies'), true);
  assert(!source('panel.html').includes('type="password"'));
  assert(!source('auth.js').includes('grant_type=password'));
  for (const file of Object.values(manifest.icons)) assert(fs.existsSync(path.join(ext, file)));
  for (const file of ['background.js', 'panel.html', 'session.js', 'auth.js', 'tap.js', 'bridge.js']) assert(fs.existsSync(path.join(ext, file)));
});

async function panelHarness() {
  const h = harness(); h.load('background.js'); await h.chrome.runtime.onStartup.emit();
  h.cookie('sb-access-token', 'token'); h.cookie('sb-refresh-token', 'refresh');
  h.ctx.fetch = async () => reply(me);
  await h.send(draft('a'));
  class Element {
    constructor() {
      this.children = []; this.dataset = {}; this.value = ''; this.textContent = '';
      this.hidden = false; this.disabled = false; this.checked = false; this.handlers = {};
      const classes = new Set();
      this.classList = { add: (v) => classes.add(v), remove: (v) => classes.delete(v),
        contains: (v) => classes.has(v), toggle: (v, on) => on ? classes.add(v) : classes.delete(v) };
    }
    set innerHTML(value) { this.children = []; }
    get innerHTML() { return ''; }
    appendChild(child) { this.children.push(child); }
    querySelector() { return new Element(); }
    addEventListener(type, fn) { this.handlers[type] = fn; }
  }
  const elements = new Map();
  const get = (id) => { if (!elements.has(id)) elements.set(id, new Element()); return elements.get(id); };
  get('server').value = SERVER;
  const result = { run_id: 'saved', verdict: 'clean', checks_run: 3, duration_ms: 5,
    capture: { campaign_name: 'synthetic a', channel: 'sms' }, findings: [], summary: [],
    not_verified: [{ rule_id: 'body_present', reason: 'body not captured' }], context: {} };
  const submitted = [];
  const pctx = vm.createContext({ chrome: h.chrome, URL, URLSearchParams, Headers, AbortSignal, Blob, FormData,
    self: {}, setTimeout, clearTimeout, window: { location: { search: '?tab=7' } },
    console: { groupCollapsed() {}, groupEnd() {}, log() {}, table() {} },
    document: { getElementById: get, createElement: () => new Element() },
    fetch: async (url, options) => {
      if (url.endsWith('/api/google/sheets')) return reply({connection:{connected:true},files:[{id:'private-sheet',name:'approved plan'}],snapshot:null});
      submitted.push({ url, options }); return reply(result);
    } });
  for (const file of ['config.js', 'shared.js', 'auth.js', 'panel.js']) vm.runInContext(source(file), pctx);
  const settle = () => new Promise((r) => setTimeout(r, 30));
  await settle();
  return { ...h, pctx, get, submitted, result, settle, click: (id) => get(id).handlers.click({ preventDefault() {} }) };
}

test('panel signs in without credentials, sends a real HAR shape and clears a stale verdict', async () => {
  const h = await panelHarness();
  assert.equal(h.get('loginview').hidden, true); assert.equal(h.get('who-email').textContent, me.email);
  assert.equal(h.get('run').disabled, false);
  await h.click('run');
  assert.equal(h.submitted.length, 1);
  const har = JSON.parse(await h.submitted[0].options.body.get('file').text());
  assert.equal(har.log.entries[0].request.url, draft('a').url);
  assert.equal(har.log.entries[0].response.content.text, draft('a').body);
  assert.equal(h.get('answer').hidden, false);
  assert.match(h.get('verdict').className, /^headline tone-/);
  assert.equal(h.get('viewrun').dataset.url, SERVER + '/runs/saved');
  await new Promise((r) => setTimeout(r, 2));
  await h.send(draft('b')); await h.settle();
  assert.equal(h.get('answer').hidden, true);
  assert.equal(h.get('viewrun').hidden, true);
  assert.equal(h.get('idle').hidden, false);
});

test('panel is bound to one tab and never submits when a different tab is active', async () => {
  const h = await panelHarness(); h.tabs[0].active = false; h.tabs[1].active = true;
  await h.chrome.tabs.onActivated.emit({ tabId: 8 });
  assert.equal(vm.runInContext('tabId', h.pctx), 7);
  await h.click('run');
  assert.equal(h.submitted.length, 0); assert.match(h.get('error').textContent, /MoEngage tab/);
});

test('new template metadata invalidates the displayed verdict even if the draft is unchanged', async () => {
  const h = await panelHarness();
  await h.click('run');
  const before = h.chrome.storage.session.data.cap_7[0].at;
  await h.send({ type: 'planb_captured', url: MOE + '/template_meta/' + 'a'.repeat(24),
    body: '{"data":{"status":"PAUSED"}}' });
  await h.settle();
  assert.equal(h.chrome.storage.session.data.cap_7[0].at, before);
  assert.equal(h.get('viewrun').hidden, true);
  assert.equal(h.get('answer').hidden, true);
  assert.equal(h.get('run').disabled, false);
});

test('template metadata requested before the draft is retained for backend selection', async () => {
  const h = harness(); h.load('background.js'); await h.chrome.runtime.onStartup.emit();
  await h.send({ ...draft('a'), startedAt: Date.now() - 10 });
  await h.send({ type: 'planb_captured', url: MOE + '/template_meta/' + 'a'.repeat(24),
    body: '{"data":{"status":"ACTIVE"}}', startedAt: Date.now() - 1000 });
  assert.equal(h.chrome.storage.session.data.cap_7.length, 2);
});

test('website logout leaves Run explanatory and reconnect opens website sign-in', async () => {
  const h = await panelHarness();
  h.cookieJar.clear();
  const opened = [];
  h.chrome.tabs.create = async (options) => { opened.push(options.url); };
  await h.chrome.cookies.onChanged.emit({ cookie: { name: 'sb-refresh-token', domain: '127.0.0.1' }, cause: 'explicit', removed: true });
  await new Promise((r) => setTimeout(r, 250));
  assert.equal(h.get('loginview').hidden, false); assert.equal(h.get('sessionview').hidden, true);
  assert.equal(h.get('run').disabled, false);
  await h.click('run');
  assert.match(h.get('error').textContent, /sign in on the waffled website/i);
  assert.equal(h.submitted.length, 0);
  await h.click('reconnect');
  assert.deepEqual(opened, [SERVER + '/login']);
});

test('Run explains that a saved campaign draft is required', async () => {
  const h = await panelHarness();
  await h.chrome.storage.session.remove('cap_7');
  await h.settle();
  assert.equal(h.get('run').disabled, false);
  await h.click('run');
  assert.match(h.get('step').textContent, /open a saved campaign/i);
  assert.equal(h.submitted.length, 0);
});

test('running the checks never reloads the tab', async () => {
  // the fake chrome.tabs.reload throws "unexpected reload" if anything calls
  // it; running a normal check must complete without tripping that trap.
  const h = await panelHarness();
  await h.click('run');
  assert.equal(h.submitted.length, 1);
});


test('hosted package discovers only its configured website and refreshes secure cookies', async () => {
  const server = 'https://pilot.example.test';
  const h = harness({origins:[server],defaultServer:server,providerOrigin:'https://auth.example.test'});
  h.load('session.js');
  h.cookie('sb-access-token','old','pilot.example.test');
  h.cookie('sb-refresh-token','refresh','pilot.example.test');
  h.ctx.fetch = async (url, options) => {
    if (url.endsWith('/api/auth-config')) return reply({supabase_url:'https://auth.example.test',supabase_anon_key:'public'});
    if (url.includes('/auth/v1/token')) return reply({access_token:'new',refresh_token:'renewed'});
    return options.headers.Authorization === 'Bearer old' ? reply({},401) : reply(me);
  };
  assert.equal((await h.run('planbWebsiteSession()')).server,server);
  assert(h.cookieWrites.every(c => c.secure));
  assert.throws(() => h.run('planbServer("http://127.0.0.1:8321")'));
  assert.throws(() => h.run('planbServer("https://pilot.example.test.attacker.org")'));
});

test('hosted refresh refuses a substituted authentication provider', async () => {
  const server='https://pilot.example.test';
  const h=harness({origins:[server],defaultServer:server,providerOrigin:'https://auth.example.test'});
  h.load('session.js'); h.cookie('sb-refresh-token','refresh','pilot.example.test');
  h.ctx.fetch=async()=>reply({supabase_url:'https://attacker.example',supabase_anon_key:'public'});
  await assert.rejects(h.run('planbWebsiteSession()'),/provider configuration/);
  assert.equal(h.cookieWrites.length,0);
});
