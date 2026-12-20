// Run the public page scripts against local package data without calling the AI service.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const read = name => fs.readFileSync('prototype/' + name, 'utf8');
const packages = vm.runInNewContext('const packages=' +
  read('destination.html').split('const packages=')[1].split('const key=')[0] + ';packages');
const els = {};
function element(tag) {
  return {
    tag, children: [], value: '', classList: { add() {} },
    append(...nodes) { this.children.push(...nodes); },
    replaceChildren() { this.children = []; },
    querySelector(name) { return this.children.find(child => child.tag === name); },
    cloneNode() { return element(tag); },
    before() {}, remove() {}, removeAttribute() {}, scrollIntoView() {},
    setAttribute() {}, addEventListener() {}, focus() {}
  };
}
const document = {
  getElementById: id => els[id] ??= element(id),
  querySelectorAll: () => [], addEventListener() {}, createElement: element,
  createTextNode: text => ({ text }), body: element('body')
};
const ctx = vm.createContext({
  document, URLSearchParams, location: { search: '' }, window: {},
  AbortSignal, setTimeout, clearTimeout,
  fetch: async path => ({ ok: true, json: () => JSON.parse(read(path)) })
});
for (const [,script] of read('planner.html').matchAll(/<script>([\s\S]*?)<\/script>/g)) {
  vm.runInContext(script, ctx);
}
const event = { preventDefault() {} };
async function chat(text) {
  els['chat-input'].value = text;
  await els['chat-form'].onsubmit(event);
  assert.equal(els['chat-send'].disabled, false);
}
async function check() {
  let count = 0;
  for (const [,route] of Object.values(packages).flat()) {
    const expected = route.replace(/Ha Long(?! Bay)/gi, 'Ha Long Bay');
    document.getElementById('prompt').value = expected.replace(/ · /g, ' + ');
    await els.form.onsubmit(event);
    const out = els.result;
    assert.equal(out.hidden, false, els.status.textContent);
    assert.equal(out.querySelector('h2').textContent, expected);
    const nights = expected.split(' · ').reduce((n, part) => n + parseInt(part, 10), 0);
    assert.equal(out.children.filter(c => c.tag === 'article').length, nights + 1, route);
    assert.equal(out.querySelector('button').className, 'print-itinerary');
    count++;
  }
  assert.ok(count >= 14);
  let messages;
  ctx.fetch = async (_, opts) => {
    messages = JSON.parse(opts.body).messages;
    return { ok: true, json: () => ({ reply: 'Day 1: Arrival\nDay 2: Departure' }) };
  };
  els.travelDate.value = '2030-03-10';
  const sample = els.result.querySelector('h2').textContent;
  await chat('Include a private transfer');
  assert.ok(messages[0].content.endsWith(sample));
  assert.match(messages.at(-1).content, /2030-03-10/);
  await chat('3 nights Pattaya');
  assert.equal(messages.length, 1);
  const previous = els.result.querySelector('h2');
  const success = ctx.fetch;
  ctx.fetch = async () => ({ ok: false, status: 429 });
  await chat('3N Phuket');
  assert.equal(els['chat-input'].value, '3N Phuket');
  assert.equal(els.result.querySelector('h2'), previous);
  ctx.fetch = success;
  await chat('Add a tour');
  assert.match(messages.at(-1).content, /Current destination: Pattaya/);
  assert.ok(!JSON.stringify(messages).includes('Phuket'));
  await chat('3N Phuket');
  assert.equal(messages.length, 1);
  assert.match(messages[0].content, /Current destination: Phuket/);
  console.log(count, 'packages and planner chat checks passed');
}
check().catch(error => { console.error(error); process.exitCode = 1; });
