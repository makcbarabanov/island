(function (root) {
    var overlay = null;

    function ensure() {
        if (overlay) return overlay;
        overlay = document.createElement('div');
        overlay.id = 'island-guest-invite';
        overlay.hidden = true;
        overlay.innerHTML = ''
            + '<div class="island-guest-invite-card" role="dialog" aria-modal="true" aria-labelledby="island-guest-invite-title">'
            + '<h2 id="island-guest-invite-title">Стань жителем Острова</h2>'
            + '<p class="island-guest-invite-text"></p>'
            + '<div class="island-guest-invite-actions">'
            + '<a class="island-guest-invite-primary" data-invite-register href="/?stay=1&amp;register=1">Зарегистрироваться</a>'
            + '<a class="island-guest-invite-secondary" data-invite-login href="/?stay=1&amp;login=1">Войти</a>'
            + '<button type="button" class="island-guest-invite-continue" data-invite-continue>Продолжить просмотр</button>'
            + '</div></div>';
        document.body.appendChild(overlay);
        overlay.addEventListener('click', function (event) {
            if (event.target === overlay) hide();
        });
        overlay.querySelector('[data-invite-continue]').addEventListener('click', hide);
        return overlay;
    }

    function hide() {
        if (!overlay) return;
        overlay.hidden = true;
        document.body.classList.remove('island-guest-invite-open');
    }

    function show(options) {
        options = options || {};
        var box = ensure();
        var text = box.querySelector('.island-guest-invite-text');
        text.textContent = options.message
            || 'Профили, реакции, избранное и помощь доступны после регистрации. Зарегистрируйся, чтобы участвовать в жизни Острова.';
        var register = box.querySelector('[data-invite-register]');
        var login = box.querySelector('[data-invite-login]');
        var create = options.create ? '&create=1' : '';
        register.href = '/?stay=1&register=1' + create;
        login.href = '/?stay=1&login=1';
        if (typeof options.onRegister === 'function') {
            register.onclick = function (event) {
                event.preventDefault();
                hide();
                options.onRegister();
            };
        } else {
            register.onclick = null;
        }
        if (typeof options.onLogin === 'function') {
            login.onclick = function (event) {
                event.preventDefault();
                hide();
                options.onLogin();
            };
        } else {
            login.onclick = null;
        }
        box.hidden = false;
        document.body.classList.add('island-guest-invite-open');
    }

    root.IslandGuestInvite = { show: show, hide: hide };
})(window);
