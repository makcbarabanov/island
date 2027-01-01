(function () {
  'use strict';
  var KEY = 'island_installation_id';
  var shown = false;
  var loaded = false;
  function installationId() {
    try {
      var value = localStorage.getItem(KEY);
      if (value) return value;
      value = (window.crypto && window.crypto.randomUUID) ? window.crypto.randomUUID() : ('web-' + Date.now() + '-' + Math.random().toString(16).slice(2));
      localStorage.setItem(KEY, value);
      return value;
    } catch (_) { return null; }
  }
  function api(path, options) {
    options = options || {};
    options.credentials = 'include';
    options.headers = Object.assign({ 'Content-Type': 'application/json' }, options.headers || {});
    return fetch(path, options);
  }
  function isStandalone() {
    return window.matchMedia && window.matchMedia('(display-mode: standalone)').matches || window.navigator.standalone === true;
  }
  function recordInstall() {
    var id = installationId();
    if (!id || !isStandalone()) return;
    api('/pwa/install-device', { method: 'POST', body: JSON.stringify({ installation_id: id, source: 'automatic', platform: /iPhone|iPad/.test(navigator.userAgent) ? 'ios' : 'android', browser_context: 'pwa' }) }).catch(function () {});
  }
  function recordInstallEvent() {
    var id = installationId();
    if (!id) return;
    api('/pwa/install-device', { method: 'POST', body: JSON.stringify({ installation_id: id, source: 'automatic', platform: /iPhone|iPad/.test(navigator.userAgent) ? 'ios' : 'android', browser_context: 'pwa' }) }).catch(function () {});
  }
  function close(el) { if (el) el.remove(); shown = false; }
  function action(code, name, payload) {
    return api('/api/tim/advice/action', { method: 'POST', body: JSON.stringify({ action_id: (window.crypto && window.crypto.randomUUID ? window.crypto.randomUUID() : String(Date.now())), advice_code: code, action: name, installation_id: installationId(), payload: payload || {} }) });
  }
  function fetchState() {
    return api('/api/tim/advice/state?installation_id=' + encodeURIComponent(installationId() || ''))
      .then(function (r) { return r.ok ? r.json() : null; });
  }
  function ensureLauncher() {
    if (document.getElementById('tim-advice-launcher')) return;
    var b = document.createElement('button');
    b.id = 'tim-advice-launcher';
    b.type = 'button';
    b.textContent = 'Советы';
    b.addEventListener('click', function () { openManual(); });
    document.body.appendChild(b);
  }
  function openManual() {
    fetchState().then(function (state) {
      if (state && state.top) render(state.top, state.advice || [], 0);
    }).catch(function () {});
  }
  function render(item, adviceList, adviceIndex) {
    if (!item || shown) return;
    shown = true;
    var el = document.createElement('div');
    el.className = 'tim-advice-overlay';
    el.innerHTML = '<div class="tim-advice-card" role="dialog" aria-label="Совет Острова"><button class="tim-advice-close" aria-label="Закрыть">×</button><img src="/assets/ui/tz009-tim.png" alt="Тим" class="tim-advice-tim"><div class="tim-advice-body"><div class="tim-advice-progress"></div><h3></h3><p></p><div class="tim-advice-buttons"></div><div class="tim-advice-controls"></div></div></div>';
    var progress = el.querySelector('.tim-advice-progress');
    if (adviceList.length > 1) progress.textContent = 'Совет ' + (adviceIndex + 1) + ' из ' + adviceList.length;
    el.querySelector('h3').textContent = item.title || 'Совет Острова';
    el.querySelector('p').textContent = item.text || '';
    var buttons = el.querySelector('.tim-advice-buttons');
    (item.buttons || []).forEach(function (label) {
      var b = document.createElement('button'); b.type = 'button'; b.textContent = label;
      b.addEventListener('click', function () {
        if (label === 'Установить' && window.openInstallFromNotification) { close(el); window.openInstallFromNotification(); return; }
        if (label === 'Уже есть приложение') {
          api('/pwa/install-device', { method: 'POST', body: JSON.stringify({ installation_id: installationId(), source: 'manual', platform: /iPhone|iPad/.test(navigator.userAgent) ? 'ios' : 'android', browser_context: 'browser' }) }).catch(function () {}).finally(function () { action(item.code, 'dismiss').finally(function () { close(el); }); });
          return;
        }
        var map = { 'Позже': 'later', 'Не хочу': 'dismiss', 'Уже есть приложение': 'dismiss', 'Ознакомился': 'dismiss', 'Смотреть': 'video_opened', 'Посмотреть': 'showcase_visited', 'Да': 'showcase_visited', 'Добавить': 'dismiss', 'Добавить шаги': 'dismiss' };
        action(item.code, map[label] || 'dismiss').finally(function () {
          close(el);
          if ((label === 'Посмотреть' || label === 'Да') && typeof window.switchMenu === 'function') {
            window.switchMenu('showcase');
          }
          if (label === 'Добавить шаги' && typeof window.switchMenu === 'function') {
            window.switchMenu('dreams');
            if (item.dream_id && typeof window.openAddStepModal === 'function') {
              setTimeout(function () { window.openAddStepModal(item.dream_id); }, 250);
            }
          }
        });
      }); buttons.appendChild(b);
    });
    var controls = el.querySelector('.tim-advice-controls');
    if (adviceList.length > 1 && adviceIndex + 1 < adviceList.length) {
      var next = document.createElement('button');
      next.type = 'button'; next.className = 'tim-advice-next'; next.textContent = 'Следующий совет';
      next.addEventListener('click', function () { close(el); render(adviceList[adviceIndex + 1], adviceList, adviceIndex + 1); });
      controls.appendChild(next);
    }
    var disable = document.createElement('button');
    disable.type = 'button'; disable.className = 'tim-advice-disable'; disable.textContent = 'Не показывать советы автоматически';
    disable.addEventListener('click', function () { action(item.code, 'toggle_auto', { enabled: false }).finally(function () { close(el); }); });
    controls.appendChild(disable);
    el.querySelector('.tim-advice-close').addEventListener('click', function () { close(el); });
    document.body.appendChild(el);
    api('/api/tim/advice/claim', { method: 'POST', body: JSON.stringify({ action_id: (window.crypto && window.crypto.randomUUID ? window.crypto.randomUUID() : String(Date.now())), advice_code: item.code, installation_id: installationId(), action: 'claim' }) }).then(function (r) { if (r.ok) return api('/api/tim/advice/shown', { method: 'POST', body: JSON.stringify({ action_id: (window.crypto && window.crypto.randomUUID ? window.crypto.randomUUID() : String(Date.now())), advice_code: item.code, installation_id: installationId(), action: 'shown' }) }); }).catch(function () {});
  }
  function load() {
    if (loaded) return;
    var saved = null;
    try { saved = JSON.parse(localStorage.getItem('savedUser') || 'null'); } catch (_) {}
    if (!saved || !saved.id) return;
    loaded = true;
    recordInstall();
    ensureLauncher();
    fetchState().then(function (state) { if (state && state.auto_enabled && state.top) render(state.top, state.advice || [], 0); }).catch(function () {});
  }
  var style = document.createElement('style'); style.textContent = '.tim-advice-overlay{position:fixed;inset:0;background:rgba(0,0,0,.28);z-index:10000;display:flex;align-items:center;justify-content:center;padding:16px}.tim-advice-card{max-width:420px;width:100%;background:#fff;border-radius:18px;box-shadow:0 8px 30px rgba(0,0,0,.25);position:relative;overflow:hidden}.tim-advice-close{position:absolute;right:8px;top:4px;border:0;background:transparent;font-size:28px;color:#777;z-index:2}.tim-advice-tim{display:block;width:100%;max-height:170px;object-fit:contain;background:#fff4dc}.tim-advice-body{padding:16px;text-align:center}.tim-advice-progress{min-height:18px;color:#81908a;font-size:12px}.tim-advice-body h3{margin:0 0 8px;color:#244c3c}.tim-advice-body p{margin:0 0 14px;color:#4b5563}.tim-advice-buttons,.tim-advice-controls{display:flex;gap:8px;justify-content:center;flex-wrap:wrap}.tim-advice-buttons button,.tim-advice-controls button{border:0;border-radius:10px;padding:10px 14px;background:#0c9cb5;color:#fff;font-weight:600}.tim-advice-buttons button+button,.tim-advice-controls .tim-advice-disable{background:#eef2f2;color:#31504b}.tim-advice-next{background:#fff!important;color:#0c879c!important;border:1px solid #b9dce2!important}.tim-advice-disable{font-size:11px;padding:8px 10px!important}.tim-advice-controls{margin-top:10px}.tim-advice-controls:empty{display:none}.tim-advice-launcher{position:fixed;right:12px;top:80px;z-index:9000;border:1px solid #b9dce2;border-radius:999px;background:#fff;color:#0c879c;padding:8px 12px;font:inherit;font-size:12px;font-weight:600;box-shadow:0 2px 10px rgba(0,0,0,.12)}'; document.head.appendChild(style);
  window.timAdviceLoad = load;
  window.addEventListener('appinstalled', function () {
    recordInstallEvent();
    var overlay = document.querySelector('.tim-advice-overlay');
    if (overlay) close(overlay);
  });
  setTimeout(load, 900);
  document.addEventListener('visibilitychange', function () { if (!document.hidden) setTimeout(load, 300); });
}());
