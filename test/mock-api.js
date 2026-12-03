(function () {
  'use strict';
  if (location.hostname !== 'test.islanddream.ru') return;
  var realFetch = window.fetch.bind(window);
  var dataPromise = realFetch('/test/mock-data.json', {cache: 'no-store'}).then(function (r) { return r.json(); });
  window.__islandTestMode = true;
  function response(body, status) {
    return new Response(JSON.stringify(body), {status: status || 200, headers: {'Content-Type': 'application/json'}});
  }
  window.fetch = function (input, options) {
    var url = typeof input === 'string' ? input : (input && input.url) || '';
    var path = url.replace(location.origin, '').split('?')[0];
    if (path === '/feed' || path === '/feed/demo') return dataPromise.then(function (d) { return response({enabled: true, label: 'Остров TEST', virtual_date: '2026-12-30', posts: d.posts, notices: []}); });
    if (path === '/api/public/island/feed') return dataPromise.then(function (d) { return response({posts: d.posts}); });
    if (path === '/users/me') return Promise.resolve(response({id: 1, name: 'Макс', surname: 'TEST', avatar_path: null}));
    if (path === '/feed/reactions' || path === '/feed/demo/reactions') return Promise.resolve(response({ok: true}));
    return Promise.resolve(response({detail: 'TEST mock: endpoint is not available'}, 404));
  };
})();
