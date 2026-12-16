// Run with Playwright and Chromium installed. All requests stay inside the fixture.
const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require('playwright');
const root = path.resolve(__dirname, '..');
const origin = 'https://p67.invalid';
const day = '2026-12-16';
const user = { id: 90001, name: 'Тест', surname: 'Проверка' };
const step = (id, deadline, extra = {}) => ({
  id, title: 'Шаг ' + id, deadline, completed: false, waived: false, deleted: false, ...extra
});
const series = { title: 'Читать книгу', series_id: 'series', series_total: 3 };
const states = {
  open: [false, false, 'rgb(0, 0, 0)'],
  done: [true, false, 'rgb(46, 125, 50)'],
  waived: [false, true, 'rgb(198, 40, 40)']
};

async function check(browser, width, height) {
  const ctx = await browser.newContext({ viewport: { width, height }, hasTouch: true,
    isMobile: true, timezoneId: 'Europe/Moscow', serviceWorkers: 'block' });
  const steps = [
    step(1, '2026-12-15', { ...series, series_index: 1, completed: true }),
    step(2, day), step(3, day, { ...series, series_index: 2 }),
    step(4, '2026-12-17', { ...series, series_index: 3 }),
    step(7, '2026-12-14'), step(8, '2026-12-13')
  ];
  const librarySteps = [
    step(5, day, { completed: true }),
    step(6, '2026-12-15', { completed: true })
  ];
  const libraryBook = { id: 77, title: 'Тестовая книга', status: 'reading' };
  const writes = [], errors = [], visualSamples = [];
  let failNext = false;
  let patchDelay = 0;
  await ctx.route('**/*', async route => {
    const req = route.request(), url = new URL(req.url()), f = url.pathname;
    if (url.origin !== origin) return route.abort();
    const json = obj => route.fulfill({ json: obj });
    if (f === '/' || f.startsWith('/assets/')) {
      return route.fulfill({ path: path.join(root, f === '/' ? 'index.html' : f) });
    }
    if (f === '/users/me') return json(user);
    if (f === '/dreams') return json({ dreams: [
      { id: 8, user_id: user.id, dream: 'Чтение', status_id: 2, steps },
      { id: 9, user_id: user.id, dream: 'Библиотека', rule_code: 'books_reading',
        status_id: 2, books: [libraryBook], steps: librarySteps }
    ] });
    if (f === '/feed') return json({ enabled: true, posts: [], notices: [] });
    if (f === '/feed/day/offer') return json({ ask: false });
    if (req.method() === 'PATCH') {
      writes.push(f);
      const s = steps.concat(librarySteps).find(x => f === '/dreams/8/steps/' + x.id || f === '/dreams/9/steps/' + x.id);
      if (!s) return route.abort();
      const body = req.postDataJSON();
      if (patchDelay) await new Promise(resolve => setTimeout(resolve, patchDelay));
      if (failNext) {
        failNext = false;
        return route.fulfill({ status: 500, json: { detail: 'synthetic failure' } });
      }
      Object.assign(s, body);
      if (body.waived) s.completed = false;
      return json({ ok: true, step: s, report_days: [] });
    }
    return json([]);
  });
  const page = await ctx.newPage();
  page.setDefaultTimeout(5000);
  page.on('dialog', dialog => dialog.dismiss());
  page.on('pageerror', e => errors.push(e.message));
  await page.clock.setFixedTime(new Date(day + 'T12:00:00+03:00'));
  await page.addInitScript(u => localStorage.setItem('savedUser', JSON.stringify(u)), user);
  await page.goto(origin);
  await page.locator('#header-link-steps').tap();
  const row = id => page.locator('#steps-list [data-step-id="' + id + '"]');
  await row(2).waitFor();
  await page.waitForFunction(() => {
    const scroller = document.querySelector('.app-content');
    const today = document.querySelector('.step-day-divider[data-day-iso="2026-12-16"]');
    const sticky = document.querySelector('.app-sticky-top');
    return scroller && today && sticky && today.getBoundingClientRect().top >= sticky.getBoundingClientRect().bottom - 1 && today.getBoundingClientRect().top <= sticky.getBoundingClientRect().bottom + 48;
  });
  await page.waitForTimeout(100);
  // Reproduce v596's Android stacking-context case: a waived row gets
  // opacity (and therefore its own stacking context), while the next row is
  // positioned over the lower part of the opened menu. Without the row-level
  // z-index fix, elementFromPoint lands on that neighbor.
  await page.evaluate(() => {
    const marked = document.querySelector('#steps-list [data-step-id="1"]');
    marked.classList.add('step-waived');
  });
  await row(1).locator('.step-mobile-menu-toggle').tap();
  const rowOverlay = await row(1).evaluate(el => ({
    open: el.classList.contains('step-row-menu-open'),
    zIndex: getComputedStyle(el).zIndex,
    opacity: getComputedStyle(el).opacity
  }));
  assert.equal(rowOverlay.open, true, 'opened menu must mark its whole row');
  assert.equal(rowOverlay.zIndex, '40');
  assert.equal(rowOverlay.opacity, '0.92');
  assert.equal(await row(1).locator('.step-mobile-menu').evaluate(el => getComputedStyle(el).backgroundColor), 'rgb(255, 255, 255)');
  const baselineOverlay = await row(1).evaluate(el => {
    const menu = el.querySelector('.step-mobile-menu');
    const neighbor = document.querySelector('#steps-list [data-step-id="2"]');
    const menuBox = menu.getBoundingClientRect();
    neighbor.style.position = 'fixed';
    neighbor.style.top = menuBox.top + 'px';
    neighbor.style.left = menuBox.left + 'px';
    neighbor.style.width = menuBox.width + 'px';
    neighbor.style.height = menuBox.height + 'px';
    neighbor.style.zIndex = '1';
    el.classList.remove('step-row-menu-open');
    const box = menu.getBoundingClientRect();
    const x = box.left + Math.min(12, Math.max(1, box.width / 2));
    const y = box.top + Math.min(12, Math.max(1, box.height / 2));
    const hit = document.elementFromPoint(x, y);
    el.classList.add('step-row-menu-open');
    const fixedHit = document.elementFromPoint(x, y);
    neighbor.removeAttribute('style');
    return {
      baseline: !!(hit && (hit === menu || menu.contains(hit))),
      fixed: !!(fixedHit && (fixedHit === menu || menu.contains(fixedHit)))
    };
  });
  assert.equal(baselineOverlay.baseline, false, 'v596 stacking context fixture must reproduce neighbor overlap');
  assert.equal(baselineOverlay.fixed, true, 'row-level stacking fix must keep menu above neighbor');
  const menuHit = await row(1).locator('.step-mobile-menu').evaluate(el => {
    const box = el.getBoundingClientRect();
    const x = box.left + Math.min(12, Math.max(1, box.width / 2));
    const y = box.top + Math.min(12, Math.max(1, box.height / 2));
    const hit = document.elementFromPoint(x, y);
    return { inside: !!(hit && (hit === el || el.contains(hit))), tag: hit && hit.tagName };
  });
  assert.equal(menuHit.inside, true, 'opened menu must be above adjacent step rows');
  assert.deepEqual(await row(1).locator('.step-mobile-action span:last-child').allTextContents(),
    ['Сменить на „Увы“', 'Снять отметку', 'Удалить']);
  assert.equal(await row(1).locator('.step-mobile-action-past-toggle').isDisabled(), false);
  await row(1).locator('.step-mobile-action-past-toggle').tap();
  await page.waitForFunction(() => {
    const el = document.querySelector('#steps-list [data-step-id="1"]');
    return el && el.classList.contains('step-waived');
  });
  await row(1).locator('.step-mobile-menu-toggle').tap();
  assert.deepEqual(await row(1).locator('.step-mobile-action span:last-child').allTextContents(),
    ['Сменить на „Успех“', 'Снять отметку', 'Удалить']);
  await row(1).locator('.step-mobile-action-past-clear').tap();
  await row(1).locator('.step-done-btn').waitFor({ state: 'attached' });
  const todayLibrary = row(5);
  assert.equal(await todayLibrary.locator('.step-today-clear').count(), 1,
    'daily library reading step uses the ordinary today menu');
  await todayLibrary.locator('.step-mobile-menu-toggle').tap();
  assert.deepEqual(await todayLibrary.locator('.step-mobile-action span:last-child').allTextContents(),
    ['Сменить на „Увы“', 'Снять отметку', 'Удалить']);
  await todayLibrary.locator('.step-mobile-action.step-today-clear').tap();
  await todayLibrary.locator('.step-done-btn').waitFor({ state: 'attached' });
  await todayLibrary.locator('.step-waived-btn').tap();
  await page.locator('#step-waived-skip').tap();
  await page.waitForFunction(() => document.querySelector('#steps-list [data-step-id="5"]')?.classList.contains('step-today-marked'));
  await todayLibrary.locator('.step-mobile-menu-toggle').tap();
  assert.deepEqual(await todayLibrary.locator('.step-mobile-action span:last-child').allTextContents(),
    ['Сменить на „Успех“', 'Снять отметку', 'Удалить']);
  await todayLibrary.locator('.step-mobile-action.step-today-clear').tap();
  await todayLibrary.locator('.step-done-btn').waitFor({ state: 'attached' });
  assert.equal(libraryBook.status, 'reading', 'daily mark must not change Library book status');
  const pastLibrary = row(6);
  await pastLibrary.scrollIntoViewIfNeeded();
  await pastLibrary.locator('.step-mobile-menu-toggle').tap();
  assert.deepEqual(await pastLibrary.locator('.step-mobile-action span:last-child').allTextContents(),
    ['Сменить на „Увы“', 'Снять отметку', 'Удалить']);
  await pastLibrary.locator('.step-mobile-action-past-toggle').tap();
  await page.waitForFunction(() => document.querySelector('#steps-list [data-step-id="6"]')?.classList.contains('step-waived'));
  await pastLibrary.locator('.step-mobile-menu-toggle').tap();
  assert.deepEqual(await pastLibrary.locator('.step-mobile-action span:last-child').allTextContents(),
    ['Сменить на „Успех“', 'Снять отметку', 'Удалить']);
  await pastLibrary.locator('.step-mobile-action-past-clear').tap();
  await pastLibrary.locator('.step-done-btn').waitFor({ state: 'attached' });
  assert.equal(libraryBook.status, 'reading', 'past mark must not change Library book status');
  for (const id of [2, 3]) {
    const r = row(id);
    let state = 'open';
    for (const next of ['done', 'waived', 'done', 'open', 'waived', 'open']) {
      const before = (await r.boundingBox()).y;
      const count = writes.length;
      const visualStarted = await page.evaluate(() => performance.now());
      if (state === 'open') {
        await r.locator(next === 'done' ? '.step-done-btn' : '.step-waived-btn').tap();
      } else {
        await r.locator('.step-mobile-menu-toggle').tap();
        assert.deepEqual(await r.locator('.step-mobile-action span:last-child').allTextContents(),
          ['Сменить на „' + (state === 'done' ? 'Увы' : 'Успех') + '“', 'Снять отметку', 'Удалить']);
        await r.locator(next === 'open' ? '.step-today-clear' : '.step-today-toggle').tap();
      }
      if (next === 'waived') await page.locator('#step-waived-skip').tap();
      await r.locator(next === 'open' ? '.step-done-btn' :
        next === 'done' ? '.step-today-toggle:has-text("Увы")' : '.step-today-toggle:has-text("Успех")')
        .waitFor({ state: 'attached' });
      const visualMs = await page.evaluate(start => performance.now() - start, visualStarted);
      visualSamples.push(visualMs);
      // Playwright tap includes mobile hit-target dispatch; the prior regression
      // was >1s. Keep a generous device-independent bound while proving the
      // optimistic path is well below that delay.
      assert(visualMs < 500, 'optimistic mark visual response was ' + visualMs + 'ms');
      assert.deepEqual(writes.slice(count), ['/dreams/8/steps/' + id]);
      const { completed, waived } = steps.find(x => x.id === id);
      const expectedColor = states[next][2];
      await page.waitForFunction(({ id, expectedColor }) => {
        const t = document.querySelector('#steps-list [data-step-id="' + id + '"] .step-title-text');
        return t && getComputedStyle(t).color === expectedColor;
      }, { id, expectedColor });
      const color = await r.locator('.step-title-text').evaluate(t => getComputedStyle(t).color);
      assert.deepEqual([completed, waived, color], states[next]);
      assert.deepEqual(await r.locator('button:visible').allTextContents(), next === 'open' ? ['✓', '−', '⋮'] : ['⋮']);
      assert(Math.abs((await r.boundingBox()).y - before) <= 1);
      state = next;
    }
  }
  // Прошлый неотмеченный день использует тот же оптимистичный путь и не
  // возвращает ленту к сегодняшнему дню.
  const pastDone = row(7);
  await pastDone.scrollIntoViewIfNeeded();
  const pastTop = await page.locator('.app-content').evaluate(el => el.scrollTop);
  await pastDone.locator('.step-done-btn').tap();
  await page.waitForFunction(() => {
    const el = document.querySelector('#steps-list [data-step-id="7"]');
    return el && el.classList.contains('step-past-marked');
  });
  assert.equal(steps.find(x => x.id === 7).completed, true);
  assert(Math.abs(await page.locator('.app-content').evaluate(el => el.scrollTop) - pastTop) <= 1);

  // Для прошлого неотмеченного дня минус с «Пропустить» также не открывает
  // кабинет заново и сохраняет положение списка.
  const pastWaived = row(8);
  await pastWaived.scrollIntoViewIfNeeded();
  await page.waitForTimeout(500);
  const pastWaivedTop = await page.locator('.app-content').evaluate(el => el.scrollTop);
  await page.evaluate(() => {
    window.__p67Samples = [];
    window.__p67Monitor = setInterval(() => {
      const loading = document.getElementById('profile-loading');
      const content = document.querySelector('.app-content');
      window.__p67Samples.push({ loadingHidden: !loading || loading.classList.contains('hidden'), contentHidden: !content || content.classList.contains('hidden') });
    }, 20);
  });
  await pastWaived.locator('.step-waived-btn').tap();
  await page.locator('#step-waived-skip').tap();
  await page.waitForFunction(() => {
    const el = document.querySelector('#steps-list [data-step-id="8"]');
    return el && el.classList.contains('step-past-marked');
  });
  assert.equal(steps.find(x => x.id === 8).waived, true);
  assert(Math.abs(await page.locator('.app-content').evaluate(el => el.scrollTop) - pastWaivedTop) <= 1);
  const samples = await page.evaluate(() => { clearInterval(window.__p67Monitor); return window.__p67Samples || []; });
  assert(samples.length > 0 && samples.every(s => s.loadingHidden && !s.contentHidden));
  assert.equal(await page.locator('#profile-loading').evaluate(el => el.classList.contains('hidden')), true);
  // Отдельно проверяем задержанный ответ: DOM меняется до завершения PATCH.
  const delayed = row(2);
  patchDelay = 350;
  const delayedStarted = await page.evaluate(() => performance.now());
  await delayed.locator('.step-done-btn').tap();
  await page.waitForFunction(() => {
    const el = document.querySelector('#steps-list [data-step-id="2"]');
    return el && el.classList.contains('step-today-marked');
  });
  const delayedVisualMs = await page.evaluate(start => performance.now() - start, delayedStarted);
  visualSamples.push(delayedVisualMs);
  assert(delayedVisualMs < 500);
  await page.waitForTimeout(400);
  assert.equal(steps.find(x => x.id === 2).completed, true);
  // Ошибка сохранения возвращает исходное состояние после уже показанного
  // оптимистичного изменения.
  failNext = true;
  await delayed.locator('.step-mobile-menu-toggle').tap();
  await delayed.locator('.step-today-clear').tap();
  await delayed.locator('.step-done-btn').waitFor({ state: 'attached' });
  await page.waitForTimeout(50);
  assert.equal(steps.find(x => x.id === 2).completed, true);
  assert.deepEqual(errors, []);
  await ctx.close();
  console.log('PASS P-67', width, 'ordinary and series, six transitions each; visual_ms=' + Math.min(...visualSamples).toFixed(1) + '-' + Math.max(...visualSamples).toFixed(1));
}
(async () => {
  const browser = await chromium.launch();
  try {
    for (const [w, h] of [[320, 640], [360, 740], [390, 844]]) await check(browser, w, h);
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
