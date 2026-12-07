// Execute the actual client functions without a browser or production requests.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync('index.html', 'utf8');
for (const match of html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)) {
  if (match[1].trim()) new vm.Script(match[1]);
}
function extract(name, next) {
  const start = html.indexOf('async function ' + name + '(');
  const end = html.indexOf('async function ' + next + '(', start);
  assert(start >= 0 && end > start);
  return html.slice(start, end).replace(/\/\*\*[\s\S]*?\*\//g, '');
}
async function check({published = false, moved = true, error = false, buddy = false}) {
  const asked = [], opened = [];
  const row = {id: 8483, dream_id: 275, deadline: '2026-12-07', completed: false, waived: false};
  const context = {
    currentUser: {id: 1}, stepsViewIsBuddy: buddy, lastCabinetSection: 'steps',
    feedPostPrompt: null, API_BASE_URL: '', stepsFlatCache: [row],
    dreamApiUserParams: () => 'user_id=1',
    mergeStepRowAfterPatchFromApi: Object.assign,
    mergeStepRowAfterPatchOptimistic: () => { throw Error('unexpected optimistic fallback'); },
    syncDreamsNestedStepFromFlatRow: () => {}, invalidateStepDiaryEventsCache: () => {},
    encodeURIComponent,
    fetch: async (url) => {
      if (url.startsWith('/dreams/')) return {ok: !error, json: async () => ({
        ok: !error, detail: 'Ошибка переноса', step: {...row, deadline:'2026-12-08'},
        report_days: moved ? ['2026-12-07', '2026-12-08', '2026-12-07'] : []
      })};
      asked.push(url);
      return {ok: true, json: async () => ({ask: !published && url.endsWith('2026-12-07'),date:'2026-12-07'})};
    },
    openFeedPrompt: (prompt) => { context.feedPostPrompt = prompt; opened.push(prompt); }
  };
  vm.createContext(context);
  vm.runInContext(extract('maybeOfferDayPost','maybeOfferAchievement'), context);
  const patchStart = html.indexOf('async function patchStep(');
  const patchEnd = html.indexOf('/** После смены статуса шага',patchStart);
  vm.runInContext(html.slice(patchStart,patchEnd),context);
  if (error) {
    await assert.rejects(context.patchStep(275,8483,{deadline:'2026-12-08'}));
    assert.equal(asked.length,0);
    assert.equal(row.deadline,'2026-12-07');
  } else {
    await context.patchStep(275,8483,{deadline:'2026-12-08'});
    assert.equal(row.deadline,'2026-12-08');
    assert.equal(row.completed,false);
    assert.equal(row.waived,false);
    assert.equal(asked.length,moved && !buddy ? 2 : 0);
    assert.equal(opened.length,!published && moved && !buddy ? 1 : 0);
    if (opened.length) assert.equal(opened[0].day,'2026-12-07');
  }
}
(async () => {
  for (const scenario of [{},{published:true},{moved:false},{error:true},{buddy:true}]) await check(scenario);
  console.log('PASS: inline JS syntax; source/destination checks; deduplication; preserved marks; published day; repeat; failure; buddy');
})().catch(error => { console.error(error); process.exitCode=1; });
