(function (root) {
    var state = {
        loaded: false,
        filter: 'all',
        dreams: [],
        host: null
    };

    function esc(value) {
        return String(value == null ? '' : value)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function money(value) {
        var n = Number(value);
        if (!isFinite(n) || n <= 0) return '';
        if (n < 1000) return Math.round(n) + ' ₽';
        if (n < 1e6) return (Math.round(n / 100) / 10).toString().replace('.', ',') + ' т.р.';
        if (n < 1e9) return (Math.round(n / 1e5) / 10).toString().replace('.', ',') + ' млн';
        return (Math.round(n / 1e8) / 10).toString().replace('.', ',') + ' млрд';
    }

    function invite(kind) {
        var messages = {
            dream: 'Чтобы добавить свою мечту, пожалуйста, зарегистрируйся.',
            help: 'Чтобы помочь мечте, пожалуйста, зарегистрируйся.',
            like: 'Чтобы поставить реакцию, пожалуйста, зарегистрируйся.',
            favorite: 'Чтобы добавить мечту в избранное, пожалуйста, зарегистрируйся.',
            profile: 'Профили жителей Острова доступны после регистрации.'
        };
        if (root.IslandGuestInvite) {
            root.IslandGuestInvite.show({
                message: messages[kind] || messages.profile,
                create: kind === 'dream',
                onRegister: typeof state.onRegister === 'function' ? state.onRegister : null,
                onLogin: typeof state.onLogin === 'function' ? state.onLogin : null
            });
        } else {
            location.assign(kind === 'dream' ? '/?stay=1&register=1&create=1' : '/?stay=1&register=1');
        }
    }

    function filtered() {
        if (state.filter === 'all') return state.dreams;
        return state.dreams.filter(function (dream) { return dream.status === state.filter; });
    }

    function render() {
        if (!state.host) return;
        var list = state.host.querySelector('[data-guest-vitrine-list]');
        if (!list) return;
        var dreams = filtered();
        if (!dreams.length) {
            list.innerHTML = '<p class="island-guest-empty">Пока нет открытых мечт для этого фильтра.</p>';
            return;
        }
        list.innerHTML = dreams.map(function (dream) {
            var price = money(dream.price);
            var photo = dream.image_url
                ? '<img class="island-guest-dream-photo" alt="" src="' + esc(dream.image_url) + '">'
                : '<div class="island-guest-dream-photo is-empty" aria-hidden="true">🌱</div>';
            return '<article class="island-guest-dream" data-dream-id="' + esc(dream.id) + '" data-author-id="' + esc(dream.user_id) + '">'
                + photo
                + '<div class="island-guest-dream-main">'
                + '<p class="island-guest-dream-author"><button type="button" data-guest-action="profile">' + esc(dream.user_name || 'Житель') + '</button></p>'
                + '<p class="island-guest-dream-title">' + esc(dream.dream || 'Мечта') + '</p>'
                + (price ? '<p class="island-guest-dream-price">' + esc(price) + '</p>' : '')
                + '<div class="island-guest-dream-actions">'
                + '<button type="button" data-guest-action="like">❤️ ' + esc(dream.likes_count || 0) + '</button>'
                + '<button type="button" data-guest-action="favorite">⭐ ' + esc(dream.favorites_count || 0) + '</button>'
                + '<button type="button" class="island-guest-help" data-guest-action="help">Помочь</button>'
                + '</div></div></article>';
        }).join('');
    }

    function bind() {
        if (!state.host || state.host.dataset.bound === '1') return;
        state.host.dataset.bound = '1';
        state.host.addEventListener('click', function (event) {
            var filter = event.target.closest('[data-guest-filter]');
            if (filter) {
                state.filter = filter.getAttribute('data-guest-filter') || 'all';
                state.host.querySelectorAll('[data-guest-filter]').forEach(function (button) {
                    button.classList.toggle('is-on', button === filter);
                });
                render();
                return;
            }
            var action = event.target.closest('[data-guest-action]');
            if (action) invite(action.getAttribute('data-guest-action'));
        });
    }

    function mount(host, options) {
        state.host = host;
        state.onRegister = options && options.onRegister;
        state.onLogin = options && options.onLogin;
        host.innerHTML = ''
            + '<div class="island-guest-vitrine-filters">'
            + '<button type="button" data-guest-filter="all" class="is-on">Все</button>'
            + '<button type="button" data-guest-filter="in_progress">В процессе</button>'
            + '<button type="button" data-guest-filter="planned">Ждут</button>'
            + '<button type="button" data-guest-filter="done">Сбылись</button>'
            + '</div>'
            + '<div data-guest-vitrine-list class="island-guest-vitrine-list"><p class="island-guest-empty">Загрузка Витрины…</p></div>';
        bind();
    }

    function load() {
        if (!state.host) return Promise.resolve();
        if (state.loaded) {
            render();
            return Promise.resolve();
        }
        var list = state.host.querySelector('[data-guest-vitrine-list]');
        return fetch('/dreams/showcase?showcase_filter=all', { cache: 'no-store', credentials: 'same-origin' })
            .then(function (response) { return response.ok ? response.json() : Promise.reject(); })
            .then(function (data) {
                state.dreams = Array.isArray(data.dreams) ? data.dreams : [];
                state.loaded = true;
                render();
            })
            .catch(function () {
                if (list) list.innerHTML = '<p class="island-guest-error">Не удалось загрузить Витрину. Попробуй ещё раз позже.</p>';
            });
    }

    root.IslandGuestVitrine = { mount: mount, load: load, invite: invite };
})(window);
