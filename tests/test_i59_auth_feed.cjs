// Regression: the authenticated feed must page older posts and park offscreen media.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');

const root = path.resolve(__dirname, '..');
const origin = 'https://i59.invalid';
const user = { id: 701, name: 'Тест', surname: 'Ленты' };
const first = Array.from({ length: 40 }, (_, i) => ({
  id: 1000 - i,
  type: 'news',
  author: 'Житель ' + i,
  date: '2026-12-17',
  created_at: '2026-12-17T10:' + String(i).padStart(2, '0') + ':00Z',
  payload: { kind: 'Новость', text: 'Публикация ' + i, image: '/media/feed-' + i + '.jpg' },
  reactions: {}, my_reactions: []
}));
const second = Array.from({ length: 12 }, (_, i) => ({
  id: 960 - i,
  type: 'news',
  author: 'Житель старой ленты ' + i,
  date: '2026-12-16',
  created_at: '2026-12-16T10:' + String(i).padStart(2, '0') + ':00Z',
  payload: { kind: 'Новость', text: 'Старая публикация ' + i, image: '/media/old-' + i + '.jpg' },
  reactions: {}, my_reactions: []
}));

async function main() {
  const browser = await chromium.launch({ headless: true });
  for (const width of [320, 360, 390]) {
    const context = await browser.newContext({ viewport: { width, height: 844 }, isMobile: true,
      hasTouch: true, timezoneId: 'Europe/Moscow', serviceWorkers: 'block' });
    const imageRequests = [];
    const feedRequests = [];
    await context.route('**/*', async route => {
      const req = route.request();
      const url = new URL(req.url());
      if (url.origin !== origin) return route.abort();
      if (url.pathname === '/' || url.pathname.startsWith('/assets/')) {
        const file = path.join(root, url.pathname === '/' ? 'index.html' : url.pathname);
        return fs.existsSync(file) ? route.fulfill({ path: file }) : route.fulfill({ status: 404 });
      }
      if (url.pathname.startsWith('/media/')) {
        imageRequests.push(url.pathname);
        return route.fulfill({ status: 200, contentType: 'image/jpeg', body: Buffer.from('jpeg') });
      }
      if (url.pathname === '/feed') {
        feedRequests.push(url.search);
        const payload = url.searchParams.has('before') ? second : first;
        return route.fulfill({ json: {
          posts: payload,
          next_before: url.searchParams.has('before') ? null : 960,
          next_after: null
        } });
      }
      if (url.pathname === '/feed/demo') return route.fulfill({ json: { enabled: false } });
      if (url.pathname === '/users/me') return route.fulfill({ json: user });
      if (url.pathname === '/dreams') return route.fulfill({ json: { dreams: [] } });
      return route.fulfill({ json: [] });
    });
    const page = await context.newPage();
    await page.addInitScript(u => localStorage.setItem('savedUser', JSON.stringify(u)), user);
    await page.goto(origin);
    await page.locator('#header-link-island').tap();
    await page.locator('#island-feed .feed-post').first().waitFor();
    await page.waitForTimeout(250);
    assert(feedRequests.length >= 1 && feedRequests.length <= 2, 'initial authenticated feed request');
    assert.equal(await page.locator('#island-feed .feed-post').count(), 40);
    assert.equal(new Set(await page.locator('#island-feed .feed-post').evaluateAll(nodes => nodes.map(n => n.dataset.feedPostId))).size, 40);
    assert(imageRequests.length <= 4, 'only visible first-page media should request initially');
    const initialImages = imageRequests.length;
    assert((await page.locator('#island-feed img[data-island-feed-src]').count()) >= 38);
    const beforeScroll = await page.evaluate(() => window.scrollY);
    await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
    await page.waitForFunction(() => document.querySelectorAll('#island-feed .feed-post').length === 52);
    assert(feedRequests.some(search => search.includes('before=')), 'one cursor request for older posts');
    assert.equal(new Set(await page.locator('#island-feed .feed-post').evaluateAll(nodes => nodes.map(n => n.dataset.feedPostId))).size, 52);
    assert(imageRequests.length > initialImages, 'media requests must grow as older cards become visible');
    assert((await page.evaluate(() => window.scrollY)) >= beforeScroll, 'appending a page must not jump upward');
    await context.close();
  }
  await browser.close();
}

main().catch(error => { console.error(error); process.exitCode = 1; });
