(function () {
    var host = document.getElementById('public-profile');
    var raw = document.getElementById('public-profile-data');
    var state = document.body.dataset.pageState;
    var residentId = document.body.dataset.residentId;
    if (!host) return;

    var RETURN_KEY = 'island_profile_return';
    var SCROLL_KEY = 'island_profile_restore_scroll';

    function esc(value) {
        return String(value == null ? '' : value)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function goBackToOrigin() {
        try {
            var rawReturn = sessionStorage.getItem(RETURN_KEY);
            if (rawReturn) {
                var data = JSON.parse(rawReturn);
                sessionStorage.removeItem(RETURN_KEY);
                if (data && typeof data.scroll === 'number') {
                    sessionStorage.setItem(SCROLL_KEY, String(data.scroll));
                }
                if (data && data.href && typeof data.href === 'string' && data.href.charAt(0) === '/') {
                    location.href = data.href;
                    return;
                }
            }
        } catch (e) {}
        if (window.history.length > 1) {
            history.back();
            return;
        }
        location.href = '/island/feed';
    }

    var chevronSvg = '<svg viewBox="0 0 16 16" aria-hidden="true"><path fill="currentColor" d="M5.2 2.8a1 1 0 0 1 1.4 0L11 7.2a1.1 1.1 0 0 1 0 1.6L6.6 13.2a1 1 0 1 1-1.4-1.4L8.8 8 5.2 4.2a1 1 0 0 1 0-1.4z"/></svg>';
    var backSvg = '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M15.4 4.6a1.2 1.2 0 0 1 0 1.7L10.7 11l4.7 4.7a1.2 1.2 0 1 1-1.7 1.7l-5.5-5.5a1.2 1.2 0 0 1 0-1.7l5.5-5.5a1.2 1.2 0 0 1 1.7 0z"/></svg>';
    var helpSvg = '<svg viewBox="0 0 16 16" aria-hidden="true"><path fill="currentColor" d="M8 1.5a3 3 0 0 0-3 3v1H4a2 2 0 0 0-2 2v5a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V7.5a2 2 0 0 0-2-2h-1V4.5a3 3 0 0 0-3-3zm-1.5 3a1.5 1.5 0 1 1 3 0v1h-3v-1z"/></svg>';

    if (state === 'invite') {
        host.innerHTML = ''
            + '<div class="profile-invite">'
            + '<h1>Профиль жителя</h1>'
            + '<p>Профили жителей Острова доступны после регистрации. Зарегистрируйся, чтобы открывать страницы жителей, смотреть их мечты и поддерживать путь друг друга.</p>'
            + '<div class="profile-invite-actions">'
            + '<a class="profile-invite-primary" href="/?stay=1&amp;register=1">Зарегистрироваться</a>'
            + '<a class="profile-invite-secondary" href="/?stay=1&amp;login=1">Войти</a>'
            + '<a class="profile-invite-continue" href="/island/feed">Продолжить смотреть ленту</a>'
            + '</div></div>';
        return;
    }

    if (state !== 'ok') {
        host.textContent = 'Профиль недоступен.';
        return;
    }

    var island = document.getElementById('public-island');
    if (island) island.classList.add('profile-page');
    var guestHeader = island && island.querySelector('header.feed-author');
    if (guestHeader) guestHeader.hidden = true;

    var data = {};
    try { data = JSON.parse(raw ? raw.textContent : '{}'); } catch (e) { data = {}; }

    function photo(url) {
        if (!url) return '<span class="profile-photo" aria-hidden="true"></span>';
        return '<img class="profile-photo" alt="" src="' + esc(url) + '" onerror="this.replaceWith(Object.assign(document.createElement(\'span\'), {className: \'profile-photo\'}))">';
    }

    var fullName = [data.name, data.surname].filter(Boolean).join(' ') || 'Житель Острова';
    var avatar = data.avatar_url
        ? '<img alt="" src="' + esc(data.avatar_url) + '" onerror="this.replaceWith(Object.assign(document.createElement(\'span\'), {className: \'profile-avatar-fallback\', textContent: \'' + esc(fullName.slice(0, 1)) + '\'}))">'
        : '<span class="profile-avatar-fallback" aria-hidden="true">' + esc(fullName.slice(0, 1)) + '</span>';

    var status = data.status || {};
    var statusCode = status.code || 'island_resident';
    var statusTitle = status.title || 'Житель Острова';
    var statusClass = statusCode === 'dream_creator' ? ' profile-status is-dream-creator' : ' profile-status';
    var meta = '<p class="' + statusClass.trim() + '">' + esc(statusTitle) + '</p>';
    if (data.since) meta += '<p class="profile-meta">На Острове с ' + esc(data.since) + '</p>';

    var counts = data.counts || {};
    var currentSection = { key: 'current', title: 'Мечты сейчас · ' + (counts.current || 0) };
    var otherSections = [
        { key: 'fulfilled', title: 'Мечты сбылись · ' + (counts.fulfilled || 0) },
        { key: 'helped', title: data.help_heading || 'Помог/Помогла 0 людям исполнить 0 мечт' }
    ];
    if (data.books_visible) {
        otherSections.push({ key: 'books', title: data.books_heading || 'Прочитал/Прочитала 0 книг' });
    }

    function accordionHtml(section) {
        return '<div class="profile-accordion-item" data-section="' + section.key + '">'
            + '<button type="button" class="profile-accordion-head" aria-expanded="false"><span>' + esc(section.title) + '</span>'
            + '<span class="profile-accordion-chevron" aria-hidden="true">' + chevronSvg + '</span></button>'
            + '<div class="profile-accordion-body"></div></div>';
    }

    var html = ''
        + '<div class="profile-topbar">'
        + '<button type="button" class="profile-back" aria-label="Назад">' + backSvg + '</button>'
        + '<h1 class="profile-topbar-title">Профиль жителя</h1>'
        + '<span class="profile-topbar-spacer" aria-hidden="true"></span>'
        + '</div>'
        + '<div class="profile-head">' + avatar + '<div class="profile-head-text"><h1>' + esc(fullName) + '</h1>' + meta + '</div></div>';
    if (data.newcomer) {
        html += '<p class="profile-newcomer">Наш новый житель только осваивается на Острове, размышляет о своих мечтах и выбирает, какую исполнить первой</p>';
    }
    html += '<div class="profile-panel profile-panel-current">' + accordionHtml(currentSection) + '</div>';
    html += '<div class="profile-panel">' + otherSections.map(accordionHtml).join('') + '</div>';
    html += '<button type="button" class="profile-ok">Ок</button>';
    host.innerHTML = html;

    function renderItems(section, items) {
        if (!items.length) return '<p class="profile-empty">Пока пусто.</p>';
        if (section === 'books') {
            return items.map(function (book) {
                return '<div class="profile-book"><strong>' + esc(book.title) + '</strong><span>' + esc(book.author) + '</span></div>';
            }).join('');
        }
        return items.map(function (item) {
            var extra = '';
            if (section === 'current') {
                extra = '<button type="button" class="profile-help">' + helpSvg + '<span>Помочь</span></button><p class="profile-help-note" hidden></p>';
            } else if (section === 'fulfilled' && Number(item.times) > 1) {
                extra = '<p class="profile-card-note">Сбылась ×' + esc(item.times) + '</p>';
            } else if (section === 'helped') {
                extra = '<p class="profile-card-note"><a href="/island/resident/' + encodeURIComponent(item.owner_id) + '">' + esc(item.owner_name) + '</a>'
                    + (Number(item.times) > 1 ? ' · ×' + esc(item.times) : '') + '</p>';
            }
            return '<div class="profile-card">' + photo(item.photo_url) + '<div class="profile-card-main"><p class="profile-card-title">' + esc(item.title) + '</p>' + extra + '</div></div>';
        }).join('');
    }

    function loadSection(item) {
        var body = item.querySelector('.profile-accordion-body');
        if (item.dataset.loaded === '1') return Promise.resolve();
        return fetch('/api/public/island/residents/' + encodeURIComponent(residentId) + '/sections/' + encodeURIComponent(item.dataset.section), {
            cache: 'no-store',
            credentials: 'same-origin'
        })
            .then(function (response) { return response.ok ? response.json() : Promise.reject(); })
            .then(function (payload) {
                body.innerHTML = renderItems(item.dataset.section, payload.items || []);
                item.dataset.loaded = '1';
            })
            .catch(function () {
                body.innerHTML = '<p class="profile-empty">Не удалось загрузить раздел.</p>';
            });
    }

    host.addEventListener('click', function (event) {
        if (event.target.closest('.profile-back') || event.target.closest('.profile-ok')) {
            goBackToOrigin();
            return;
        }
        var help = event.target.closest('.profile-help');
        if (help) {
            var note = help.parentElement.querySelector('.profile-help-note');
            if (note) {
                note.hidden = false;
                note.textContent = 'Ведутся технические работы. Скоро эта функция будет доступна';
            }
            return;
        }
        var head = event.target.closest('.profile-accordion-head');
        if (!head) return;
        var item = head.parentElement;
        var open = !item.classList.contains('open');
        item.classList.toggle('open', open);
        head.setAttribute('aria-expanded', open ? 'true' : 'false');
        if (open) loadSection(item);
    });

    var currentCount = Number(counts.current || 0);
    if (currentCount >= 1 && currentCount <= 3) {
        var first = host.querySelector('[data-section="current"]');
        if (first) {
            first.classList.add('open');
            first.querySelector('.profile-accordion-head').setAttribute('aria-expanded', 'true');
            loadSection(first).then(function () {
                var bottom = host.getBoundingClientRect().bottom;
                if (bottom > window.innerHeight) {
                    first.classList.remove('open');
                    first.querySelector('.profile-accordion-head').setAttribute('aria-expanded', 'false');
                }
            });
        }
    }
})();
