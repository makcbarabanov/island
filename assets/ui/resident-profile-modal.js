/* Модальный профиль жителя. Открытие поверх текущего экрана без навигации. */
(function (root) {
    'use strict';

    var ASSET_V = '546';
    var overlay = null;
    var bodyEl = null;
    var openResidentId = null;
    var openResidentName = '';
    var prevOverflow = '';

    var ICONS = {
        phone: '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M7.2 3.8c.4-.4 1-.5 1.5-.2l2.1 1.3c.5.3.7.9.5 1.4l-.8 2.1c-.2.5-.1 1 .3 1.4l2.4 2.4c.4.4.9.5 1.4.3l2.1-.8c.5-.2 1.1 0 1.4.5l1.3 2.1c.3.5.2 1.1-.2 1.5l-1.3 1.3c-.5.5-1.2.7-1.9.5-2.3-.6-4.7-2.2-6.8-4.3S5.3 9.2 4.7 6.9c-.2-.7 0-1.4.5-1.9L7.2 3.8z"/></svg>',
        crown: '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="#fff" d="M4.2 16.8 5.6 9.2l3.7 3.2L12 6.5l2.7 5.9 3.7-3.2 1.4 7.6H4.2z"/><path fill="#fff" d="M5 18.2h14v1.6H5z"/></svg>',
        pin: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M12 21s6-5.2 6-10.2A6 6 0 0 0 6 10.8C6 15.8 12 21 12 21z" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><circle cx="12" cy="10.5" r="2.2" stroke="currentColor" stroke-width="1.8"/></svg>',
        close: '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" d="M6 6l12 12M18 6 6 18"/></svg>',
        help: '<svg viewBox="0 0 16 16" aria-hidden="true"><path fill="currentColor" d="M8 1.5a3 3 0 0 0-3 3v1H4a2 2 0 0 0-2 2v5a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V7.5a2 2 0 0 0-2-2h-1V4.5a3 3 0 0 0-3-3zm-1.5 3a1.5 1.5 0 1 1 3 0v1h-3v-1z"/></svg>',
        chevUp: '<span class="irp-chev irp-chev-up" aria-hidden="true"><svg viewBox="0 0 16 16"><path fill="currentColor" d="M3.2 10.3a1 1 0 0 1 0-1.4L7.2 5a1.1 1.1 0 0 1 1.6 0l4 3.9a1 1 0 1 1-1.4 1.4L8 6.8l-3.4 3.5a1 1 0 0 1-1.4 0z"/></svg></span>',
        chevDown: '<span class="irp-chev irp-chev-down" aria-hidden="true"><svg viewBox="0 0 16 16"><path fill="currentColor" d="M3.2 5.7a1 1 0 0 1 1.4 0L8 9.2l3.4-3.5a1 1 0 1 1 1.4 1.4L8.8 11a1.1 1.1 0 0 1-1.6 0L3.2 7.1a1 1 0 0 1 0-1.4z"/></svg></span>',
        chevRight: '<span class="irp-chev irp-chev-right" aria-hidden="true"><svg viewBox="0 0 16 16"><path fill="currentColor" d="M5.2 2.8a1 1 0 0 1 1.4 0L11 7.2a1.1 1.1 0 0 1 0 1.6L6.6 13.2a1 1 0 1 1-1.4-1.4L8.8 8 5.2 4.2a1 1 0 0 1 0-1.4z"/></svg></span>',
        telegram: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M11.944 0A12 12 0 0 0 0 12a12 12 0 0 0 12 12 12 12 0 0 0 12-12A12 12 0 0 0 12 0a12 12 0 0 0-.056 0zm4.962 7.224c.1-.002.321.023.465.14a.506.506 0 0 1 .171.325c.016.093.036.306.02.472-.18 1.898-.962 6.502-1.36 8.627-.168.9-.499 1.201-.82 1.23-.696.065-1.225-.46-1.9-.902-1.056-.693-1.653-1.124-2.678-1.8-1.185-.78-.417-1.21.258-1.91.177-.184 3.247-2.977 3.307-3.23.007-.032.014-.15-.056-.212s-.174-.041-.249-.024c-.106.024-1.793 1.14-5.061 3.345-.48.33-.913.49-1.302.48-.428-.008-1.252-.241-1.865-.44-.752-.245-1.349-.374-1.297-.789.027-.216.325-.437.893-.663 3.498-1.524 5.83-2.529 6.998-3.014 3.332-1.386 4.025-1.627 4.476-1.635z"/></svg>',
        max: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" aria-hidden="true"><path fill="currentColor" d="M50.7571 0.261719C78.2929 0.261719 99.8857 22.5974 99.8857 50.1474C99.8857 77.6974 77.6071 99.4903 51.0214 99.4903C41.5857 99.4903 37.0143 98.1617 29.65 92.9474C29.1429 92.5903 28.45 92.6831 28.0214 93.1403C22.3571 99.1831 7.85 103.426 7.18571 95.176C7.18571 80.7903 0 71.4474 0 49.876C0 21.5546 23.2214 0.261719 50.7571 0.261719ZM51.5286 24.8117C38.4643 24.126 28.2643 33.1974 26.0143 47.3831C24.15 59.1332 27.45 73.4546 30.2786 74.176C31.4786 74.4832 34.3571 72.276 36.4571 70.2974C36.85 69.926 37.45 69.8617 37.9071 70.1474C41.1786 72.1474 44.8786 73.6474 48.9571 73.8617C62.3714 74.5617 74.2571 64.0617 74.9643 50.6474C75.6643 37.2331 64.9429 25.5046 51.5286 24.8046V24.8117Z"/></svg>',
        vk: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="m9.489.004.729-.003h3.564l.73.003.914.01.433.007.418.011.403.014.388.016.374.021.36.025.345.03.333.033c1.74.196 2.933.616 3.833 1.516s1.32 2.092 1.516 3.833l.034.333.029.346.025.36.02.373.025.588.012.41.013.644.009.915.004.98-.001 3.313-.003.73-.01.914-.007.433-.011.418-.014.403-.016.388-.021.374-.025.36-.03.345-.033.333c-.196 1.74-.616 2.933-1.516 3.833s-2.092 1.32-3.833 1.516l-.333.034-.346.029-.36.025-.373.02-.588.025-.41.012-.644.013-.915.009-.98.004-3.313-.001-.73-.003-.914-.01-.433-.007-.418-.011-.403-.014-.388-.016-.374-.021-.36-.025-.345-.03-.333-.033c-1.74-.196-2.933-.616-3.833-1.516S.367 20.221.171 18.48l-.034-.333-.029-.346-.025-.36-.02-.373-.025-.588-.012-.41-.013-.644-.009-.915-.004-.98.001-3.313.003-.73.01-.914.007-.433.011-.418.014-.403.016-.388.021-.374.025-.36.03-.345.033-.333c.196-1.74.616-2.933 1.516-3.833S3.779.367 5.52.171l.333-.034.346-.029.36-.025.373-.02.588-.025.41-.012.644-.013zM6.79 7.3H4.05c.13 6.24 3.25 9.99 8.72 9.99h.31v-3.57c2.01.2 3.53 1.67 4.14 3.57h2.84c-.78-2.84-2.83-4.41-4.11-5.01 1.28-.74 3.08-2.54 3.51-4.98h-2.58c-.56 1.98-2.22 3.78-3.8 3.95V7.3H10.5v6.92c-1.6-.4-3.62-2.34-3.71-6.92"/></svg>',
        whatsapp: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M17.472 14.382c-.297-.149-1.758-.867-2.03-.967-.273-.099-.471-.148-.67.15-.197.297-.767.966-.94 1.164-.173.199-.347.223-.644.075-.297-.15-1.255-.463-2.39-1.475-.883-.788-1.48-1.761-1.653-2.059-.173-.297-.018-.458.13-.606.134-.133.298-.347.446-.52.149-.174.198-.298.298-.497.099-.198.05-.371-.025-.52-.075-.149-.669-1.612-.916-2.207-.242-.579-.487-.5-.669-.51-.173-.008-.371-.01-.57-.01-.198 0-.52.074-.792.372-.272.297-1.04 1.016-1.04 2.479 0 1.462 1.065 2.875 1.213 3.074.149.198 2.096 3.2 5.077 4.487.709.306 1.262.489 1.694.625.712.227 1.36.195 1.871.118.571-.085 1.758-.719 2.006-1.413.248-.694.248-1.289.173-1.413-.074-.124-.272-.198-.57-.347m-5.421 7.403h-.004a9.87 9.87 0 0 1-5.031-1.378l-.361-.214-3.741.982.998-3.648-.235-.374a9.86 9.86 0 0 1-1.51-5.26c.001-5.45 4.436-9.884 9.888-9.884 2.64 0 5.122 1.03 6.988 2.898a9.825 9.825 0 0 1 2.893 6.994c-.003 5.45-4.435 9.884-9.885 9.884m8.413-18.297A11.815 11.815 0 0 0 12.05 0C5.495 0 .16 5.335.157 11.892c0 2.096.547 4.142 1.588 5.945L.057 24l6.305-1.654a11.882 11.882 0 0 0 5.683 1.448h.005c6.554 0 11.89-5.335 11.893-11.893a11.821 11.821 0 0 0-3.48-8.413z"/></svg>',
        email: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" aria-hidden="true"><g fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="2.5" y="5" width="19" height="14" rx="2"/><path d="m3 7 9 6 9-6"/></g></svg>'
    };

    var SECTION_ICONS = {
        current: '/assets/ui/profile-icons/icon-dreams-now.svg?v=' + ASSET_V,
        fulfilled: '/assets/ui/profile-icons/icon-dreams-done.svg?v=' + ASSET_V,
        helped: '/assets/ui/profile-icons/icon-helped.svg?v=' + ASSET_V,
        books: '/assets/ui/profile-icons/icon-books.svg?v=' + ASSET_V
    };

    var CONTACT_META = [
        { key: 'phone', label: 'Телефон', icon: 'phone' },
        { key: 'telegram', label: 'Telegram', icon: 'telegram' },
        { key: 'max', label: 'MAX', icon: 'max' },
        { key: 'vk', label: 'ВКонтакте', icon: 'vk' },
        { key: 'whatsapp', label: 'WhatsApp', icon: 'whatsapp' },
        { key: 'email', label: 'Почта', icon: 'email' }
    ];

    function esc(value) {
        return String(value == null ? '' : value)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function ensureDom() {
        if (overlay) return overlay;
        overlay = document.createElement('div');
        overlay.id = 'island-resident-profile';
        overlay.className = 'irp-overlay';
        overlay.hidden = true;
        overlay.setAttribute('role', 'dialog');
        overlay.setAttribute('aria-modal', 'true');
        overlay.setAttribute('aria-label', 'Профиль жителя');
        overlay.innerHTML = '<div class="irp-window"><button type="button" class="irp-close" data-irp-close aria-label="Закрыть">' + ICONS.close + '</button><div class="irp-scroll" data-irp-body></div></div>';
        document.body.appendChild(overlay);
        bodyEl = overlay.querySelector('[data-irp-body]');

        overlay.addEventListener('click', function (event) {
            if (event.target === overlay) {
                close();
                return;
            }
            if (event.target.closest('[data-irp-close]')) {
                close();
                return;
            }
            var help = event.target.closest('.irp-help');
            if (help) {
                if (typeof root.openHelpModal === 'function' && document.getElementById('modal-help-dream')) {
                    root.openHelpModal({
                        id: help.dataset.dreamId || '',
                        owner_id: openResidentId || '',
                        user_name: openResidentName || 'Участник',
                        dream: help.dataset.dreamTitle || '',
                        deadline: help.dataset.deadline || ''
                    });
                } else if (help.dataset.dreamId) {
                    // На отдельной deep-link странице открываем тот же кабинетный механизм.
                    root.location.href = '/island/feed?help_dream=' + encodeURIComponent(help.dataset.dreamId);
                }
                return;
            }
            var head = event.target.closest('.irp-acc-head');
            if (!head) return;
            var item = head.parentElement;
            var open = !item.classList.contains('open');
            item.classList.toggle('open', open);
            head.setAttribute('aria-expanded', open ? 'true' : 'false');
            if (open) loadSection(item);
        });

        document.addEventListener('keydown', function (event) {
            if (event.key === 'Escape' && overlay && !overlay.hidden) close();
        });

        return overlay;
    }

    function lockScroll(lock) {
        if (lock) {
            prevOverflow = document.body.style.overflow;
            document.body.style.overflow = 'hidden';
        } else {
            document.body.style.overflow = prevOverflow || '';
        }
    }

    function close() {
        if (!overlay || overlay.hidden) return;
        overlay.hidden = true;
        lockScroll(false);
        openResidentId = null;
        openResidentName = '';
        if (bodyEl) bodyEl.innerHTML = '';
    }

    function suspend() {
        if (!overlay || overlay.hidden) return false;
        overlay.hidden = true;
        lockScroll(false);
        return true;
    }

    function resume() {
        if (!overlay) return;
        overlay.hidden = false;
        lockScroll(true);
    }

    function photo(url) {
        if (!url) return '<span class="irp-photo" aria-hidden="true"></span>';
        return '<img class="irp-photo" alt="" src="' + esc(url) + '" onerror="this.replaceWith(Object.assign(document.createElement(\'span\'), {className: \'irp-photo\'}))">';
    }

    function contactsHtml(publicContacts) {
        if (root.IslandContactChannels && typeof root.IslandContactChannels.renderPublic === 'function') {
            return root.IslandContactChannels.renderPublic(publicContacts, {
                className: 'irp-contacts',
                itemClass: 'irp-contact',
                includePhone: true,
                phoneIconHtml: ICONS.phone,
                assetVersion: '580'
            });
        }
        var filled = {};
        (publicContacts || []).forEach(function (c) {
            var key = (c && (c.channel || c.key)) || '';
            if (key === 'contact_phone') key = 'phone';
            if (key === 'contact_max') key = 'max';
            if (key === 'contact_whatsapp') key = 'whatsapp';
            if (key) filled[key] = c;
        });
        var items = CONTACT_META.filter(function (meta) { return filled[meta.key]; });
        if (!items.length) return '';
        return '<div class="irp-contacts" role="list">' + items.map(function (meta) {
            var c = filled[meta.key] || {};
            var href = c.url || c.href || '';
            var icon = ICONS[meta.icon] || ICONS.email;
            if (href) {
                var external = /^(https?:)?\/\//i.test(href);
                return '<a class="irp-contact is-' + esc(meta.key) + ' is-link" role="listitem" href="' + esc(href) + '"' + (external ? ' target="_blank" rel="noopener noreferrer"' : '') + ' aria-label="' + esc(meta.label) + '">' + icon + '</a>';
            }
            return '<span class="irp-contact is-' + esc(meta.key) + '" role="listitem" aria-label="' + esc(meta.label) + '">' + icon + '</span>';
        }).join('') + '</div>';
    }

    function accordionHtml(section) {
        var icon = SECTION_ICONS[section.key]
            ? '<span class="irp-acc-icon"><img src="' + esc(SECTION_ICONS[section.key]) + '" alt=""></span>'
            : '';
        var chevs = section.linkChevron ? ICONS.chevRight : (ICONS.chevUp + ICONS.chevDown);
        var linkClass = section.linkChevron ? ' is-link-chevron' : '';
        return '<div class="irp-panel"><div class="irp-acc' + linkClass + '" data-section="' + section.key + '">'
            + '<button type="button" class="irp-acc-head" aria-expanded="false">'
            + icon + '<span class="irp-acc-label">' + esc(section.title) + '</span>' + chevs
            + '</button><div class="irp-acc-body"></div></div></div>';
    }

    function renderItems(section, items) {
        if (!items.length) return '<p class="irp-empty">Пока пусто.</p>';
        if (section === 'books') {
            return items.map(function (book) {
                return '<div class="irp-book"><strong>' + esc(book.title) + '</strong><span>' + esc(book.author) + '</span></div>';
            }).join('');
        }
        return items.map(function (item) {
            var extra = '';
            if (section === 'current') {
                extra = '<button type="button" class="irp-help" data-dream-id="' + esc(item.id) + '" data-dream-title="' + esc(item.title) + '" data-deadline="' + esc(item.deadline || '') + '">' + ICONS.help + '<span>Помочь</span></button>'
                    + '<p class="irp-help-note" hidden></p>';
            } else if (section === 'fulfilled' && Number(item.times) > 1) {
                extra = '<p class="irp-card-note">Сбылась ×' + esc(item.times) + '</p>';
            } else if (section === 'helped') {
                extra = '<p class="irp-card-note"><a href="/island/resident/' + encodeURIComponent(item.owner_id) + '" data-resident-profile="' + encodeURIComponent(item.owner_id) + '">' + esc(item.owner_name) + '</a>'
                    + (Number(item.times) > 1 ? ' · ×' + esc(item.times) : '') + '</p>';
            }
            return '<div class="irp-card">' + photo(item.photo_url) + '<div class="irp-card-main"><p class="irp-card-title">' + esc(item.title) + '</p>' + extra + '</div></div>';
        }).join('');
    }

    function loadSection(item) {
        var body = item.querySelector('.irp-acc-body');
        if (!body || item.dataset.loaded === '1' || !openResidentId) return Promise.resolve();
        return fetch('/api/public/island/residents/' + encodeURIComponent(openResidentId) + '/sections/' + encodeURIComponent(item.dataset.section), {
            cache: 'no-store',
            credentials: 'same-origin'
        })
            .then(function (response) { return response.ok ? response.json() : Promise.reject(); })
            .then(function (payload) {
                body.innerHTML = renderItems(item.dataset.section, payload.items || []);
                item.dataset.loaded = '1';
            })
            .catch(function () {
                body.innerHTML = '<p class="irp-empty">Не удалось загрузить раздел.</p>';
            });
    }

    function renderProfile(data) {
        ensureDom();
        var fullName = [data.name, data.surname].filter(Boolean).join(' ') || 'Житель Острова';
        openResidentName = fullName;
        var status = data.status || {};
        var statusCode = status.code || 'island_resident';
        var isCreator = statusCode === 'dream_creator';
        var statusTitle = isCreator ? (status.title || 'Творец мечты') : 'Островитянин';

        var avatarInner = data.avatar_url
            ? '<img alt="" src="' + esc(data.avatar_url) + '" onerror="this.replaceWith(Object.assign(document.createElement(\'span\'), {className: \'irp-avatar-fallback\', textContent: \'' + esc(fullName.slice(0, 1)) + '\'}))">'
            : '<span class="irp-avatar-fallback" aria-hidden="true">' + esc(fullName.slice(0, 1)) + '</span>';
        var statusBadge = '<span class="irp-avatar-status ' + (isCreator ? 'is-creator' : '') + '">' + esc(statusTitle) + '</span>';
        var city = (data.city || '').trim();
        var cityHtml = city
            ? '<p class="irp-city">' + ICONS.pin + '<span>' + esc(city) + '</span></p>'
            : '';

        var counts = data.counts || {};
        var sections = [
            { key: 'current', title: 'Мечты сейчас · ' + (counts.current || 0), linkChevron: false },
            { key: 'fulfilled', title: 'Мечты сбылись · ' + (counts.fulfilled || 0), linkChevron: false },
            { key: 'helped', title: data.help_heading || 'Помог/Помогла 0 людям исполнить 0 мечт', linkChevron: true }
        ];
        if (data.books_visible) {
            sections.push({ key: 'books', title: data.books_heading || 'Прочитал/Прочитала 0 книг', linkChevron: true });
        }

        var html = ''
            + '<div class="irp-head"><div class="irp-avatar-wrap">' + avatarInner + statusBadge + '</div>'
            + '<div class="irp-head-text"><h2>' + esc(fullName) + '</h2>'
            + cityHtml
            + '<div class="irp-bottom-contacts">' + contactsHtml(data.public_contacts) + '</div></div></div>';

        if (data.newcomer) {
            html += '<p class="irp-newcomer">Наш новый житель только осваивается на Острове, размышляет о своих мечтах и выбирает, какую исполнить первой</p>';
        }
        html += '<div class="irp-stack">' + sections.map(accordionHtml).join('') + '</div>';
        html += '<div class="irp-ok-wrap"><button type="button" class="irp-ok" data-irp-close>Ок</button></div>';
        bodyEl.innerHTML = html;
        fitProfileContacts();
        requestAnimationFrame(fitProfileContacts);

        var currentCount = Number(counts.current || 0);
        if (currentCount >= 1 && currentCount <= 3) {
            var first = bodyEl.querySelector('[data-section="current"]');
            if (first) {
                first.classList.add('open');
                first.querySelector('.irp-acc-head').setAttribute('aria-expanded', 'true');
                loadSection(first);
            }
        }
    }

    function fitProfileContacts() {
        var row = bodyEl && bodyEl.querySelector('.irp-bottom-contacts');
        if (!row) return;
        var icons = row.querySelectorAll('.irp-contact');
        var n = icons.length;
        row.style.setProperty('--irp-hit', '44px');
        row.style.setProperty('--irp-glyph', '24px');
        if (!n) return;
        /* Иконки остаются исходного размера 24 CSS px; наложение на узких экранах
           является частью согласованного краш-теста. */
    }

    function renderInvite() {
        ensureDom();
        bodyEl.innerHTML = ''
            + '<div class="irp-invite">'
            + '<h2>Профиль жителя</h2>'
            + '<p>Профили жителей Острова доступны после регистрации. Зарегистрируйся, чтобы открывать страницы жителей, смотреть их мечты и поддерживать путь друг друга.</p>'
            + '<div class="irp-invite-actions">'
            + '<a class="irp-invite-primary" href="/?stay=1&amp;register=1">Зарегистрироваться</a>'
            + '<a class="irp-invite-secondary" href="/?stay=1&amp;login=1">Войти</a>'
            + '<button type="button" class="irp-invite-continue" data-irp-close>Продолжить смотреть ленту</button>'
            + '</div></div>';
    }

    function showOverlay() {
        ensureDom();
        overlay.hidden = false;
        lockScroll(true);
    }

    function open(residentId, options) {
        options = options || {};
        var id = String(residentId || '').trim();
        if (!id) return Promise.resolve();
        ensureDom();
        openResidentId = id;
        openResidentName = '';
        showOverlay();
        bodyEl.innerHTML = '<p class="irp-empty">Загрузка…</p>';

        if (options.invite) {
            renderInvite();
            return Promise.resolve();
        }
        if (options.data) {
            renderProfile(options.data);
            return Promise.resolve();
        }

        return fetch('/api/public/island/residents/' + encodeURIComponent(id), {
            cache: 'no-store',
            credentials: 'same-origin'
        })
            .then(function (response) {
                if (response.status === 401 || response.status === 403) {
                    renderInvite();
                    return null;
                }
                if (!response.ok) throw new Error('profile');
                return response.json();
            })
            .then(function (data) {
                if (!data) return;
                renderProfile(data);
            })
            .catch(function () {
                bodyEl.innerHTML = ''
                    + '<p class="irp-empty">Профиль недоступен.</p>'
                    + '<div class="irp-ok-wrap"><button type="button" class="irp-ok" data-irp-close>Ок</button></div>';
            });
    }

    function bindLinks(root) {
        var scope = root || document;
        scope.querySelectorAll('a[href^="/island/resident/"]').forEach(function (link) {
            if (link.dataset.irpBound === '1') return;
            link.dataset.irpBound = '1';
            link.addEventListener('click', function (event) {
                var href = link.getAttribute('href') || '';
                var match = href.match(/^\/island\/resident\/(\d+)/);
                if (!match) return;
                event.preventDefault();
                open(match[1]);
            });
        });
    }

    /* Клики по ссылкам владельца внутри открытой модалки — заменить профиль */
    document.addEventListener('click', function (event) {
        if (!overlay || overlay.hidden) return;
        var link = event.target.closest && event.target.closest('#island-resident-profile a[href^="/island/resident/"], #island-resident-profile a[data-resident-profile]');
        if (!link) return;
        var id = link.getAttribute('data-resident-profile');
        if (!id) {
            var href = link.getAttribute('href') || '';
            var match = href.match(/^\/island\/resident\/(\d+)/);
            id = match && match[1];
        }
        if (!id) return;
        event.preventDefault();
        open(id);
    });

    window.addEventListener('resize', function () {
        if (overlay && !overlay.hidden) fitProfileContacts();
    });

    root.IslandResidentProfile = {
        open: open,
        close: close,
        suspend: suspend,
        resume: resume,
        bindLinks: bindLinks,
        isOpen: function () { return !!(overlay && !overlay.hidden); }
    };
})(window);
