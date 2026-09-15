const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const code = fs.readFileSync('templates/auth_callback.html', 'utf8').split('<script>')[1].split('</script>')[0];

test('non-json session failures give an actionable error without leaking tokens', async () => {
  const elements = new Map();
  const get = id => {
    if (!elements.has(id)) elements.set(id, {textContent: '', style: {}, appendChild() {}});
    return elements.get(id);
  };
  const location = {hash: '#access_token=private-token&refresh_token=private-refresh', search: '', pathname: '/auth/callback'};
  const events = [];
  await vm.runInNewContext(code, {
    URLSearchParams, window: {location},
    history: {replaceState() {events.push('clear');}},
    document: {getElementById: get, createElement: () => ({})},
    fetch: async () => {
      events.push('post');
      return {ok: false, json: async () => {throw new SyntaxError('Internal Server Error');}};
    },
  });
  assert.equal(events[0], 'clear');
  assert.match(get('error').textContent, /please try signing in again/);
  assert.doesNotMatch(get('error').textContent, /private|SyntaxError|Unexpected token/);
  assert.equal(location.href, undefined);
});
