/* Компактный ряд способов связи: TG / MAX / VK / WhatsApp / email. */
(function (root) {
    'use strict';

    var ICONS = {
        phone: '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M7.2 3.8c.4-.4 1-.5 1.5-.2l2.1 1.3c.5.3.7.9.5 1.4l-.8 2.1c-.2.5-.1 1 .3 1.4l2.4 2.4c.4.4.9.5 1.4.3l2.1-.8c.5-.2 1.1 0 1.4.5l1.3 2.1c.3.5.2 1.1-.2 1.5l-1.3 1.3c-.5.5-1.2.7-1.9.5-2.3-.6-4.7-2.2-6.8-4.3S5.3 9.2 4.7 6.9c-.2-.7 0-1.4.5-1.9L7.2 3.8z"/></svg>',
        telegram: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M11.944 0A12 12 0 0 0 0 12a12 12 0 0 0 12 12 12 12 0 0 0 12-12A12 12 0 0 0 12 0a12 12 0 0 0-.056 0zm4.962 7.224c.1-.002.321.023.465.14a.506.506 0 0 1 .171.325c.016.093.036.306.02.472-.18 1.898-.962 6.502-1.36 8.627-.168.9-.499 1.201-.82 1.23-.696.065-1.225-.46-1.9-.902-1.056-.693-1.653-1.124-2.678-1.8-1.185-.78-.417-1.21.258-1.91.177-.184 3.247-2.977 3.307-3.23.007-.032.014-.15-.056-.212s-.174-.041-.249-.024c-.106.024-1.793 1.14-5.061 3.345-.48.33-.913.49-1.302.48-.428-.008-1.252-.241-1.865-.44-.752-.245-1.349-.374-1.297-.789.027-.216.325-.437.893-.663 3.498-1.524 5.83-2.529 6.998-3.014 3.332-1.386 4.025-1.627 4.476-1.635z"/></svg>',
        whatsapp: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M17.472 14.382c-.297-.149-1.758-.867-2.03-.967-.273-.099-.471-.148-.67.15-.197.297-.767.966-.94 1.164-.173.199-.347.223-.644.075-.297-.15-1.255-.463-2.39-1.475-.883-.788-1.48-1.761-1.653-2.059-.173-.297-.018-.458.13-.606.134-.133.298-.347.446-.52.149-.174.198-.298.298-.497.099-.198.05-.371-.025-.52-.075-.149-.669-1.612-.916-2.207-.242-.579-.487-.5-.669-.51-.173-.008-.371-.01-.57-.01-.198 0-.52.074-.792.372-.272.297-1.04 1.016-1.04 2.479 0 1.462 1.065 2.875 1.213 3.074.149.198 2.096 3.2 5.077 4.487.709.306 1.262.489 1.694.625.712.227 1.36.195 1.871.118.571-.085 1.758-.719 2.006-1.413.248-.694.248-1.289.173-1.413-.074-.124-.272-.198-.57-.347m-5.421 7.403h-.004a9.87 9.87 0 0 1-5.031-1.378l-.361-.214-3.741.982.998-3.648-.235-.374a9.86 9.86 0 0 1-1.51-5.26c.001-5.45 4.436-9.884 9.888-9.884 2.64 0 5.122 1.03 6.988 2.898a9.825 9.825 0 0 1 2.893 6.994c-.003 5.45-4.435 9.884-9.885 9.884m8.413-18.297A11.815 11.815 0 0 0 12.05 0C5.495 0 .16 5.335.157 11.892c0 2.096.547 4.142 1.588 5.945L.057 24l6.305-1.654a11.882 11.882 0 0 0 5.683 1.448h.005c6.554 0 11.89-5.335 11.893-11.893a11.821 11.821 0 0 0-3.48-8.413z"/></svg>',
        vk: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="m9.489.004.729-.003h3.564l.73.003.914.01.433.007.418.011.403.014.388.016.374.021.36.025.345.03.333.033c1.74.196 2.933.616 3.833 1.516s1.32 2.092 1.516 3.833l.034.333.029.346.025.36.02.373.025.588.012.41.013.644.009.915.004.98-.001 3.313-.003.73-.01.914-.007.433-.011.418-.014.403-.016.388-.021.374-.025.36-.03.345-.033.333c-.196 1.74-.616 2.933-1.516 3.833s-2.092 1.32-3.833 1.516l-.333.034-.346.029-.36.025-.373.02-.588.025-.41.012-.644.013-.915.009-.98.004-3.313-.001-.73-.003-.914-.01-.433-.007-.418-.011-.403-.014-.388-.016-.374-.021-.36-.025-.345-.03-.333-.033c-1.74-.196-2.933-.616-3.833-1.516S.367 20.221.171 18.48l-.034-.333-.029-.346-.025-.36-.02-.373-.025-.588-.012-.41-.013-.644-.009-.915-.004-.98.001-3.313.003-.73.01-.914.007-.433.011-.418.014-.403.016-.388.021-.374.025-.36.03-.345.033-.333c.196-1.74.616-2.933 1.516-3.833S3.779.367 5.52.171l.333-.034.346-.029.36-.025.373-.02.588-.025.41-.012.644-.013zM6.79 7.3H4.05c.13 6.24 3.25 9.99 8.72 9.99h.31v-3.57c2.01.2 3.53 1.67 4.14 3.57h2.84c-.78-2.84-2.83-4.41-4.11-5.01 1.28-.74 3.08-2.54 3.51-4.98h-2.58c-.56 1.98-2.22 3.78-3.8 3.95V7.3H10.5v6.92c-1.6-.4-3.62-2.34-3.71-6.92"/></svg>',
        email: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" aria-hidden="true"><g fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="2.5" y="5" width="19" height="14" rx="2"/><path d="m3 7 9 6 9-6"/></g></svg>',
        max: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" aria-hidden="true"><path fill="currentColor" d="M50.7571 0.261719C78.2929 0.261719 99.8857 22.5974 99.8857 50.1474C99.8857 77.6974 77.6071 99.4903 51.0214 99.4903C41.5857 99.4903 37.0143 98.1617 29.65 92.9474C29.1429 92.5903 28.45 92.6831 28.0214 93.1403C22.3571 99.1831 7.85 103.426 7.18571 95.176C7.18571 80.7903 0 71.4474 0 49.876C0 21.5546 23.2214 0.261719 50.7571 0.261719ZM51.5286 24.8117C38.4643 24.126 28.2643 33.1974 26.0143 47.3831C24.15 59.1332 27.45 73.4546 30.2786 74.176C31.4786 74.4832 34.3571 72.276 36.4571 70.2974C36.85 69.926 37.45 69.8617 37.9071 70.1474C41.1786 72.1474 44.8786 73.6474 48.9571 73.8617C62.3714 74.5617 74.2571 64.0617 74.9643 50.6474C75.6643 37.2331 64.9429 25.5046 51.5286 24.8046V24.8117Z"/></svg>'
    };

    var META = [
        { key: 'telegram', label: 'Telegram', placeholder: '@username, t.me/… или номер', type: 'text' },
        { key: 'contact_max', label: 'MAX', placeholder: 'https://max.ru/u/… или номер', type: 'text', icon: 'max' },
        { key: 'vk', label: 'ВКонтакте', placeholder: 'Ссылка на профиль', type: 'text' },
        { key: 'contact_whatsapp', label: 'WhatsApp', placeholder: 'Номер WhatsApp', type: 'tel', icon: 'whatsapp' },
        { key: 'email', label: 'Электронная почта', placeholder: 'name@example.com', type: 'email' }
    ];

    // Public contact rows (profile and help modal) use the same original SVG
    // assets. Values arrive either as the profile's {channel, url} array or
    // as a contact object from the help endpoint.
    var PUBLIC_META = [
        { key: 'phone', label: 'Телефон', asset: null },
        { key: 'telegram', label: 'Telegram', asset: 'telegram' },
        { key: 'max', label: 'MAX', asset: 'max' },
        { key: 'vk', label: 'ВКонтакте', asset: 'vk' },
        { key: 'whatsapp', label: 'WhatsApp', asset: 'whatsapp' },
        { key: 'email', label: 'Почта', asset: 'email' }
    ];
    var PUBLIC_ALIASES = {
        contact_phone: 'phone',
        contact_max: 'max',
        contact_whatsapp: 'whatsapp'
    };

    function esc(value) {
        return String(value == null ? '' : value)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function normalizePublicContacts(input) {
        var values = {};
        if (Array.isArray(input)) {
            input.forEach(function (entry) {
                if (!entry) return;
                var key = String(entry.channel || entry.key || '').trim();
                key = PUBLIC_ALIASES[key] || key;
                var href = entry.url || entry.href || entry.value || '';
                if (key && href) values[key] = String(href);
            });
        } else if (input && typeof input === 'object') {
            Object.keys(input).forEach(function (rawKey) {
                var key = PUBLIC_ALIASES[rawKey] || rawKey;
                var value = input[rawKey];
                if (value && typeof value === 'object') value = value.url || value.href || value.value || '';
                if (key && value) values[key] = String(value);
            });
        }
        return values;
    }

    function safePublicHref(value) {
        var href = String(value || '').trim();
        return /^(?:https?:\/\/|mailto:|tel:)/i.test(href) ? href : '';
    }

    function renderPublic(input, options) {
        options = options || {};
        var values = normalizePublicContacts(input);
        var className = options.className || 'island-public-contacts';
        var itemClass = options.itemClass || 'island-public-contact';
        var items = PUBLIC_META.filter(function (meta) {
            return values[meta.key] && (meta.asset || (meta.key === 'phone' && options.phoneIconHtml));
        });
        if (!items.length) return '';
        var html = '<div class="' + esc(className) + '" role="list" style="--contact-count:' + items.length + '">';
        items.forEach(function (meta) {
            var href = safePublicHref(values[meta.key]);
            var tag = href ? 'a' : 'span';
            var attrs = ' class="' + esc(itemClass) + ' is-' + esc(meta.key) + (href ? ' is-link' : '') + '" role="listitem" aria-label="' + esc(meta.label) + '"';
            if (href) attrs += ' href="' + esc(href) + '" target="_blank" rel="noopener noreferrer"';
            var icon = meta.key === 'phone' && options.phoneIconHtml
                ? options.phoneIconHtml
                : '<span class="island-contact-glyph" data-contact-icon="' + esc(meta.asset) + '" aria-hidden="true"></span>';
            html += '<' + tag + attrs + '>' + icon + '</' + tag + '>';
        });
        return html + '</div>';
    }

    function normalizePhone(value) {
        var digits = String(value || '').replace(/\D/g, '');
        if (!digits) return '';
        if (digits.length === 11 && (digits.charAt(0) === '8' || digits.charAt(0) === '7')) {
            return '+7' + digits.slice(1);
        }
        if (digits.length === 10) return '+7' + digits;
        if (String(value || '').trim().charAt(0) === '+') return '+' + digits;
        return digits;
    }

    function isFilled(value) {
        return String(value || '').trim().length > 0;
    }

    function digitsOf(value) {
        return String(value || '').replace(/\D/g, '');
    }

    function isPhone(value) {
        var digits = digitsOf(value);
        return digits.length >= 10 && digits.length <= 15;
    }

    function isTelegram(value) {
        var v = String(value || '').trim();
        if (/^@?[A-Za-z0-9_]{5,32}$/.test(v)) return true;
        if (/^(https?:\/\/)?(t\.me|telegram\.me)\/[A-Za-z0-9_]{5,32}\/?$/i.test(v)) return true;
        return isPhone(v);
    }

    function isMax(value) {
        var v = String(value || '').trim();
        if (extractMaxLink(v)) return true;
        return isPhone(v);
    }

    function extractMaxLink(value) {
        var raw = String(value || '').trim();
        var match = raw.match(/https:\/\/max\.ru\/u\/([A-Za-z0-9][A-Za-z0-9._~-]*)(\/?)((?=$)|(?=[\s.,;:!?\u0029\u005d\u007d>\"'»”]))/i);
        if (!match) return '';
        var end = match.index + match[0].length;
        if (end < raw.length && !/[\s.,;:!?\u0029\u005d\u007d>\"'»”]/.test(raw.charAt(end))) return '';
        return 'https://max.ru/u/' + match[1] + (match[2] || '');
    }

    function normalizeMax(value) {
        return extractMaxLink(value) || String(value || '').trim();
    }

    function isVk(value) {
        var v = String(value || '').trim();
        if (/^(https?:\/\/)?(m\.)?(vk\.com|vk\.ru)\/[A-Za-z0-9_.]+\/?$/i.test(v)) return true;
        if (/^@?[A-Za-z0-9_.]{2,64}$/.test(v)) return true;
        if (/^id\d+$/i.test(v)) return true;
        return false;
    }

    function isEmail(value) {
        return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(String(value || '').trim());
    }

    function validate(key, value) {
        var v = String(value || '').trim();
        if (!v) return 'Заполните поле';
        if (key === 'phone' && !isPhone(v)) return 'Укажите номер телефона';
        if (key === 'email' && !isEmail(v)) return 'Укажите корректный email';
        if (key === 'contact_whatsapp' && !isPhone(v)) return 'Укажите номер WhatsApp';
        if (key === 'telegram' && !isTelegram(v)) return 'Укажите имя пользователя Telegram, ссылку t.me или номер';
        if ((key === 'contact_max' || key === 'max') && !isMax(v)) return 'Укажите ссылку https://max.ru/u/... или номер MAX';
        if (key === 'vk' && !isVk(v)) return 'Укажите ссылку на профиль ВКонтакте';
        return '';
    }

    function paint(btn, state) {
        btn.classList.toggle('is-active', state === 'active');
        btn.classList.toggle('is-filled', state === 'filled');
        btn.classList.toggle('is-invalid', state === 'invalid');
    }

    function mount(host, options) {
        if (!host) return null;
        options = options || {};
        var channels = options.includePhone
            ? [{key: 'phone', label: 'Телефон', placeholder: '+7 ...', type: 'tel'}].concat(META)
            : META;
        var values = Object.assign({
            telegram: '',
            contact_max: '',
            vk: '',
            contact_whatsapp: '',
            email: ''
        }, options.values || {});
        var phoneSource = options.phoneSource || null;
        var phoneVisible = options.phoneVisible === true;
        var activeKey = null;
        var saving = false;
        var savingPreference = false;
        var preferred = options.preferred || null;
        var hold = null;
        var suppressClick = null;

        host.classList.add('island-contacts');
        host.innerHTML = ''
            + '<p class="island-contacts-label">Способы связи</p>'
            + '<p class="island-contacts-hint">' + (options.savePreferred
                ? 'Зажми на 1 с, чтобы выделить предпочитаемый способ связи'
                : 'Дополнительно, по желанию. Не мешает регистрации.') + '</p>'
            + '<div class="island-contacts-row" data-contacts-row></div>'
            + '<div class="island-contact-panel" data-contacts-panel hidden></div>';

        var row = host.querySelector('[data-contacts-row]');
        var panel = host.querySelector('[data-contacts-panel]');

        channels.forEach(function (meta) {
            var iconKey = meta.icon || meta.key;
            var btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'island-contact-btn';
            btn.dataset.contactKey = meta.key;
            btn.setAttribute('aria-label', meta.label);
            btn.innerHTML = ICONS[iconKey] + '<span class="island-contact-check" aria-hidden="true">✓</span>';
            if (isFilled(values[meta.key])) paint(btn, 'filled');
            if (options.savePreferred) {
                var star = document.createElement('span');
                star.className = 'island-contact-star';
                star.setAttribute('aria-hidden', 'true');
                star.textContent = '★';
                btn.appendChild(star);
            }
            row.appendChild(btn);
        });

        function renderPreferred() {
            if (!options.savePreferred) return;
            row.querySelectorAll('.island-contact-btn').forEach(function (btn) {
                var key = btn.dataset.contactKey;
                var selected = key === preferred && isFilled(values[key]);
                btn.classList.toggle('is-preferred', selected);
                var label = channels.find(function (meta) { return meta.key === key; }).label;
                btn.setAttribute('aria-label', label + (selected ? ', предпочитаемый способ связи' : ''));
            });
        }
        renderPreferred();

        function finishHold() {
            if (hold) clearTimeout(hold.timer);
            hold = null;
        }

        if (options.savePreferred) {
            row.classList.add('island-contacts-row-preference');
            row.addEventListener('pointerdown', function (event) {
                if (!event.isPrimary || event.button !== 0) return;
                finishHold();
                suppressClick = null;
                var btn = event.target.closest('.island-contact-btn');
                var key = btn && btn.dataset.contactKey;
                if (!key || !isFilled(values[key])) return;
                hold = {
                    id: event.pointerId,
                    x: event.clientX,
                    y: event.clientY,
                    timer: setTimeout(function () {
                        suppressClick = btn;
                        if (savingPreference || preferred === key) return;
                        savingPreference = true;
                        options.savePreferred(key).then(function (saved) {
                            preferred = saved;
                            renderPreferred();
                        }).catch(function (error) {
                            if (options.onPreferenceError) options.onPreferenceError(error);
                        }).finally(function () { savingPreference = false; });
                    }, 1000)
                };
            });
            row.addEventListener('pointermove', function (event) {
                if (hold && event.pointerId === hold.id &&
                    Math.hypot(event.clientX - hold.x, event.clientY - hold.y) > 12) finishHold();
            });
            ['pointerup', 'pointercancel', 'pointerleave'].forEach(function (type) {
                row.addEventListener(type, finishHold);
            });
            row.addEventListener('contextmenu', function (event) {
                if (hold || suppressClick) event.preventDefault();
            });
        }

        function primaryPhone() {
            if (options.includePhone) return normalizePhone(values.phone);
            if (typeof phoneSource === 'function') return normalizePhone(phoneSource());
            if (typeof phoneSource === 'string') return normalizePhone(phoneSource);
            return '';
        }

        function openPanel(key, focus) {
            var meta = channels.filter(function (m) { return m.key === key; })[0];
            if (!meta) return;
            activeKey = key;
            row.querySelectorAll('.island-contact-btn').forEach(function (btn) {
                var k = btn.dataset.contactKey;
                if (k === key) paint(btn, 'active');
                else paint(btn, isFilled(values[k]) ? 'filled' : 'neutral');
            });
            var phoneBlock = key === 'phone'
                ? '<label class="profile-phone-visible"><input type="checkbox" data-phone-visible><span>Показывать телефон жителям</span></label>'
                : '';
            var waBlock = '';
            if (key === 'contact_whatsapp') {
                waBlock = '<label class="island-contact-wa-row">'
                    + '<input type="checkbox" data-wa-same>'
                    + '<span>Использовать мой номер телефона</span></label>';
            }
            panel.hidden = false;
            panel.innerHTML = ''
                + '<label for="island-contact-input">' + esc(meta.label) + '</label>'
                + '<div class="island-contact-confirm-row">'
                + '<input id="island-contact-input" type="' + esc(meta.type) + '" placeholder="' + esc(meta.placeholder) + '" value="' + esc(values[key] || '') + '">'
                + '<button type="button" class="island-contact-confirm" data-contact-confirm aria-label="Сохранить">✓</button>'
                + '</div>'
                + waBlock + phoneBlock
                + '<p class="island-contact-panel-error" data-contact-error></p>';

            var input = panel.querySelector('input:not([type="checkbox"])');
            var phoneToggle = panel.querySelector('[data-phone-visible]');
            if (phoneToggle) {
                input.autocomplete = 'tel';
                phoneToggle.checked = phoneVisible;
                phoneToggle.addEventListener('change', function () {
                    phoneToggle.disabled = true;
                    options.savePhoneVisible(phoneToggle.checked).then(function (value) {
                        phoneVisible = value;
                    }).catch(function (error) {
                        if (options.onPreferenceError) options.onPreferenceError(error);
                    }).finally(function () {
                        var currentToggle = panel.querySelector('[data-phone-visible]');
                        if (currentToggle) {
                            currentToggle.checked = phoneVisible;
                            currentToggle.disabled = false;
                        }
                    });
                });
            }
            var same = panel.querySelector('[data-wa-same]');
            if (same) {
                var phone = primaryPhone();
                if (phone && values[key] && normalizePhone(values[key]) === phone) {
                    same.checked = true;
                    input.value = phone;
                    input.readOnly = true;
                }
                same.addEventListener('change', function () {
                    if (same.checked) {
                        input.value = primaryPhone();
                        input.readOnly = true;
                    } else {
                        input.readOnly = false;
                        if (normalizePhone(input.value) === primaryPhone()) input.value = '';
                        input.focus();
                    }
                });
            }
            if (focus !== false) input.focus();
        }

        function closePanelKeepFilled() {
            panel.hidden = true;
            panel.innerHTML = '';
            activeKey = null;
            row.querySelectorAll('.island-contact-btn').forEach(function (btn) {
                paint(btn, isFilled(values[btn.dataset.contactKey]) ? 'filled' : 'neutral');
            });
        }

        function showFieldError(msg) {
            var input = panel.querySelector('input:not([type="checkbox"])');
            var err = panel.querySelector('[data-contact-error]');
            if (input) input.classList.add('is-invalid');
            if (err) err.textContent = msg;
            var btn = row.querySelector('.island-contact-btn[data-contact-key="' + activeKey + '"]');
            if (btn) paint(btn, 'invalid');
        }

        function confirmActive() {
            if (!activeKey || saving) return Promise.resolve(false);
            var input = panel.querySelector('input:not([type="checkbox"])');
            var err = panel.querySelector('[data-contact-error]');
            var value = input ? input.value : '';
            var msg = options.allowClear && activeKey !== 'phone' && !String(value).trim() ? '' : validate(activeKey, value);
            if (msg) {
                showFieldError(msg);
                return Promise.resolve(false);
            }
            if (input) input.classList.remove('is-invalid');
            if (err) err.textContent = '';
            var key = activeKey;
            var saved = (key === 'contact_max' || key === 'max') ? normalizeMax(value) : String(value || '').trim();
            var save = typeof options.saveContact === 'function'
                ? options.saveContact(key, saved)
                : Promise.resolve();
            saving = true;
            return Promise.resolve(save).then(function (result) {
                saving = false;
                if (result === false) return false;
                if (typeof result === 'string') saved = result;
                values[key] = saved;
                if (key === 'phone' && input) input.value = saved;
                renderPreferred();
                if (key !== 'phone') closePanelKeepFilled();
                if (typeof options.onSaved === 'function') options.onSaved(key, saved);
                return true;
            }).catch(function (error) {
                saving = false;
                showFieldError((error && error.message) || 'Не удалось сохранить');
                return false;
            });
        }

        panel.addEventListener('click', function (event) {
            if (event.target.closest('[data-contact-confirm]')) confirmActive();
        });
        row.addEventListener('click', function (event) {
            var btn = event.target.closest('.island-contact-btn');
            if (!btn || !row.contains(btn)) return;
            if (suppressClick === btn && event.detail !== 0) {
                suppressClick = null;
                return;
            }
            var key = btn.dataset.contactKey;
            if (activeKey === key) {
                closePanelKeepFilled();
                return;
            }
            openPanel(key);
        });

        if (options.includePhone) openPanel('phone', false);

        return {
            getValues: function () {
                return {
                    telegram: values.telegram || null,
                    contact_max: values.contact_max || null,
                    vk: values.vk || null,
                    contact_whatsapp: values.contact_whatsapp || null,
                    email: values.email || null
                };
            },
            setValues: function (next) {
                values = Object.assign(values, next || {});
                renderPreferred();
                closePanelKeepFilled();
            },
            confirmOpen: function () {
                return Promise.resolve(true);
            }
        };
    }

    root.IslandContactChannels = {
        mount: mount,
        renderPublic: renderPublic,
        normalizePhone: normalizePhone,
        validate: validate
    };
})(window);
