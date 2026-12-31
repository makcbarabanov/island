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
  function close(el) { if (el) el.remove(); shown = false; }
  function action(code, name, payload) {
    return api('/api/tim/advice/action', { method: 'POST', body: JSON.stringify({ action_id: (window.crypto && window.crypto.randomUUID ? window.crypto.randomUUID() : String(Date.now())), advice_code: code, action: name, installation_id: installationId(), payload: payload || {} }) });
  }
  function render(item) {
    if (!item || shown) return;
    shown = true;
    var el = document.createElement('div');
    el.className = 'tim-advice-overlay';
    el.innerHTML = '<div class="tim-advice-card" role="dialog" aria-label="Совет Острова"><button class="tim-advice-close" aria-label="Закрыть">×</button><img src="/assets/ui/tz009-tim.png" alt="Тим" class="tim-advice-tim"><div class="tim-advice-body"><h3></h3><p></p><div class="tim-advice-buttons"></div></div></div>';
    el.querySelector('h3').textContent = item.title || 'Совет Острова';
    el.querySelector('p').textContent = item.text || '';
    var buttons = el.querySelector('.tim-advice-buttons');
    (item.buttons || []).forEach(function (label) {
      var b = document.createElement('button'); b.type = 'button'; b.textContent = label;
      b.addEventListener('click', function () {
        if (label === 'Установить' && window.openInstallFromNotification) { window.openInstallFromNotification(); return; }
        if (label === 'Уже есть приложение') {
          api('/pwa/install-device', { method: 'POST', body: JSON.stringify({ installation_id: installationId(), source: 'manual', platform: /iPhone|iPad/.test(navigator.userAgent) ? 'ios' : 'android', browser_context: 'browser' }) }).catch(function () {}).finally(function () { action(item.code, 'dismiss').finally(function () { close(el); }); });
          return;
        }
        var map = { 'Позже': 'later', 'Не хочу': 'dismiss', 'Уже есть приложение': 'dismiss', 'Ознакомился': 'dismiss', 'Смотреть': 'video_opened', 'Посмотреть': 'showcase_visited', 'Да': 'showcase_visited', 'Добавить': 'dismiss', 'Добавить шаги': 'dismiss' };
        action(item.code, map[label] || 'dismiss').finally(function () { close(el); });
      }); buttons.appendChild(b);
    });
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
    api('/api/tim/advice/state?installation_id=' + encodeURIComponent(installationId() || '')).then(function (r) { return r.ok ? r.json() : null; }).then(function (state) { if (state && state.auto_enabled && state.top) render(state.top); }).catch(function () {});
  }
  var style = document.createElement('style'); style.textContent = '.tim-advice-overlay{position:fixed;inset:0;background:rgba(0,0,0,.28);z-index:10000;display:flex;align-items:center;justify-content:center;padding:16px}.tim-advice-card{max-width:420px;width:100%;background:#fff;border-radius:18px;box-shadow:0 8px 30px rgba(0,0,0,.25);position:relative;overflow:hidden}.tim-advice-close{position:absolute;right:8px;top:4px;border:0;background:transparent;font-size:28px;color:#777;z-index:2}.tim-advice-tim{display:block;width:100%;max-height:170px;object-fit:contain;background:#fff4dc}.tim-advice-body{padding:16px;text-align:center}.tim-advice-body h3{margin:0 0 8px;color:#244c3c}.tim-advice-body p{margin:0 0 14px;color:#4b5563}.tim-advice-buttons{display:flex;gap:8px;justify-content:center;flex-wrap:wrap}.tim-advice-buttons button{border:0;border-radius:10px;padding:10px 14px;background:#0c9cb5;color:#fff;font-weight:600}.tim-advice-buttons button+button{background:#eef2f2;color:#31504b}'; document.head.appendChild(style);
  window.timAdviceLoad = load;
  setTimeout(load, 900);
  document.addEventListener('visibilitychange', function () { if (!document.hidden) setTimeout(load, 300); });
}());
