/* Глубокая ссылка /island/resident/{id}: модалка поверх фона, без шапки «Остров». */
(function () {
    var state = document.body.dataset.pageState;
    var residentId = document.body.dataset.residentId;
    var raw = document.getElementById('public-profile-data');

    function goFeed() {
        location.href = '/island/feed';
    }

    if (!window.IslandResidentProfile) {
        document.body.textContent = 'Профиль недоступен.';
        return;
    }

    if (state === 'invite') {
        IslandResidentProfile.open(residentId || '0', { invite: true });
        var checkInvite = setInterval(function () {
            if (!IslandResidentProfile.isOpen()) {
                clearInterval(checkInvite);
                goFeed();
            }
        }, 200);
        return;
    }

    if (state !== 'ok') {
        document.body.textContent = 'Профиль недоступен.';
        return;
    }

    var data = {};
    try { data = JSON.parse(raw ? raw.textContent : '{}'); } catch (e) { data = {}; }

    IslandResidentProfile.open(residentId, { data: data }).then(function () {
        var check = setInterval(function () {
            if (!IslandResidentProfile.isOpen()) {
                clearInterval(check);
                if (window.history.length > 1) history.back();
                else goFeed();
            }
        }, 200);
    });
})();
