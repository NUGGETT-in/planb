const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const code = fs.readFileSync('templates/recovery.js', 'utf8');
async function setup(hash = '', responder = async () => ({ ok: true, json: async () => ({}) })) {
  const elements = new Map(), calls = [], order = [];
  const get = id => {
    if (!elements.has(id)) elements.set(id, { value: '', hidden: id === 'password-form', disabled: false,
      textContent: '', handlers: {}, addEventListener(type, fn) { this.handlers[type] = fn; } });
    return elements.get(id);
  };
  const ctx = vm.createContext({
    URLSearchParams, AbortSignal, RECOVERY_CONFIG: { url: 'https://auth.example.test', key: 'public' },
    window: { location: { hash, pathname: '/auth/recovery', origin: 'https://pilot.example.test' } },
    history: { replaceState: () => order.push('strip') }, document: { getElementById: get },
    fetch: async (url, opts) => { order.push('fetch'); calls.push({url, opts}); return responder(url, opts); }
  });
  await vm.runInContext(code, ctx);
  return { get, calls, order, submit: id => get(id).handlers.submit({preventDefault(){}}) };
}
test('reset request uses correct callback and does not disclose account existence', async () => {
  const h = await setup();
  h.get('email').value = 'person@example.test';
  await h.submit('request-form');
  assert(h.calls[0].url.includes(encodeURIComponent('https://pilot.example.test/auth/recovery')));
  assert(h.get('message').textContent.includes('if an account exists'));
});
test('recovery removes fragment before validation and passwords require a matching confirmation', async () => {
  const h = await setup('#access_token=secret&type=recovery');
  assert.equal(h.order[0], 'strip');
  assert.equal(h.get('password-form').hidden, false);
  h.get('password').value = 'new-password'; h.get('confirm').value = 'different';
  await h.submit('password-form'); assert.equal(h.calls.length, 1);
  h.get('confirm').value = 'new-password'; await h.submit('password-form');
  assert.equal(h.calls[1].opts.method, 'PUT');
  assert.equal(JSON.parse(h.calls[1].opts.body).password, 'new-password');
  assert.equal(h.get('password').value, '');
  assert(h.get('message').textContent.includes('password updated'));
  assert.equal(h.get('password-form').hidden, true);
});
test('expired recovery cannot update a password', async () => {
  const h = await setup('#access_token=expired&type=recovery', async () => ({ok:false,json:async()=>({msg:'expired'})}));
  assert.equal(h.get('password-form').hidden, true);
  await h.submit('password-form'); assert.equal(h.calls.length, 1);
});
test('non-recovery tokens cannot enable the password form and provider errors stay plain text', async () => {
  const h = await setup('#access_token=other&type=signup');
  assert.equal(h.get('password-form').hidden, true); assert.equal(h.calls.length, 0);
  const e = await setup('#error_description=%3Cimg%20src=x%20onerror=alert(1)%3E');
  assert.equal(e.get('message').textContent, '<img src=x onerror=alert(1)>');
});
test('password success is preserved if sign-out is temporarily unavailable', async () => {
  const h = await setup('#access_token=secret&type=recovery', async url => {
    if (url.includes('logout')) throw Error('network failure');
    return {ok:true,json:async()=>({})};
  });
  h.get('password').value = h.get('confirm').value = 'new-password';
  await h.submit('password-form');
  assert(h.get('message').textContent.includes('password updated'));
});

test('email delivery restrictions and rate limits explain the next step without claiming delivery', async () => {
  for (const [status, code, text] of [[403,'email_address_not_authorized','not configured'],
    [429,'over_email_send_rate_limit','too many requests']]) {
    const h = await setup('',async () => ({ok:false,status,json:async () => ({error_code:code})}));
    h.get('email').value='person@example.test'; await h.submit('request-form');
    assert(h.get('message').textContent.includes(text));
    assert.equal(h.get('request-button').disabled,false);
  }
});
