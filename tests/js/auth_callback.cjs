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
for (const action of ['picked', 'cancel']) {
  test('sheet picker ' + action + ' handles only the selected spreadsheet', async () => {
    const location = {hash:'#access_token=session&refresh_token=refresh&provider_token=drive', search:'?flow=sheets&nonce=test', pathname:'/auth/callback', replace(url){this.href=url;}};
    let form, selection;
    class PickerBuilder {
      setAppId(value){assert.equal(value,'123');return this;}
      setDeveloperKey(value){assert.equal(value,'browser-key');return this;}
      setOAuthToken(value){assert.equal(value,'drive');return this;}
      addView(value){assert.equal(value,'spreadsheets');return this;}
      setCallback(callback){selection=callback;return this;}
      build(){return {setVisible(){selection({action,docs:[{id:'synthetic-sheet-id'}]});}};}
    }
    const document={
      getElementById:()=>({style:{}}),
      head:{appendChild(script){assert.equal(script.src,'https://apis.google.com/js/api.js');script.onload();}},
      body:{appendChild(node){form=node;}},
      createElement:()=>({appendChild(child){this.child=child;},submit(){this.submitted=true;}})
    };
    await vm.runInNewContext(code,{URLSearchParams,window:{location},history:{replaceState(){}},document,
      fetch:async(url)=>{assert.equal(url,'/connections/google/complete');return {ok:true,json:async()=>({picker:{appId:'123',developerKey:'browser-key'}})};},
      setTimeout,clearTimeout,gapi:{load:(_,opts)=>opts.callback()},
      google:{picker:{PickerBuilder,ViewId:{SPREADSHEETS:'spreadsheets'},Action:{PICKED:'picked',CANCEL:'cancel'}}}
    });
    if(action==='cancel'){assert.equal(location.href,'/connections');assert.equal(form,undefined);}
    else {assert.equal(form.action,'/connections/google/import');assert.equal(form.method,'post');assert.equal(form.child.name,'sheet_id');assert.equal(form.child.value,'synthetic-sheet-id');assert.equal(form.submitted,true);}
  });
}
