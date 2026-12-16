// Local Chromium test. Intercept every request, including the external product page.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const root = path.resolve(__dirname, '..');
const origin = 'https://island.invalid';
const link = origin + '/?stay=1&login=1#dream=850';
const product = 'https://shop.example.org/product?ref=123&color=red#info';
const dream = { id: 850, user_id: 123, user_name: 'Наталья Пример', dream: 'Встретить рассвет на море', price: 12500, date: '2026-12-16' };
const user = { id: 999, name: 'Тест', surname: 'Проверка' };
const templates = {
  want: 'Привет, Наталья! Я хочу помочь тебе с мечтой «Встретить рассвет на море».\n\nНапиши, пожалуйста, как удобнее это сделать.\n\nСсылка на мечту: ' + link,
  helped: 'Наталья, я помог осуществить вашу мечту «Встретить рассвет на море»!\n\nПожалуйста, отметьте это в приложении.\n\n' + link
};

async function check(browser, width, height) {
  const ctx = await browser.newContext({ viewport: { width, height }, isMobile: true, hasTouch: true,
    locale: 'ru-RU', serviceWorkers: 'block', permissions: ['clipboard-read', 'clipboard-write'] });
  const p = await ctx.newPage();
  p.setDefaultTimeout(4500);
  const errors = [], writes = [], contacts = [];
  p.on('pageerror', e => errors.push(e.message));
  await p.addInitScript(u => localStorage.setItem('savedUser', JSON.stringify(u)), user);
  await ctx.route('**/*', async r => {
    const req = r.request(), url = new URL(req.url()), f = url.pathname;
    if (req.url().split('#')[0] === product.split('#')[0]) return r.fulfill({ contentType: 'text/html', body: 'Shop' });
    if (url.origin !== origin) return r.abort();
    if (f === '/' || f.startsWith('/assets/')) {
      const file = path.join(root, f === '/' ? 'index.html' : f);
      return fs.existsSync(file) ? r.fulfill({ path: file }) : r.fulfill({ status: 404 });
    }
    if (req.method() !== 'GET') writes.push(f);
    const json = obj => r.fulfill({ json: obj });
    if (f === '/users/me') return json(user);
    if (f === '/dreams') return json({ dreams: [] });
    if (f === '/feed/demo') return json({ enabled: false });
    if (f === '/feed') return json({ posts: [{
      type: 'day', author: dream.user_name, author_id: 123, id: 45, date: '2026-12-16', can_help: true,
      payload: { dreams: [{ id: 850, title: dream.dream, steps: [] }] }
    }] });
    if (f === '/dreams/showcase') return json({ dreams: [dream,
      { ...dream, id: 851, dream: 'Мечта без цены', price: null, date: '2026-12-15' },
      { ...dream, id: 852, dream: 'Очень дорогая мечта', price: 123456789, date: '2026-12-14' }
    ], counts: { all: 3 } });
    if (f === '/api/public/island/residents/123/sections/current') return json({ items: [{ id: 850, title: dream.dream }] });
    if (/^\/dreams\/\d+\/contact$/.test(f)) {
      contacts.push(f);
      if (f.includes('/852/')) await new Promise(done => setTimeout(done, 450));
      return json({ owner_first_name: f.includes('/851/') ? 'Лев' : 'Наталья',
        product_url: f.includes('/851/') ? null : product, telegram: '@example', contact_whatsapp: '70000000000',
        contact_max: 'https://max.ru/u/test', vk: 'https://vk.com/example', email: 'test@example.org' });
    }
    return json([]);
  });
  const modal = p.locator('#modal-help-dream');
  const message = modal.locator('textarea');
  const productLink = modal.locator('#modal-help-product-link');
  const close = () => modal.locator('#modal-help-close').tap();
  const read = () => p.evaluate(() => navigator.clipboard.readText());
  const geometry = async key => {
    const info = await modal.evaluate(m => {
      const field = m.querySelector('.modal-help-message-wrap').getBoundingClientRect();
      return [...m.querySelectorAll('.modal-help-tab')].map(t => {
        const css = getComputedStyle(t), box = t.getBoundingClientRect();
        return { active: t.getAttribute('aria-selected'), name: t.dataset.helpTab, edge: box.bottom - field.top,
          border: css.borderBottomColor, bg: css.backgroundColor, opacity: css.opacity, end: box.right, limit: field.right };
      });
    });
    for (const t of info) {
      assert(Math.abs(t.edge - 1) < 0.1 && t.end <= t.limit, JSON.stringify(t));
      assert.equal(t.active, String(t.name === key));
      assert.equal(t.border, t.name === key ? t.bg : 'rgb(143, 143, 143)');
      if (t.name === key) assert.equal(t.opacity, '1');
    }
    assert(await modal.locator('.modal').evaluate(m => m.scrollWidth <= m.clientWidth));
  };
  try {
    await p.goto(origin);
    for (const id of ['new', 'edit']) {
      assert.equal(await p.locator('label[for="' + id + '-dream-product-url"]').textContent(), 'Где купить (ссылка на товар)');
    }
    await p.locator('#header-link-showcase').tap();
    const priceBox = await p.locator('.showcase-price').first().boundingBox();
    const coverBox = await p.locator('.showcase-cover').first().boundingBox();
    const priceSlot = await p.locator('.showcase-price-slot').first().boundingBox();
    const dateSlot = await p.locator('.showcase-date-slot').first().boundingBox();
    assert(priceBox && coverBox && priceBox.y >= coverBox.y + coverBox.height - 1,
      JSON.stringify({ priceBox, coverBox }));
    assert(priceSlot && dateSlot && dateSlot.y >= priceSlot.y + priceSlot.height - 1,
      JSON.stringify({ priceSlot, dateSlot }));
    for (const card of await p.locator('.showcase-card').all()) {
      const cover = await card.locator('.showcase-cover').boundingBox();
      const price = await card.locator('.showcase-price-slot').boundingBox();
      const date = await card.locator('.showcase-date-slot').boundingBox();
      assert(cover && price && date && price.y >= cover.y + cover.height - 1 && date.y >= price.y + price.height - 1);
    }
    assert.equal(await p.locator('.showcase-card[data-dream-id="851"] .showcase-price').count(), 0);
    assert.match(await p.locator('.showcase-card[data-dream-id="852"] .showcase-price').innerText(), /млн|млрд/);
    await p.locator('.showcase-help-link').first().tap();
    await productLink.waitFor();
    assert.equal(await productLink.innerText(), '🛒 Где купить ↗');
    assert.equal(await productLink.getAttribute('href'), product);
    assert.equal(await productLink.getAttribute('rel'), 'noopener noreferrer');
    assert.match(await modal.locator('#modal-help-price').innerText(), /12,5/);
    const before = writes.slice();
    for (const key of ['want', 'helped']) {
      if (key === 'helped') await modal.locator('[data-help-tab=helped]').tap();
      await geometry(key);
      assert.equal(await message.inputValue(), templates[key]);
      await modal.locator('#modal-help-copy').tap();
      await p.waitForFunction(async text => (await navigator.clipboard.readText()) === text, templates[key]);
      for (const channel of ['telegram', 'whatsapp', 'email']) {
        const href = await modal.locator('a.is-' + channel).getAttribute('href');
        assert.equal(new URL(href).searchParams.get(channel === 'email' ? 'body' : 'text'), templates[key]);
      }
      assert.equal(await modal.locator('.irp-contact').count(), 5);
      assert.equal(await modal.locator('.is-max').getAttribute('href'), 'https://max.ru/u/test');
      assert.equal(await modal.locator('.is-vk').getAttribute('href'), 'https://vk.com/example');
    }
    assert.deepEqual(writes, before);
    assert.equal(contacts.length, 1);
    await modal.locator('#modal-help-product-copy').tap();
    assert.equal(await read(), product);
    const [shop] = await Promise.all([ctx.waitForEvent('page'), productLink.tap()]);
    await shop.waitForURL(product, { timeout: 4000 });
    assert.equal(await shop.evaluate(() => window.opener), null);
    await shop.close();
    await close();
    assert(await p.locator('#showcase-block').isVisible());
    await p.locator('#header-link-island').tap();
    await p.locator('#island-feed [data-feed-help=dream]').first().tap();
    await productLink.waitFor();
    await geometry('want');
    assert.equal(await message.inputValue(), templates.want);
    await close();
    await p.evaluate(() => IslandResidentProfile.open('123', { data: { id: 123, name: 'Наталья', surname: 'Пример', counts: { current: 1 } } }));
    await p.locator('.irp-help').tap();
    await productLink.waitFor();
    assert.equal(await message.inputValue(), templates.want);
    await close();
    assert(await p.evaluate(() => IslandResidentProfile.isOpen()));
    await p.evaluate(() => IslandResidentProfile.close());
    await p.evaluate(d => openHelpModal({ ...d, id: 852 }), dream);
    await modal.locator('[data-help-tab=helped]').tap();
    await close();
    await p.evaluate(d => openHelpModal({ ...d, id: 851, user_name: 'Лев Тестов' }), dream);
    await modal.locator('a.is-telegram').waitFor();
    await p.waitForTimeout(500);
    assert.equal(await modal.locator('#modal-help-product').evaluate(el => el.offsetHeight), 0);
    assert.equal(await productLink.getAttribute('href'), null);
    assert.match(await message.inputValue(), /^Привет, Лев!.*\n\n.*\n\n.*#dream=851$/);
    await close();
    await p.evaluate(() => openHelpModal({ id: 851, dream: 'Книга', user_name: 'Лев' }));
    await modal.locator('a.is-telegram').waitFor();
    assert.equal(await modal.locator('#modal-help-dream-meta').evaluate(el => el.offsetHeight), 0);
    await close();
    const inputs = ['javascript:alert(1)', 'data:text/html,x', '//example.org', 'https://', 'https://a:b@evil.invalid',
      'https://exa mple.org', 'https://a\\@example.org', '', 'http://example.org/x', product];
    assert.deepEqual(await p.evaluate(items => items.map(safeProductLink), inputs),
      [...Array(8).fill(''), 'http://example.org/x', product]);
    assert.deepEqual(errors, []);
    console.log('PASS', width, 'tabs, clipboard, contacts, product link, three entry points, no link, delayed responses, URL validation');
  } finally { await ctx.close(); }
}
(async () => {
  const b = await chromium.launch();
  try { for (const [w, h] of [[320, 640], [360, 740], [390, 844]]) await check(b, w, h); }
  finally { await b.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
