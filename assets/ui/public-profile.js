(function () {
    var host = document.getElementById('public-profile');
    var raw = document.getElementById('public-profile-data');
    var state = document.body.dataset.pageState;
    var residentId = document.body.dataset.residentId;
    if (!host) return;

    var RETURN_KEY = 'island_profile_return';
    var SCROLL_KEY = 'island_profile_restore_scroll';
    var ASSET_V = '543';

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

    var chevronUp = '<span class="profile-accordion-chevron profile-accordion-chevron-up" aria-hidden="true"><svg viewBox="0 0 16 16"><path fill="currentColor" d="M3.2 10.3a1 1 0 0 1 0-1.4L7.2 5a1.1 1.1 0 0 1 1.6 0l4 3.9a1 1 0 1 1-1.4 1.4L8 6.8l-3.4 3.5a1 1 0 0 1-1.4 0z"/></svg></span>';
    var chevronDown = '<span class="profile-accordion-chevron profile-accordion-chevron-down" aria-hidden="true"><svg viewBox="0 0 16 16"><path fill="currentColor" d="M3.2 5.7a1 1 0 0 1 1.4 0L8 9.2l3.4-3.5a1 1 0 1 1 1.4 1.4L8.8 11a1.1 1.1 0 0 1-1.6 0L3.2 7.1a1 1 0 0 1 0-1.4z"/></svg></span>';
    var chevronRight = '<span class="profile-accordion-chevron profile-accordion-chevron-right" aria-hidden="true"><svg viewBox="0 0 16 16"><path fill="currentColor" d="M5.2 2.8a1 1 0 0 1 1.4 0L11 7.2a1.1 1.1 0 0 1 0 1.6L6.6 13.2a1 1 0 1 1-1.4-1.4L8.8 8 5.2 4.2a1 1 0 0 1 0-1.4z"/></svg></span>';
    var backSvg = '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M15.4 4.6a1.2 1.2 0 0 1 0 1.7L10.7 11l4.7 4.7a1.2 1.2 0 1 1-1.7 1.7l-5.5-5.5a1.2 1.2 0 0 1 0-1.7l5.5-5.5a1.2 1.2 0 0 1 1.7 0z"/></svg>';
    var helpSvg = '<svg viewBox="0 0 16 16" aria-hidden="true"><path fill="currentColor" d="M8 1.5a3 3 0 0 0-3 3v1H4a2 2 0 0 0-2 2v5a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V7.5a2 2 0 0 0-2-2h-1V4.5a3 3 0 0 0-3-3zm-1.5 3a1.5 1.5 0 1 1 3 0v1h-3v-1z"/></svg>';
    var palmSvg = '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="#fff" d="M12.2 20.5c-.4 0-.8-.3-.8-.8V12c0-.2.1-.4.2-.5C9.2 9.8 7 9.2 5.2 9.6c-.3.1-.6 0-.7-.3-.1-.3 0-.6.3-.7 2.4-.5 5.1.3 7.4 2.5.2-2.4 1.4-4.6 3.4-5.8.3-.2.6-.1.8.2.2.3.1.6-.2.8-1.5.9-2.5 2.6-2.7 4.6 1.9-1.6 4.3-2.1 6.2-1.4.3.1.5.5.3.8-.1.3-.5.5-.8.3-1.5-.5-3.4 0-5 1.5l.1.4v8.4c0 .5-.3.8-.8.8h-.3z"/></svg>';
    var bellSvg = '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" d="M6.5 16.5h11l-1.2-1.3V11a4.3 4.3 0 1 0-8.6 0v4.2L6.5 16.5z"/><path fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" d="M10.2 18.2a1.8 1.8 0 0 0 3.6 0"/></svg>';
    var menuSvg = '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M4 7h16v1.8H4V7zm0 4.1h16v1.8H4v-1.8zm0 4.1h16V17H4v-1.8z"/></svg>';
    var crownSvg = '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="#fff" d="M4.2 16.8 5.6 9.2l3.7 3.2L12 6.5l2.7 5.9 3.7-3.2 1.4 7.6H4.2z"/><path fill="#fff" d="M5 18.2h14v1.6H5z"/></svg>';
    var pinSvg = '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M12 21s6-5.2 6-10.2A6 6 0 0 0 6 10.8C6 15.8 12 21 12 21z" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><circle cx="12" cy="10.5" r="2.2" stroke="currentColor" stroke-width="1.8"/></svg>';

    var SECTION_ICONS = {
        current: '/assets/ui/profile-icons/icon-dreams-now.svg?v=' + ASSET_V,
        fulfilled: '/assets/ui/profile-icons/icon-dreams-done.svg?v=' + ASSET_V,
        helped: '/assets/ui/profile-icons/icon-helped.svg?v=' + ASSET_V,
        books: '/assets/ui/profile-icons/icon-books.svg?v=' + ASSET_V
    };

    var CONTACT_ICONS = {
        telegram: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M11.944 0A12 12 0 0 0 0 12a12 12 0 0 0 12 12 12 12 0 0 0 12-12A12 12 0 0 0 12 0a12 12 0 0 0-.056 0zm4.962 7.224c.1-.002.321.023.465.14a.506.506 0 0 1 .171.325c.016.093.036.306.02.472-.18 1.898-.962 6.502-1.36 8.627-.168.9-.499 1.201-.82 1.23-.696.065-1.225-.46-1.9-.902-1.056-.693-1.653-1.124-2.678-1.8-1.185-.78-.417-1.21.258-1.91.177-.184 3.247-2.977 3.307-3.23.007-.032.014-.15-.056-.212s-.174-.041-.249-.024c-.106.024-1.793 1.14-5.061 3.345-.48.33-.913.49-1.302.48-.428-.008-1.252-.241-1.865-.44-.752-.245-1.349-.374-1.297-.789.027-.216.325-.437.893-.663 3.498-1.524 5.83-2.529 6.998-3.014 3.332-1.386 4.025-1.627 4.476-1.635z"/></svg>',
        max: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" aria-hidden="true"><path fill="currentColor" d="M50.7571 0.261719C78.2929 0.261719 99.8857 22.5974 99.8857 50.1474C99.8857 77.6974 77.6071 99.4903 51.0214 99.4903C41.5857 99.4903 37.0143 98.1617 29.65 92.9474C29.1429 92.5903 28.45 92.6831 28.0214 93.1403C22.3571 99.1831 7.85 103.426 7.18571 95.176C7.18571 80.7903 0 71.4474 0 49.876C0 21.5546 23.2214 0.261719 50.7571 0.261719ZM51.5286 24.8117C38.4643 24.126 28.2643 33.1974 26.0143 47.3831C24.15 59.1332 27.45 73.4546 30.2786 74.176C31.4786 74.4832 34.3571 72.276 36.4571 70.2974C36.85 69.926 37.45 69.8617 37.9071 70.1474C41.1786 72.1474 44.8786 73.6474 48.9571 73.8617C62.3714 74.5617 74.2571 64.0617 74.9643 50.6474C75.6643 37.2331 64.9429 25.5046 51.5286 24.8046V24.8117Z"/></svg>',
        vk: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="m9.489.004.729-.003h3.564l.73.003.914.01.433.007.418.011.403.014.388.016.374.021.36.025.345.03.333.033c1.74.196 2.933.616 3.833 1.516s1.32 2.092 1.516 3.833l.034.333.029.346.025.36.02.373.025.588.012.41.013.644.009.915.004.98-.001 3.313-.003.73-.01.914-.007.433-.011.418-.014.403-.016.388-.021.374-.025.36-.03.345-.033.333c-.196 1.74-.616 2.933-1.516 3.833s-2.092 1.32-3.833 1.516l-.333.034-.346.029-.36.025-.373.02-.588.025-.41.012-.644.013-.915.009-.98.004-3.313-.001-.73-.003-.914-.01-.433-.007-.418-.011-.403-.014-.388-.016-.374-.021-.36-.025-.345-.03-.333-.033c-1.74-.196-2.933-.616-3.833-1.516S.367 20.221.171 18.48l-.034-.333-.029-.346-.025-.36-.02-.373-.025-.588-.012-.41-.013-.644-.009-.915-.004-.98.001-3.313.003-.73.01-.914.007-.433.011-.418.014-.403.016-.388.021-.374.025-.36.03-.345.033-.333c.196-1.74.616-2.933 1.516-3.833S3.779.367 5.52.171l.333-.034.346-.029.36-.025.373-.02.588-.025.41-.012.644-.013zM6.79 7.3H4.05c.13 6.24 3.25 9.99 8.72 9.99h.31v-3.57c2.01.2 3.53 1.67 4.14 3.57h2.84c-.78-2.84-2.83-4.41-4.11-5.01 1.28-.74 3.08-2.54 3.51-4.98h-2.58c-.56 1.98-2.22 3.78-3.8 3.95V7.3H10.5v6.92c-1.6-.4-3.62-2.34-3.71-6.92"/></svg>',
        whatsapp: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M17.472 14.382c-.297-.149-1.758-.867-2.03-.967-.273-.099-.471-.148-.67.15-.197.297-.767.966-.94 1.164-.173.199-.347.223-.644.075-.297-.15-1.255-.463-2.39-1.475-.883-.788-1.48-1.761-1.653-2.059-.173-.297-.018-.458.13-.606.134-.133.298-.347.446-.52.149-.174.198-.298.298-.497.099-.198.05-.371-.025-.52-.075-.149-.669-1.612-.916-2.207-.242-.579-.487-.5-.669-.51-.173-.008-.371-.01-.57-.01-.198 0-.52.074-.792.372-.272.297-1.04 1.016-1.04 2.479 0 1.462 1.065 2.875 1.213 3.074.149.198 2.096 3.2 5.077 4.487.709.306 1.262.489 1.694.625.712.227 1.36.195 1.871.118.571-.085 1.758-.719 2.006-1.413.248-.694.248-1.289.173-1.413-.074-.124-.272-.198-.57-.347m-5.421 7.403h-.004a9.87 9.87 0 0 1-5.031-1.378l-.361-.214-3.741.982.998-3.648-.235-.374a9.86 9.86 0 0 1-1.51-5.26c.001-5.45 4.436-9.884 9.888-9.884 2.64 0 5.122 1.03 6.988 2.898a9.825 9.825 0 0 1 2.893 6.994c-.003 5.45-4.435 9.884-9.885 9.884m8.413-18.297A11.815 11.815 0 0 0 12.05 0C5.495 0 .16 5.335.157 11.892c0 2.096.547 4.142 1.588 5.945L.057 24l6.305-1.654a11.882 11.882 0 0 0 5.683 1.448h.005c6.554 0 11.89-5.335 11.893-11.893a11.821 11.821 0 0 0-3.48-8.413z"/></svg>',
        email: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" aria-hidden="true"><g fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="2.5" y="5" width="19" height="14" rx="2"/><path d="m3 7 9 6 9-6"/></g></svg>'
    };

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
    var status = data.status || {};
    var statusCode = status.code || 'island_resident';
    var statusTitle = status.title || 'Житель Острова';
    var isCreator = statusCode === 'dream_creator';

    var avatarInner = data.avatar_url
        ? '<img alt="" src="' + esc(data.avatar_url) + '" onerror="this.replaceWith(Object.assign(document.createElement(\'span\'), {className: \'profile-avatar-fallback\', textContent: \'' + esc(fullName.slice(0, 1)) + '\'}))">'
        : '<span class="profile-avatar-fallback" aria-hidden="true">' + esc(fullName.slice(0, 1)) + '</span>';
    var crownBadge = isCreator
        ? '<span class="profile-avatar-crown" aria-hidden="true">' + crownSvg + '</span>'
        : '';
    var avatar = '<div class="profile-avatar-wrap">' + avatarInner + crownBadge + '</div>';

    var statusHtml = isCreator
        ? '<span class="profile-status-pill">' + crownSvg + '<span>' + esc(statusTitle) + '</span></span>'
        : '<p class="profile-status-text">' + esc(statusTitle) + '</p>';

    var city = (data.city || '').trim();
    var cityHtml = city
        ? '<p class="profile-city">' + pinSvg + '<span>' + esc(city) + '</span></p>'
        : '';

    var contacts = Array.isArray(data.public_contacts) ? data.public_contacts : [];
    var contactsHtml = '';
    if (contacts.length) {
        contactsHtml = '<div class="profile-contacts" role="list">' + contacts.map(function (c) {
            var key = c.channel || c.key || '';
            var icon = CONTACT_ICONS[key] || CONTACT_ICONS.email;
            var label = c.label || key;
            var href = c.url || c.href || '';
            if (href) {
                return '<a class="profile-contact is-' + esc(key) + '" role="listitem" href="' + esc(href) + '" target="_blank" rel="noopener noreferrer" aria-label="' + esc(label) + '">' + icon + '</a>';
            }
            return '<span class="profile-contact is-' + esc(key) + ' is-disabled" role="listitem" aria-label="' + esc(label) + '">' + icon + '</span>';
        }).join('') + '</div>';
    }

    var counts = data.counts || {};
    var sections = [
        { key: 'current', title: 'Мечты сейчас · ' + (counts.current || 0), linkChevron: false },
        { key: 'fulfilled', title: 'Мечты сбылись · ' + (counts.fulfilled || 0), linkChevron: false },
        { key: 'helped', title: data.help_heading || 'Помог/Помогла 0 людям исполнить 0 мечт', linkChevron: true }
    ];
    if (data.books_visible) {
        sections.push({ key: 'books', title: data.books_heading || 'Прочитал/Прочитала 0 книг', linkChevron: true });
    }

    function accordionHtml(section) {
        var icon = SECTION_ICONS[section.key]
            ? '<span class="profile-accordion-icon"><img src="' + esc(SECTION_ICONS[section.key]) + '" alt=""></span>'
            : '';
        var chevs = section.linkChevron
            ? chevronRight
            : (chevronUp + chevronDown);
        var linkClass = section.linkChevron ? ' is-link-chevron' : '';
        return '<div class="profile-panel"><div class="profile-accordion-item' + linkClass + '" data-section="' + section.key + '">'
            + '<button type="button" class="profile-accordion-head" aria-expanded="false">'
            + icon + '<span class="profile-accordion-label">' + esc(section.title) + '</span>' + chevs
            + '</button><div class="profile-accordion-body"></div></div></div>';
    }

    var html = ''
        + '<div class="profile-hero" role="presentation">'
        + '<div class="profile-chrome">'
        + '<a class="profile-chrome-brand" href="/island/feed"><span class="profile-chrome-mark">' + palmSvg + '</span><span>Остров</span></a>'
        + '<div class="profile-chrome-actions">'
        + '<a class="profile-chrome-btn" href="/island/feed" aria-label="Уведомления">' + bellSvg + '<span class="profile-chrome-dot" aria-hidden="true"></span></a>'
        + '<a class="profile-chrome-btn" href="/?stay=1" aria-label="Меню">' + menuSvg + '</a>'
        + '</div></div></div>'
        + '<div class="profile-sheet">'
        + '<div class="profile-topbar">'
        + '<button type="button" class="profile-back" aria-label="Назад">' + backSvg + '</button>'
        + '<h1 class="profile-topbar-title">Профиль жителя</h1>'
        + '</div>'
        + '<div class="profile-head">' + avatar + '<div class="profile-head-text"><h1>' + esc(fullName) + '</h1>' + statusHtml + cityHtml + '</div></div>';

    if (data.newcomer) {
        html += '<p class="profile-newcomer">Наш новый житель только осваивается на Острове, размышляет о своих мечтах и выбирает, какую исполнить первой</p>';
    }
    html += contactsHtml;
    html += '<div class="profile-stack">' + sections.map(accordionHtml).join('') + '</div>';
    html += '<div class="profile-ok-wrap"><button type="button" class="profile-ok">Ок</button></div>';
    html += '</div>';
    host.innerHTML = html;

    function progressHtml(item) {
        var pct = item.progress_percent;
        if (pct == null || pct === '') return '';
        var n = Math.max(0, Math.min(100, Math.round(Number(pct))));
        if (!isFinite(n)) return '';
        return '<div class="profile-progress" aria-label="Прогресс ' + n + '%">'
            + '<div class="profile-progress-track"><div class="profile-progress-fill" style="width:' + n + '%"></div></div>'
            + '<span class="profile-progress-pct">' + n + '%</span></div>';
    }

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
                extra = progressHtml(item)
                    + '<button type="button" class="profile-help">' + helpSvg + '<span>Помочь</span></button>'
                    + '<p class="profile-help-note" hidden></p>';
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
