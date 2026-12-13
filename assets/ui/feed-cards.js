/* Общая отрисовка карточек ленты для кабинета и публичной публикации. */
function islandRememberProfileReturn() {
    try {
        sessionStorage.setItem('island_profile_return', JSON.stringify({
            href: location.pathname + location.search + location.hash,
            scroll: window.scrollY || document.documentElement.scrollTop || 0
        }));
    } catch (e) {}
}
function islandRestoreProfileScroll() {
    try {
        var raw = sessionStorage.getItem('island_profile_restore_scroll');
        if (raw == null) return;
        sessionStorage.removeItem('island_profile_restore_scroll');
        var y = Number(raw);
        if (!isFinite(y)) return;
        requestAnimationFrame(function () {
            window.scrollTo(0, y);
            var feed = document.getElementById('island-feed') || document.getElementById('public-island-feed');
            if (feed && typeof feed.scrollTop === 'number' && feed.scrollHeight > feed.clientHeight) {
                feed.scrollTop = y;
            }
        });
    } catch (e) {}
}
islandRestoreProfileScroll();
function feedMediaBase() {
    try {
        if (typeof API_BASE_URL === 'string' && API_BASE_URL) return API_BASE_URL;
        if (typeof location !== 'undefined' && location.origin) return location.origin;
    } catch (e) {}
    return '';
}
function escapeHtml(s) {
    var div = document.createElement('div');
    div.textContent = s == null ? '' : s;
    return div.innerHTML;
}
function escapeAttr(s) {
    return String(s).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/'/g, '&#39;').replace(/</g, '&lt;');
}
function buildMediaUrl(path, cacheKey) {
    var p = (path || '').toString().replace(/^\//, '');
    if (!p) return '';
    var base = feedMediaBase() + '/media/' + p;
    return cacheKey ? (base + '?v=' + encodeURIComponent(String(cacheKey))) : base;
}
function formatFeedWhen(iso) {
    var d = new Date(iso || '');
    if (isNaN(d.getTime())) return '';
    return d.toLocaleString('ru-RU', { timeZone: 'Europe/Moscow', day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' });
}
function formatShowcasePrice(price) {
    if (price == null) return '';
    var raw = String(price).replace(/\s/g, '').replace(',', '.');
    if (!raw) return '';
    var n = Number(raw);
    if (!isFinite(n)) return '';
    var sign = n < 0 ? '-' : '';
    n = Math.abs(n);
    function unit(value, suffix) {
        var rounded = Math.round(value * 10) / 10;
        var text = Math.abs(rounded - Math.round(rounded)) < 0.001
            ? String(Math.round(rounded))
            : rounded.toFixed(1).replace('.', ',');
        return sign + text + suffix;
    }
    if (n < 999.95) return sign + String(Math.round(n)) + ' ₽';
    if (n < 999950) return unit(n / 1000, ' т.р.');
    if (n < 999950000) return unit(n / 1000000, ' млн');
    return unit(n / 1000000000, ' млрд');
}
        function feedAuthorHtml(post, demo) {
            var payload = post.payload || {};
            var personal = post.type === 'event' || post.type === 'achievement';
            var carousel = post.type === 'news' && (payload.carousel || payload.single_personal);
            var kind = personal ? 'Событие' : (carousel ? 'Мечта' : (post.type === 'news' ? (payload.kind || 'Новость Острова') : 'День в пути'));
            var icon = personal ? 'calendar' : (carousel ? 'target' : (post.type === 'news' ? 'flag' : 'path'));
            var when = (!demo && post.type === 'news' && post.created_at) ? formatFeedWhen(post.created_at) : demoDateLabel(post.date);
            var avatar = post.type === 'news' && !carousel
                ? '<img class="feed-avatar" alt="" src="/assets/ui/island-palm.png">'
                : (post.avatar_path
                    ? '<img class="feed-avatar" alt="" src="' + escapeHtml(buildMediaUrl(post.avatar_path, '')) + '">'
                    : '<span class="feed-avatar-fallback">' + escapeHtml((post.author || 'О').slice(0, 1)) + '</span>');
            var mark = payload.demo_label ? '<span class="feed-demo-badge is-inline">' + escapeHtml(payload.demo_label) + '</span>' : '';
            var name = escapeHtml(post.author || payload.author || '');
            if (post.author_id) {
                name = '<a href="/island/resident/' + encodeURIComponent(post.author_id) + '" onclick="islandRememberProfileReturn()">' + name + '</a>';
                if (!(post.type === 'news' && !carousel)) {
                    avatar = '<a href="/island/resident/' + encodeURIComponent(post.author_id) + '" onclick="islandRememberProfileReturn()">' + avatar + '</a>';
                }
            }
            var share = !demo && !post.demo && /^[1-9]\d*$/.test(String(post.id))
                ? '<button class="feed-share-icon" type="button" data-island-share="' + escapeHtml(String(post.id)) + '" aria-label="Поделиться публикацией" title="Поделиться"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 15V3m-4 4 4-4 4 4M6 11H4v10h16V11h-2"/></svg></button>' : '';
            var html = '<header class="feed-author">' + avatar + '<div><strong>' + name + '</strong><div class="feed-kind">' + demoIcon(icon) + escapeHtml(kind) + (when ? ' · ' + escapeHtml(when) : '') + '</div></div>' + mark + share + '</header>';
            if (post.type === 'fulfillment') {
                html = html.replace(/<div class="feed-kind">[\s\S]*?<\/div>/, '<div class="feed-kind">' + escapeHtml(demoDateLabel(payload.fulfilled_on)) + '</div>');
            }
            var help = payload.help_snapshot;
            if (post.type === 'day' && help && Number(help.dreams) > 0 && Number(help.residents) > 0) {
                var word = dreamCountWord(help.dreams);
                if (word === 'мечта') word = 'мечту';
                var phrase = 'Помог исполнить ' + help.dreams + ' ' + word + ' ' + help.residents + ' ' + (({1: 'жителю'}[help.residents % 10] && help.residents % 100 !== 11) ? 'жителю' : 'жителям');
                html = html.replace('class="feed-author"', 'class="feed-author tz-help-header"').replace('</div></div>', '</div><div class="tz-help-badge">' + demoIcon('heart-handshake') + escapeHtml(phrase) + '</div></div>');
            }
            return html;
        }
        function feedReactionHtml(post) {
            var selected = Array.isArray(post.my_reactions) ? post.my_reactions : (post.my_reaction ? [post.my_reaction] : []);
            function personalGroup(keys, title, glyph) {
                var active = keys.find(function(key) { return selected.indexOf(key) >= 0; }) || keys[0];
                var label = {proud:'Горжусь', believe:'Верю', support:'Поддерживаю', admire:'Восхищаюсь', joy:'Радуюсь', inspired:'Вдохновляюсь', hug:'Обнимаю', gather:'Соберись', act:'Действуй', push:'Дожимай', continue:'Продолжай', risk:'Рискни', dare:'Дерзай', breakthrough:'Прорвись'}[active] || title;
                var options = keys.map(function(key) {
                    var n = (post.reactions && post.reactions[key]) || 0;
                    var mine = selected.indexOf(key) >= 0 ? ' is-mine' : '';
                    return '<button type="button" class="feed-reaction feed-reaction-option' + mine + '" data-post="' + post.id + '" data-reaction="' + key + '"><span>' + ({proud:'Горжусь',believe:'Верю',support:'Поддерживаю',admire:'Восхищаюсь',joy:'Радуюсь',inspired:'Вдохновляюсь',hug:'Обнимаю',gather:'Соберись',act:'Действуй',push:'Дожимай',continue:'Продолжай',risk:'Рискни',dare:'Дерзай',breakthrough:'Прорвись'}[key] || key) + '</span><span class="feed-count"' + (n ? '' : ' style="opacity:0"') + '>' + (n || 0) + '</span></button>';
                }).join('');
                var summaryOn = keys.some(function(key) { return selected.indexOf(key) >= 0; }) ? ' is-mine' : '';
                return '<details class="feed-reaction-group" data-post="' + escapeAttr(post.id) + '" data-reaction-group="' + escapeAttr(title) + '" data-default-title="' + escapeAttr(title) + '"><summary class="feed-reaction-group-summary' + summaryOn + '">' + demoIcon(glyph) + '<span class="feed-reaction-group-label">' + escapeHtml(label) + '</span></summary><div class="feed-reaction-options">' + options + '</div></details>';
            }
            if (post.payload && post.payload.single_personal) {
                return { className: 'feed-reactions', html: personalGroup(['proud','believe','support','admire','joy','inspired','hug'], 'Горжусь', 'heart') + personalGroup(['gather','act','push','continue','risk','dare','breakthrough'], 'Соберись', 'flame') };
            }
            if (post.type === 'news') {
                var together = (post.reactions && post.reactions.together) || 0;
                var togetherOn = selected.indexOf('together') >= 0 ? ' is-mine' : '';
                var togetherLabel = (post.payload && post.payload.collective) ? 'Мечты реальнее вместе!' : 'Мечты реальнее вместе';
                var togetherClass = (post.payload && post.payload.collective) ? 'feed-reactions is-capsule' : 'feed-reactions is-island';
                var demoAttr = post.demo ? ' data-demo="1"' : '';
                return { className: togetherClass, html: '<button type="button" class="feed-reaction' + togetherOn + '"' + demoAttr + ' data-post="' + post.id + '" data-reaction="together">' + demoIcon('heart-handshake') + '<span>' + togetherLabel + '</span><span class="feed-count"' + (together ? '' : ' style="opacity:0"') + '>' + (together || 0) + '</span></button>' };
            }
            var personalDemo = post.demo ? ' data-demo="1"' : '';
            var html = personalGroup(['proud','believe','support','admire','joy','inspired','hug'], 'Горжусь', 'heart') + personalGroup(['gather','act','push','continue','risk','dare','breakthrough'], 'Соберись', 'flame');
            return { className: 'feed-reactions', html: html };
        }
        function residentFormAfterIz(count) {
            var number = Math.abs(Number(count) || 0);
            if (number % 10 === 1 && number % 100 !== 11) return 'жителя';
            return 'жителей';
        }
        function markedDayVerb(count) {
            var number = Math.abs(Number(count) || 0);
            if (number % 10 === 1 && number % 100 !== 11) return 'отметил';
            return 'отметили';
        }
        function renderCollectiveCard(post, demo) {
            var payload = post.payload || {};
            var collective = payload.collective || {};
            var reactions = feedReactionHtml(post);
            var fact = Number(collective.participants_done) || 0;
            var plan = Number(collective.participants_total) || 0;
            var dreams = Number(collective.dreams) || 0;
            var done = Number(collective.steps_done) || 0;
            var total = Number(collective.steps_total) || 0;
            var percent = total ? Math.max(0, Math.min(100, Math.round(done / total * 100))) : 0;
            var photo = payload.image || (collective.mode === 'victory' ? '/assets/ui/feed-day-victory.png' : '/assets/ui/feed-day-partial.png');
            var residents = residentFormAfterIz(plan);
            var marked = markedDayVerb(fact);
            var accent = collective.mode === 'victory'
                ? '<span class="feed-collective-kicker">Сегодня на Острове</span><span class="feed-collective-accent">праздник!</span>'
                : '<span class="feed-collective-kicker">Сегодня ' + fact + ' из ' + plan + ' ' + residents + '</span><span class="feed-collective-line">' + marked + '</span><span class="feed-collective-accent">свой день!</span>';
            var subtitle = collective.mode === 'victory'
                ? '<p class="feed-collective-sub">Все жители отметили свои запланированные открытые шаги. Это наша общая победа!</p>'
                : (collective.mode === 'partial' && collective.subtitle
                    ? '<p class="feed-collective-sub">' + escapeHtml(collective.subtitle) + '</p>' : '');
            var residentCount = Number.isInteger(collective.residents_total)
                ? '<p class="feed-collective-sub">А всего нас ' + collective.residents_total
                    + (Number.isInteger(collective.residents_new_24h) && collective.residents_new_24h > 0
                        ? ' <span class="feed-collective-growth">(+' + collective.residents_new_24h + ')</span>' : '')
                    + '</p>'
                : '';
            var compact = Number.isInteger(collective.dreams_total);
            if (compact) {
                if (collective.mode !== 'victory') {
                    accent = '<span class="feed-collective-kicker">Сегодня свой день ' + marked + '</span>'
                        + '<span class="feed-collective-kicker">' + fact + ' из ' + plan + ' ' + residents + '!</span>';
                }
                function countLine(prefix, count, delta, word) {
                    if (!Number.isInteger(count)) return '';
                    var change = !Number.isInteger(delta) || delta === 0 ? ''
                        : delta > 0 ? ' <span class="feed-collective-growth">(+' + delta + ')</span>'
                        : ' (−' + Math.abs(delta) + ')';
                    return '<p class="feed-collective-count">' + prefix + count + change + ' ' + word + '!</p>';
                }
                residentCount = countLine('Нас уже ', collective.residents_total, collective.residents_new_24h, residentCountWord(collective.residents_total))
                    + countLine('И ', collective.dreams_total, collective.dreams_delta, dreamCountWord(collective.dreams_total));
                subtitle = '';
            }
            var fulfilledTotal = collective.fulfilled_dreams_total;
            var fulfilledDaily = collective.fulfilled_dreams;
            var fulfilledLine = '';
            if (Number.isInteger(fulfilledTotal)) {
                var fulfilledChange = Number.isInteger(fulfilledDaily) && fulfilledDaily > 0
                    ? ' <span class="feed-collective-growth">(+' + fulfilledDaily + ')</span>' : '';
                fulfilledLine = '<p class="feed-collective-count feed-collective-fulfilled">'
                    + fulfilledVerb(fulfilledTotal) + ' ' + fulfilledTotal + fulfilledChange + ' ' + dreamCountWord(fulfilledTotal) + '.</p>';
            }
            var when = demoDateLabel(post.date);
            var badge = (demo || post.demo) ? '<div class="feed-collective-demo-row"><span class="feed-demo-badge">ДЕМО</span></div>' : '<div class="feed-collective-demo-row"></div>';
            var html = '<article class="feed-post feed-collective' + (collective.mode === 'victory' ? ' is-victory' : ' is-partial') + '" style="--collective-photo:url(\'' + escapeHtml(photo) + '\')">'
                + '<div class="feed-collective-shade"></div>'
                + '<header class="feed-collective-author"><img class="feed-avatar" alt="" src="/assets/ui/island-palm.png"><div><strong>' + escapeHtml(payload.kind || 'Новости Острова') + '</strong><div class="feed-kind">' + escapeHtml(when) + '</div></div></header>'
                + badge
                + '<div class="feed-collective-copy' + (compact ? ' is-compact' : '') + '"><div class="feed-collective-block"><h3 class="feed-collective-title"><span>' + accent + '</span></h3></div>'
                + '<div class="feed-collective-block feed-collective-stats">' + residentCount + '</div>'
                + '<div class="feed-collective-block feed-collective-fulfilled-block">' + fulfilledLine + subtitle + '</div></div>'
                + '<div class="feed-collective-spacer"></div>'
                + '<div class="feed-glass-row">'
                + '<div class="feed-glass">' + demoIcon('people') + '<b>' + fact + ' из ' + plan + '</b><span>' + residents + '</span><span>' + marked + ' день</span></div>'
                + '<div class="feed-glass">' + demoIcon('summit') + '<b>' + dreams + '</b><span>мечт</span><span>в работе</span></div>'
                + '<div class="feed-glass">' + demoIcon('check') + '<b>' + done + ' из ' + total + '</b><span>шагов выполнено</span><div class="feed-glass-progress"><div class="feed-bar"><i style="width:' + percent + '%"></i></div><em>' + percent + '%</em></div></div>'
                + '</div><div class="' + reactions.className + '">' + reactions.html + '</div></article>';
            return html;
        }
        function renderFeedCards(posts, demo) {
            return (posts || []).map(function(post) {
                var payload = post.payload || {};
                var reactions = feedReactionHtml(post);
                if (post.type === 'fulfillment') {
                    var helpers = (payload.helpers || []).map(function(h) {
                        return '<span class="tz-celebration-helper">' + (h.avatar_path ? '<img alt="" src="' + escapeHtml(buildMediaUrl(h.avatar_path, '')) + '">' : '') + escapeHtml(h.name) + '</span>';
                    }).join('');
                    return '<article class="feed-post tz-celebration">' + feedAuthorHtml(post, demo) + '<div class="tz-celebration-content"><h3 class="tz-celebration-banner"><span>🎉 Мечта сбылась!</span></h3><h4 class="tz-celebration-title">' + escapeHtml(payload.title) + ' ✅</h4><img class="tz-celebration-photo" alt="" src="' + escapeHtml(payload.image || '/assets/ui/showcase-dream-placeholder.png') + '">' + (helpers ? '<div class="tz-celebration-helpers"><b>Помогли исполнить мечту:</b><div>' + helpers + '</div></div>' : '') + '<p class="tz-celebration-slogan">' + demoIcon('heart-handshake') + 'Мечты реальнее вместе!</p></div><div class="' + reactions.className + '">' + reactions.html.replace('Верю в тебя', 'Верю').replace('Я с тобой', 'С тобой') + '</div></article>';
                }
                if (payload.single_image) {
                    return '<article class="feed-post feed-single-image">' + feedAuthorHtml(post, demo) + '<div class="feed-stage"><div class="feed-single-image-stage" style="background-image:url(\'' + escapeHtml(payload.single_image) + '\')"></div></div><div class="' + reactions.className + '">' + reactions.html + '</div></article>';
                }
                if (post.type === 'news' && payload.collective) return renderCollectiveCard(post, demo || post.demo);
                if (post.type === 'news' && payload.text) {
                    var image = payload.image ? '<img class="feed-hero-img" alt="" src="' + escapeHtml(payload.image) + '">' : '';
                    return '<article class="feed-post">' + feedAuthorHtml(post, demo) + '<div class="feed-stage"><div class="feed-hero is-whole">' + image + '</div><div class="feed-body feed-body-scroll"><div class="feed-welcome-text">' + escapeHtml(payload.text) + '</div></div></div><div class="' + reactions.className + '">' + reactions.html + '</div></article>';
                }
                var slides = demoSlides(post, demo);
                var count = (slides.match(/feed-slide/g) || []).length;
                var dots = count > 1 ? '<div class="feed-dots">' + Array.from({ length: count }, function(_, index) {
                    return '<i class="feed-dot' + (index === 0 ? ' is-on' : '') + '"></i>';
                }).join('') + '</div>' : '';
                var beach = post.beach_own_reactions === true ? ' data-beach-own' : '';
                if (post.beach_mark === true) beach += ' data-beach-mark';
                var footerReactions = post.type === 'day' ? '' : '<div class="' + reactions.className + '">' + reactions.html + '</div>';
                return '<article class="feed-post"' + beach + '>' + feedAuthorHtml(post, demo) + '<div class="feed-stage"><div class="feed-carousel">' + slides + '</div>' + dots + '</div>' + footerReactions + '</article>';
            }).join('');
        }

        function demoIcon(kind) {
            if (kind === 'heart') return '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 20s-7-4.4-9-8.2C1.6 9.2 3.2 6 6.4 6c1.8 0 3 1 3.6 2.2C10.6 7 11.8 6 13.6 6c3.2 0 4.8 3.2 3.4 5.8C19 15.6 12 20 12 20z"/></svg>';
            if (kind === 'flame') return '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 2s6 5.2 6 10a6 6 0 0 1-12 0c0-1.8.8-3.2 1.6-4.4C8.6 9.4 10 11 10 12.2A2.2 2.2 0 0 0 14 11c0-3.2-2-6.2-2-9z"/></svg>';
            if (kind === 'hands') return '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" d="M8 13V7.5a1.4 1.4 0 0 1 2.8 0V13M10.8 11V6.2a1.4 1.4 0 0 1 2.8 0V14M13.6 10V7.2a1.4 1.4 0 0 1 2.8 0V15a5 5 0 0 1-5 5H9.2A4.2 4.2 0 0 1 5 15.8V11a1.4 1.4 0 0 1 2.8 0"/></svg>';
            if (kind === 'heart-handshake') return '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/><path fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" d="M12 5 9.04 7.96a2.17 2.17 0 0 0 0 3.08c.82.82 2.13.85 3 .07l2.07-1.9a2.82 2.82 0 0 1 3.79 0l2.96 2.66M18 15l-2-2M15 18l-2-2"/></svg>';
            if (kind === 'check') return '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9" fill="currentColor"/><path d="M8 12.2l2.4 2.4L16.2 9" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round"/></svg>';
            if (kind === 'circle') return '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8" fill="none" stroke="currentColor" stroke-width="1.8"/></svg>';
            if (kind === 'target') return '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8" fill="none" stroke="currentColor" stroke-width="1.8"/><circle cx="12" cy="12" r="3" fill="currentColor"/></svg>';
            if (kind === 'flag') return '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M6 3h2v18H6zM8 4h10l-2 4 2 4H8z"/></svg>';
            if (kind === 'calendar') return '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="5" width="16" height="15" rx="2" fill="none" stroke="currentColor" stroke-width="1.8"/><path stroke="currentColor" stroke-width="1.8" d="M4 9h16M8 3v4M16 3v4"/></svg>';
            if (kind === 'person') return '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10" cy="8" r="3" fill="currentColor"/><path fill="currentColor" d="M4.5 19c.6-3 2.8-4.5 5.5-4.5S15 16 15.6 19zM17 8h4v2h-4zM18 6h2v6h-2z"/></svg>';
            if (kind === 'people') return '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="9" cy="8" r="2.4" fill="currentColor"/><circle cx="15.2" cy="8.4" r="2" fill="currentColor"/><path fill="currentColor" d="M3.8 18.2c.5-2.6 2.4-4 5.2-4s4.6 1.4 5.1 4zM13.2 14.4c1.6.2 3 .9 3.7 2.4.3.6.5 1.2.6 1.8h2.4c-.4-2.2-1.8-3.6-4-4.1-.8-.2-1.7-.2-2.7-.1z"/></svg>';
            if (kind === 'summit') return '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M3 18.5 9.2 8l3.1 4.2L14.8 9 21 18.5z"/><path fill="currentColor" d="M15.2 4h5v5h-1.4V6.4l-3.2 3.2-1-1 3.2-3.2H15.2z"/></svg>';
            return '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="1.8" d="M4 16l6-8 4 5 2-3 4 6"/></svg>';
        }
        function demoSigned(value) {
            var n = Number(value);
            if (!isFinite(n)) return '0';
            var body = Math.abs(Math.round(n)).toLocaleString('ru-RU');
            if (n > 0) return '+' + body;
            if (n < 0) return '−' + body;
            return '0';
        }
        function formatFeedMeasure(value, unit) {
            if (value == null || value === '') return '—';
            var n = Number(value);
            if (!isFinite(n)) return '—';
            if (unit === 'руб.' || unit === '₽') return formatShowcasePrice(n);
            var text = Math.round(n).toLocaleString('ru-RU');
            if (unit === 'кг') return text + ' кг';
            if (unit === 'подп.') return text + ' подп.';
            return text + (unit ? ' ' + unit : '');
        }
        function formatFeedSigned(value, unit) {
            var n = Number(value);
            if (!isFinite(n)) return formatFeedMeasure(0, unit);
            if (n === 0) return formatFeedMeasure(0, unit);
            return (n > 0 ? '+' : '−') + formatFeedMeasure(Math.abs(n), unit);
        }
        function feedFitHtml(text) {
            return '<b class="feed-fit"><span class="feed-fit-text">' + escapeHtml(text) + '</span></b>';
        }
        function demoDateLabel(iso) {
            var parts = String(iso || '').split('-');
            var months = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];
            if (parts.length < 3 || !months[Number(parts[1]) - 1]) return iso || '';
            return Number(parts[2]) + ' ' + months[Number(parts[1]) - 1];
        }
        function demoPhoto(dream) {
            if (dream && dream.photo_url) return feedMediaBase() + dream.photo_url;
            var dreamId = dream && (dream.dream_id || dream.id);
            if (!dreamId) return '';
            return feedMediaBase() + '/dreams/' + encodeURIComponent(dreamId) + '/photo';
        }
        function demoHero(title, subtitle, imageUrl, demo) {
            var img = imageUrl ? '<img class="feed-hero-img" alt="" src="' + escapeHtml(imageUrl) + '" onerror="this.remove()">' : '';
            var sub = subtitle ? '<p>' + escapeHtml(subtitle) + '</p>' : '';
            var badge = demo ? '<span class="feed-demo-badge">ДЕМО</span>' : '';
            return '<div class="feed-hero">' + img + '<div class="feed-hero-shade"></div>' + badge + '<div class="feed-hero-copy"><h3>' + escapeHtml(title || '') + '</h3>' + sub + '</div></div>';
        }
        function feedStepState(step) {
            if (!step) return 'unmarked';
            if (step.state) return step.state;
            if (step.completed) return 'done';
            if (step.waived) return 'skipped';
            return 'unmarked';
        }
        function demoStepRow(title, state, caption, comment) {
            var done = state === 'done';
            var note = caption || (state === 'unmarked' ? 'Нет отметки' : '');
            var diaryComment = comment ? '<small class="feed-step-comment">' + escapeHtml(comment) + '</small>' : '';
            return '<div class="feed-step"><span class="feed-tick ' + (done ? 'is-done' : 'is-open') + '">' + demoIcon(done ? 'check' : 'circle') + '</span><div><b>' + escapeHtml(title || 'Шаг') + '</b>' + (note ? '<small>' + escapeHtml(note) + '</small>' : '') + diaryComment + '</div></div>';
        }
        function demoBar(done, total) {
            var width = total ? Math.max(0, Math.min(100, Math.round(done / total * 100))) : 0;
            return '<div class="feed-bar"><i style="width:' + width + '%"></i></div>';
        }
        function dreamCountWord(count) {
            var number = Math.abs(Number(count) || 0);
            var mod10 = number % 10;
            var mod100 = number % 100;
            if (mod10 === 1 && mod100 !== 11) return 'мечта';
            if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return 'мечты';
            return 'мечт';
        }
        function residentCountWord(count) {
            var number = Math.abs(Number(count) || 0);
            var mod10 = number % 10;
            var mod100 = number % 100;
            if (mod10 === 1 && mod100 !== 11) return 'житель';
            if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return 'жителя';
            return 'жителей';
        }
        function fulfilledVerb(count) {
            var number = Math.abs(Number(count) || 0);
            var mod10 = number % 10;
            var mod100 = number % 100;
            if (mod10 === 1 && mod100 !== 11) return 'Исполнена';
            if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return 'Исполнены';
            return 'Исполнено';
        }
        function dayFinaleStep(step) {
            var state = feedStepState(step);
            var kind = state === 'done' ? 'is-done' : (state === 'skipped' ? 'is-skipped' : 'is-open');
            var comment = state === 'skipped' && typeof step.waiver_comment === 'string' && step.waiver_comment.trim()
                ? '<p class="feed-step-comment">' + escapeHtml(step.waiver_comment) + '</p>' : '';
            return '<div class="feed-step"><span class="feed-tick ' + kind + '">' + demoIcon(state === 'done' ? 'check' : 'circle') + '</span><div><b>' + escapeHtml((step && step.title) || 'Шаг') + '</b>' + comment + '</div></div>';
        }
        function dayFinaleSlide(post, summary, actionsHtml) {
            var payload = post.payload || {};
            var dreams = payload.dreams || [];
            var done = Number(summary && summary.done) || 0;
            var total = Number(summary && summary.total) || 0;
            var dreamCount = summary && summary.dreams != null ? Number(summary.dreams) : dreams.length;
            var percent = total ? Math.max(0, Math.min(100, Math.round(done / total * 100))) : 0;
            var list = '<div class="feed-day-list">' + dreams.map(function(dream) {
                return (dream.steps || []).map(dayFinaleStep).join('');
            }).join('') + '</div>';
            return '<div class="feed-slide feed-day-finale" style="--day-photo:url(\'' + escapeHtml(payload.image || '/assets/ui/feed-day-path.png') + '\')">'
                + '<div class="feed-day-copy"><h3>' + escapeHtml(Number.isSafeInteger(payload.journey_day_number) && payload.journey_day_number > 0
                    ? 'Мой ' + payload.journey_day_number + '-й день в пути' : 'Мой день в пути') + '</h3></div>'
                + '<div class="feed-glass-row">'
                + '<div class="feed-glass"><b>' + dreamCount + '</b><span>' + dreamCountWord(dreamCount) + '</span></div>'
                + '<div class="feed-glass"><b>' + done + ' из ' + total + '</b><span>выполнено</span></div>'
                + '<div class="feed-glass"><b>' + percent + '%</b><span>выполнения</span><div class="feed-glass-progress"><div class="feed-bar"><i style="width:' + percent + '%"></i></div></div></div>'
                + '</div>'
                + list
                + (actionsHtml || '')
                + '</div>';
        }
        function reactionActionRow(post, helpHtml) {
            var reactions = feedReactionHtml(post);
            return '<div class="' + reactions.className + ' feed-reactions-inline">' + reactions.html + (helpHtml || '') + '</div>';
        }
        function islandActivityLine(dream) {
            var mark = dream && dream.island_activity;
            if (!mark || mark.current == null || mark.delta == null) return '';
            var delta = Number(mark.delta);
            var sign = mark.sign || (delta > 0 ? '+' + delta : String(delta));
            var cls = delta > 0 ? 'is-up' : 'is-flat';
            return '<p class="feed-island-activity">На Острове ' + escapeHtml(String(mark.current)) + ' <span class="' + cls + '">(' + escapeHtml(String(sign)) + ')</span> ' + escapeHtml(mark.word || '') + ' сегодня</p>';
        }
        function demoSlides(post, demo) {
            var payload = post.payload || {};
            if (payload.carousel && Array.isArray(payload.slides)) {
                return payload.slides.map(function(slide) {
                    var image = slide.image ? '<img class="feed-hero-img" alt="" src="' + escapeHtml(slide.image) + '">' : '';
                    var captionText = slide.caption ? escapeHtml(slide.caption) : '';
                    var link = slide.link_url ? '<a href="' + escapeAttr(slide.link_url) + '" target="_blank" rel="noopener">' + escapeHtml(slide.link_label || slide.link_url) + '</a>' : '';
                    var caption = (captionText || link) ? '<div class="feed-welcome-text">' + captionText + (captionText && link ? '<br>' : '') + link + '</div>' : '';
                    return '<div class="feed-slide"><div class="feed-hero is-whole">' + image + '</div>' + (caption ? '<div class="feed-body feed-body-scroll">' + caption + '</div>' : '') + '</div>';
                }).join('');
            }
            if (post.type === 'event' || post.type === 'achievement') {
                var delta = Number(payload.delta || 0);
                var diffClass = delta > 0 ? 'feed-diff' : 'feed-diff is-flat';
                var percent = payload.percent == null ? '' : '<div class="feed-goal"><span>Цель: ' + escapeHtml(formatFeedMeasure(payload.target, payload.unit)) + '</span><b>' + escapeHtml(String(payload.percent)) + '%</b></div>';
                var bar = payload.percent == null ? '' : '<div class="feed-bar"><i style="width:' + Math.max(0, Math.min(100, Number(payload.percent) || 0)) + '%"></i></div>';
                return '<div class="feed-slide">' + demoHero(payload.title || 'Мечта', '', demoPhoto(payload), demo) + '<div class="feed-body feed-body-scroll"><div class="feed-delta"><div><span>Было</span>' + feedFitHtml(formatFeedMeasure(payload.old, payload.unit)) + '</div><span class="feed-arrow">→</span><div><span>Стало</span>' + feedFitHtml(formatFeedMeasure(payload.new, payload.unit)) + '</div><div class="' + diffClass + '"><span>Разница</span>' + feedFitHtml(formatFeedSigned(payload.delta, payload.unit)) + '</div></div>' + bar + percent + '</div></div>';
            }
            if (post.type === 'news') {
                var people = '<div class="feed-stat">' + demoIcon('person') + '<div><b>' + escapeHtml(String(payload.residents)) + '</b> жителей <span class="feed-up">' + escapeHtml(demoSigned(payload.residents_delta)) + '</span></div></div>';
                var dreams = '<div class="feed-stat">' + demoIcon('flag') + '<div><b>' + escapeHtml(String(payload.dreams)) + '</b> мечт <span class="feed-up">' + escapeHtml(demoSigned(payload.dreams_delta)) + '</span></div></div>';
                return '<div class="feed-slide">' + demoHero(payload.title || 'Сегодня Остров стал больше', 'Наше сообщество растёт. Спасибо, что вы здесь.', '', demo) + '<div class="feed-body feed-body-scroll"><div class="feed-stats">' + people + dreams + '</div></div></div>';
            }
            var slides = [];
            if (post.type === 'day' && payload.photo_url) {
                slides.push('<div class="feed-slide feed-day-photo"><div class="feed-hero is-whole"><img class="feed-hero-img" alt="" src="' + escapeHtml(payload.photo_url) + '"></div></div>');
            }
            function helpButton(dream) {
                if (!post.author_id || post.can_help === false || !dream) return '';
                return '<button type="button" class="feed-help-link" data-feed-help="dream" data-owner-id="' + escapeAttr(post.author_id || '') + '" data-dream-id="' + escapeAttr(dream.dream_id || dream.id || '') + '" data-dream-title="' + escapeAttr(dream.title || '') + '" data-dream-owner="' + escapeAttr(post.author || '') + '">Помочь</button>';
            }
            slides = slides.concat((payload.dreams || []).map(function(dream) {
                var steps = dream.steps || [];
                var done = steps.filter(function(step) { return feedStepState(step) === 'done'; }).length;
                var rows = steps.map(function(step) { return demoStepRow(step.title, feedStepState(step), '', step.comment); }).join('');
                return '<div class="feed-slide">' + demoHero(dream.title || 'Мечта', '', demoPhoto(dream), demo) + '<div class="feed-body"><div class="feed-today"><b>Сегодня</b><span class="feed-pill">' + done + ' из ' + steps.length + ' выполнено</span></div>' + demoBar(done, steps.length) + islandActivityLine(dream) + '<div class="feed-steps">' + rows + '</div>' + reactionActionRow(post, helpButton(dream)) + '</div></div>';
            }));
            var summary = payload.summary;
            if (!summary || summary.total == null) {
                var total = 0;
                var doneAll = 0;
                (payload.dreams || []).forEach(function(dream) {
                    (dream.steps || []).forEach(function(step) {
                        total += 1;
                        if (feedStepState(step) === 'done') doneAll += 1;
                    });
                });
                summary = { done: doneAll, total: total };
            }
            var finalHelp = post.author_id && post.can_help !== false ? '<button type="button" class="feed-help-link feed-help-final" data-feed-help="final" data-owner-id="' + escapeAttr(post.author_id) + '" data-dream-owner="' + escapeAttr(post.author || '') + '">Помочь</button>' : '';
            slides.push(dayFinaleSlide(post, summary, reactionActionRow(post, finalHelp)));
            return slides.join('');
        }

function fitFeedMetrics(root) {
    var sizes = [20, 18, 16, 15, 14, 13, 12];
    (root || document).querySelectorAll('.feed-delta').forEach(function(row) {
        var slots = [...row.querySelectorAll('.feed-fit')];
        slots.forEach(function(slot) {
            var text = slot.querySelector('.feed-fit-text');
            if (!text) return;
            if (!slot.dataset.label) slot.dataset.label = text.textContent;
            var plain = slot.dataset.label;
            slot.classList.remove('is-marquee', 'is-scroll');
            text.textContent = plain;
            slot.style.fontSize = '';
        });
        var chosen = sizes[sizes.length - 1];
        var fitted = false;
        sizes.forEach(function(size) {
            if (fitted) return;
            slots.forEach(function(slot) { slot.style.fontSize = size + 'px'; });
            var ok = slots.every(function(slot) {
                var text = slot.querySelector('.feed-fit-text');
                return text.scrollWidth <= slot.clientWidth + 1;
            });
            if (ok) { chosen = size; fitted = true; }
        });
        var reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        slots.forEach(function(slot) {
            slot.style.fontSize = chosen + 'px';
            var text = slot.querySelector('.feed-fit-text');
            if (text.scrollWidth <= slot.clientWidth + 1) return;
            if (reduce) { slot.classList.add('is-scroll'); return; }
            var plain = text.textContent;
            slot.classList.add('is-marquee');
            text.textContent = '';
            var track = document.createElement('span');
            track.className = 'feed-fit-track';
            var a = document.createElement('span');
            a.textContent = plain;
            var b = document.createElement('span');
            b.textContent = plain;
            b.setAttribute('aria-hidden', 'true');
            track.appendChild(a);
            track.appendChild(b);
            text.appendChild(track);
        });
    });
}
function placeFinaleList(host) {
    (host || document).querySelectorAll('.feed-day-finale').forEach(function(slide) {
        var stage = slide.closest('.feed-stage');
        var dots = stage && stage.querySelector('.feed-dots');
        var glass = slide.querySelector('.feed-glass-row');
        var list = slide.querySelector('.feed-day-list');
        if (!dots || !glass || !list) return;
        list.style.marginTop = '0px';
        var extra = Math.ceil(dots.getBoundingClientRect().bottom - glass.getBoundingClientRect().bottom + 8);
        list.style.marginTop = extra > 0 ? extra + 'px' : '0px';
    });
}
