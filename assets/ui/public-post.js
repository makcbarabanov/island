(function () {
    'use strict';
    var host = document.getElementById('public-island-feed');
    var postId = document.body.dataset.postId || '';
    var state = document.body.dataset.pageState || '';
    var dataNode = document.getElementById('public-post-data');
    var data = { posts: [], next_before: null, next_after: null };
    try { data = JSON.parse(dataNode ? dataNode.textContent : '{}') || data; } catch (e) {}
    var loading = false;
    var observer = null;
    var beforeCursor = data.next_before;
    var afterCursor = data.next_after;

    function setHeight() {
        if (host && host.clientHeight) host.style.setProperty('--public-feed-height', host.clientHeight + 'px');
    }

    function lightUrl(url, view) {
        if (!url || url.indexOf('view=') !== -1 || url.indexOf('data:') === 0 || url.indexOf('blob:') === 0) return url;
        var next = url.indexOf('/media/') !== -1 ? url.replace('/media/', '/public-media/') : url;
        return next + (next.indexOf('?') >= 0 ? '&' : '?') + 'view=' + (view || 'feed');
    }

    function lightHtml(html) {
        return String(html || '')
            .replace(/<img\b[^>]*>/g, function (tag) {
                return tag.replace(/\ssrc="([^"]+)"/, function (_, src) {
                    var avatar = /feed-avatar/.test(tag) || /\/avatars\//.test(src);
                    var view = avatar ? 'avatar' : 'feed';
                    return ' data-full-src="' + originalUrl(src).replace(/"/g, '&quot;') + '" src="' + lightUrl(src, view).replace(/"/g, '&quot;') + '"';
                });
            })
            .replace(/url\((['"]?)([^'")]+)\1\)/g, function (_, quote, url) {
                return 'url(' + quote + lightUrl(url, 'feed') + quote + ')';
            });
    }

    function originalUrl(url) {
        if (!url) return '';
        var next = String(url).replace('/public-media/', '/media/');
        next = next.replace(/([?&])view=(?:feed|card|avatar)(?=&|$)/, '');
        next = next.replace(/\?&/, '?').replace(/[?&]$/, '');
        return next;
    }

    function lighten(root, eager) {
        root.querySelectorAll('img[src]').forEach(function (img) {
            var src = img.getAttribute('src');
            if (!src) return;
            img.dataset.fullSrc = originalUrl(src);
            var avatar = img.classList.contains('feed-avatar') || !!(img.closest && img.closest('.tz-celebration-helper'));
            img.setAttribute('src', lightUrl(src, avatar ? 'avatar' : 'feed'));
            img.decoding = 'async';
            if (!eager) img.loading = 'lazy';
        });
        root.querySelectorAll('[style]').forEach(function (el) {
            var style = el.getAttribute('style');
            if (!style || style.indexOf('url(') === -1) return;
            el.setAttribute('style', style.replace(/url\((['"]?)([^'")]+)\1\)/g, function (_, quote, url) {
                el.dataset.fullBg = originalUrl(url);
                return 'url(' + quote + lightUrl(url, 'feed') + quote + ')';
            }));
        });
    }

    function park(el) {
        var style = el.getAttribute('style') || '';
        if (style.indexOf('url(') === -1 || el.hasAttribute('data-public-style')) return;
        el.setAttribute('data-public-style', style);
        el.setAttribute('style', style.replace(/url\((['"]?)([^'")]+)\1\)/g, 'none'));
    }

    function restore(el) {
        var style = el.getAttribute('data-public-style');
        if (!style) return;
        el.setAttribute('style', style);
        el.removeAttribute('data-public-style');
    }

    function openPhoto(src) {
        if (!src) return;
        var box = document.getElementById('public-photo-view');
        var img = box.querySelector('img');
        img.src = src;
        box.hidden = false;
    }

    function closePhoto() {
        var box = document.getElementById('public-photo-view');
        box.hidden = true;
        box.querySelector('img').removeAttribute('src');
    }

    async function sharePost(id) {
        var url = new URL('/island/post/' + id, location.origin).href;
        var status = document.getElementById('public-post-status');
        if (navigator.share) {
            try { await navigator.share({ title: 'Остров', url: url }); return; }
            catch (error) { if (error.name === 'AbortError') return; }
        }
        try {
            await navigator.clipboard.writeText(url);
            if (status) status.textContent = 'Ссылка скопирована';
        } catch (error) { window.prompt('Скопируй ссылку', url); }
    }

    function invite(kind) {
        if (window.IslandGuestInvite) {
            window.IslandGuestInvite.show({
                message: kind === 'dream'
                    ? 'Чтобы добавить свою мечту, пожалуйста, зарегистрируйся.'
                    : kind === 'profile'
                    ? 'Профили жителей Острова доступны после регистрации.'
                    : 'Чтобы поставить реакцию, пожалуйста, зарегистрируйся.',
                create: kind === 'dream'
            });
            return;
        }
        location.assign(kind === 'dream' ? '/?stay=1&register=1&create=1' : '/?stay=1&register=1');
    }

    function bind(root) {
        root.querySelectorAll('[data-island-share]').forEach(function (button) {
            var card = button.closest('.feed-post');
            if (card) card.append(button);
            button.onclick = function () { sharePost(button.dataset.islandShare); };
        });
        root.querySelectorAll('.feed-reaction').forEach(function (button) {
            button.addEventListener('click', function () { invite('like'); });
        });
        root.querySelectorAll('a[href^="/island/resident/"]').forEach(function (link) {
            link.addEventListener('click', function (event) {
                if (!data.signed_in) {
                    event.preventDefault();
                    invite('profile');
                    return;
                }
                var match = (link.getAttribute('href') || '').match(/^\/island\/resident\/(\d+)/);
                if (match && window.IslandResidentProfile) {
                    event.preventDefault();
                    IslandResidentProfile.open(match[1]);
                }
            });
        });
        root.querySelectorAll('.feed-carousel').forEach(function (scroller) {
            var dots = scroller.parentElement.querySelectorAll('.feed-dot');
            if (!dots.length) return;
            var sync = function () {
                var slide = scroller.querySelector('.feed-slide');
                var gap = parseFloat(getComputedStyle(scroller).columnGap) || 0;
                var step = ((slide ? slide.offsetWidth : scroller.clientWidth) || 1) + gap;
                var index = Math.round(scroller.scrollLeft / step);
                if (index < 0) index = 0;
                if (index > dots.length - 1) index = dots.length - 1;
                dots.forEach(function (dot, number) { dot.classList.toggle('is-on', number === index); });
            };
            scroller.addEventListener('scroll', sync, { passive: true });
            sync();
        });
        fitFeedMetrics(root);
        placeFinaleList(root);
    }

    function switchGuestTab(tab) {
        document.querySelectorAll('[data-guest-tab]').forEach(function (button) {
            button.classList.toggle('is-on', button.getAttribute('data-guest-tab') === tab);
        });
        document.querySelectorAll('[data-guest-panel]').forEach(function (panel) {
            panel.hidden = panel.getAttribute('data-guest-panel') !== tab;
        });
        if (tab === 'vitrine' && window.IslandGuestVitrine) {
            var vitrine = document.getElementById('public-island-vitrine');
            if (vitrine && !vitrine.dataset.ready) {
                window.IslandGuestVitrine.mount(vitrine);
                vitrine.dataset.ready = '1';
            }
            window.IslandGuestVitrine.load();
        }
        if (tab === 'feed') setHeight();
    }

    function ensureObserver() {
        if (observer) return observer;
        observer = new IntersectionObserver(function (entries, obs) {
            entries.forEach(function (entry) {
                if (!entry.isIntersecting) return;
                restore(entry.target);
                entry.target.querySelectorAll('[data-public-style]').forEach(restore);
                entry.target.querySelectorAll('img[data-feed-src]').forEach(function (img) {
                    img.src = img.dataset.feedSrc;
                    img.removeAttribute('data-feed-src');
                });
                obs.unobserve(entry.target);
            });
        }, { root: host, rootMargin: '120px 0px', threshold: 0.01 });
        return observer;
    }

    function paint(posts, direction) {
        var page = document.createElement('div');
        page.style.display = 'contents';
        page.innerHTML = lightHtml(renderFeedCards(posts || [], false)
            .replaceAll('/assets/ui/feed-day-path.png', '/assets/ui/feed-day-path-mobile.webp'));
        var cards = page.querySelectorAll('.feed-post');
        cards.forEach(function (card, index) {
            var post = posts[index];
            card.dataset.feedPostId = post.id;
            var selected = !direction && String(post.id) === String(postId);
            lighten(card, selected);
            if (selected) return;
            card.querySelectorAll('img[src]').forEach(function (img) {
                img.dataset.feedSrc = img.getAttribute('src');
                img.removeAttribute('src');
            });
            park(card);
            card.querySelectorAll('[style]').forEach(park);
            card.dataset.deferMedia = '1';
        });
        if (direction === 'after') host.prepend(page);
        else host.append(page);
        bind(page);
        var startDeferred = function () {
            page.querySelectorAll('[data-defer-media="1"]').forEach(function (card) {
                card.removeAttribute('data-defer-media');
                ensureObserver().observe(card);
            });
        };
        if (!direction) {
            var selectedCard = page.querySelector('[data-feed-post-id="' + postId + '"]');
            var selectedImg = selectedCard && selectedCard.querySelector('img.tz-celebration-photo, img.feed-hero-img, img[src]');
            if (selectedImg && !selectedImg.complete) selectedImg.addEventListener('load', startDeferred, { once: true });
            else setTimeout(startDeferred, 0);
            setTimeout(startDeferred, 1200);
        } else startDeferred();
        return cards;
    }

    async function loadMore(direction) {
        if (loading) return;
        var cursor = direction === 'before' ? beforeCursor : afterCursor;
        if (!cursor) return;
        loading = true;
        try {
            var response = await fetch('/api/public/island/feed?' + direction + '=' + encodeURIComponent(cursor), { cache: 'no-store' });
            if (!response.ok) return;
            var next = await response.json();
            var previousHeight = host.scrollHeight;
            var previousScroll = host.scrollTop;
            paint(next.posts || [], direction);
            if (direction === 'before') beforeCursor = next.next_before;
            else afterCursor = next.next_after;
            if (direction === 'after' && (next.posts || []).length) {
                host.scrollTop = previousScroll + host.scrollHeight - previousHeight;
            }
        } catch (e) {}
        loading = false;
    }

    if (!host) return;
    setHeight();
    window.addEventListener('resize', function () {
        setHeight();
        fitFeedMetrics(host);
        placeFinaleList(host);
    });

    if (state !== 'ok' || !(data.posts || []).length) {
        host.innerHTML = '<p class="public-post-empty">Страница недоступна.</p>';
        return;
    }

    var cards = paint(data.posts, null);
    var keepSelected = true;
    function scrollSelected() {
        if (!keepSelected) return;
        var selected = host.querySelector('[data-feed-post-id="' + postId + '"]');
        if (!selected) return;
        host.scrollTop += selected.getBoundingClientRect().top - host.getBoundingClientRect().top;
    }
    scrollSelected();
    requestAnimationFrame(function () { scrollSelected(); requestAnimationFrame(scrollSelected); });
    window.addEventListener('load', scrollSelected);
    host.addEventListener('load', function (event) {
        if (event.target && event.target.tagName === 'IMG') scrollSelected();
    }, true);
    host.addEventListener('pointerdown', function () { keepSelected = false; });
    host.addEventListener('wheel', function () { keepSelected = false; }, { passive: true });
    host.addEventListener('touchstart', function () { keepSelected = false; }, { passive: true });
    setTimeout(function () { scrollSelected(); keepSelected = false; }, 1800);

    host.addEventListener('scroll', function () {
        if (loading) return;
        if (afterCursor && host.scrollTop < host.clientHeight / 2) loadMore('after');
        else if (beforeCursor && host.scrollHeight - host.scrollTop - host.clientHeight < host.clientHeight / 2) loadMore('before');
    }, { passive: true });

    host.addEventListener('click', function (event) {
        if (event.target.closest('button, a')) return;
        var img = event.target.closest('img.feed-hero-img, img.tz-celebration-photo, img.feed-avatar');
        if (img && img.dataset.fullSrc && !img.classList.contains('feed-avatar')) {
            openPhoto(img.dataset.fullSrc);
            return;
        }
        var stage = event.target.closest('.feed-single-image-stage, .feed-hero');
        if (!stage) return;
        var heroImg = stage.querySelector('img.feed-hero-img');
        if (heroImg && heroImg.dataset.fullSrc) {
            openPhoto(heroImg.dataset.fullSrc);
            return;
        }
        var bg = stage.dataset.fullBg || (stage.closest('[data-full-bg]') && stage.closest('[data-full-bg]').dataset.fullBg);
        if (bg) openPhoto(bg);
    });

    document.getElementById('public-photo-close').onclick = closePhoto;
    document.getElementById('public-photo-view').addEventListener('click', function (event) {
        if (event.target.id === 'public-photo-view' || event.target.id === 'public-photo-close') closePhoto();
    });
    document.addEventListener('keydown', function (event) {
        if (event.key === 'Escape') closePhoto();
    });

    document.querySelectorAll('[data-guest-tab]').forEach(function (button) {
        button.addEventListener('click', function () {
            switchGuestTab(button.getAttribute('data-guest-tab') || 'feed');
        });
    });
    var createBtn = document.getElementById('public-island-create');
    if (createBtn) createBtn.addEventListener('click', function () { invite('dream'); });
    if (location.hash === '#vitrine') switchGuestTab('vitrine');
})();
