/* Approved TZ009 only; all persistence uses authenticated production API. */
(function () {
    'use strict';
    var state = null, residents = [], gender = 'all', search = '';
    var esc = escapeHtml;
    function dreamById(id) { return (currentUserDreamsCache || []).concat(buddyDreamsCache || []).find(function(d) { return Number(d.id) === Number(id); }); }
    function today() { return new Date().toLocaleDateString('sv-SE', {timeZone:'Europe/Moscow'}); }
    function statusLabel(d, code) { return code === 'done' ? 'Сбылась ×' + (Number(d.fulfillment_count) || 1) : ({planned:'В плане',in_progress:'В работе',failed:'Не сбылась'}[code] || 'В плане'); }
    var overlay = document.createElement('div');
    overlay.id='tz009-modal'; overlay.className='modal-overlay tz009-overlay hidden'; overlay.setAttribute('role','dialog'); overlay.setAttribute('aria-modal','true');
    document.body.appendChild(overlay);
    var closeWarning = document.createElement('div');
    closeWarning.className = 'modal-overlay tz009-close-warning hidden';
    closeWarning.innerHTML = '<div class="modal" role="dialog" aria-modal="true" aria-labelledby="tz009-close-title" aria-describedby="tz009-close-message">'
        + '<h3 id="tz009-close-title">Закрыть окно исполнения?</h3><p id="tz009-close-message"></p>'
        + '<div class="modal-actions"><button type="button" data-continue>Продолжить оформление</button>'
        + '<button type="button" class="secondary" data-discard>Закрыть без публикации</button></div></div>';
    document.body.appendChild(closeWarning);
    var continueButton = closeWarning.querySelector('[data-continue]');
    var discardButton = closeWarning.querySelector('[data-discard]');
    var closeFocus = null;

    function hideCloseWarning() {
        closeWarning.classList.add('hidden');
        overlay.inert = false;
        if (closeFocus && closeFocus.isConnected) closeFocus.focus({preventScroll:true});
        closeFocus = null;
    }
    function closeWindow() {
        if (!state || state.busy) return;
        islandCalClose();
        overlay.classList.add('hidden');
        state = null;
        overlay.replaceChildren();
    }
    function requestClose() {
        if (!state || state.busy || !closeWarning.classList.contains('hidden')) return;
        if (!state.pendingPayload) {
            closeWindow();
            return;
        }
        var message = 'Ответ сервера пока не получен. Исполнение и публикация могли сохраниться.';
        if (state.pendingKind === 'publication') {
            message = 'Исполнение уже сохранено. Публикация ещё не завершена.';
        } else if (state.fulfillmentSaved) {
            message = 'Исполнение уже сохранено. Результат повторной попытки публикации пока неизвестен.';
        }
        if (state.pendingPayload.photo_data) message += ' При закрытии выбранная фотография будет потеряна.';
        closeWarning.querySelector('#tz009-close-message').textContent = message;
        closeFocus = overlay.contains(document.activeElement) ? document.activeElement : overlay.querySelector('[data-confirm]');
        overlay.inert = true;
        closeWarning.classList.remove('hidden');
        continueButton.focus();
    }
    continueButton.onclick = hideCloseWarning;
    discardButton.onclick = function() {
        if (!state || state.busy || closeWarning.classList.contains('hidden')) return;
        closeFocus = null;
        hideCloseWarning();
        closeWindow();
        refreshAfterDreamChange();
    };
    closeWarning.addEventListener('click', function(event) {
        if (event.target === closeWarning) hideCloseWarning();
    });
    overlay.addEventListener('click', function(event) {
        if (event.target === overlay) requestClose();
    });
    overlay.addEventListener('cancel', function(event) {
        event.preventDefault();
        requestClose();
    });
    document.addEventListener('keydown', function(event) {
        if (!state) return;
        var warningOpen = !closeWarning.classList.contains('hidden');
        if (event.key === 'Escape') {
            event.preventDefault();
            event.stopImmediatePropagation();
            if (warningOpen) hideCloseWarning();
            else if (islandDateCalPop && !islandDateCalPop.classList.contains('hidden')) islandCalClose();
            else requestClose();
        } else if (event.key === 'Tab' && warningOpen) {
            event.preventDefault();
            (document.activeElement === continueButton ? discardButton : continueButton).focus();
        }
    }, true);
    function shell(content) {
        overlay.innerHTML='<div class="modal tz009-dialog"><button type="button" class="tz009-close" aria-label="Закрыть">×</button><div class="tz009-content">'+content+'</div></div>';
        overlay.querySelector('.tz009-close').onclick=requestClose;
        overlay.classList.remove('hidden');
    }
    function dreamHead() { var d=state.dream; return '<div class="tz009-dream"><img alt="" src="'+esc(d.image_url || '/assets/ui/showcase-dream-placeholder.png')+'"><span>'+esc(d.title || d.dream || 'Мечта')+'</span></div>'; }
    function saveDraft() {
        if(!state || state.mode!=='fulfilled') return;
        var publish=overlay.querySelector('[data-tz="publish"]'); if(publish)state.publish=publish.checked;
        var date=overlay.querySelector('#tz009-date'); if(date)state.date=uiDateToIso(date.value)||'';
        var thanks=overlay.querySelector('#tz009-thanks');if(thanks)state.thanks=thanks.value;
    }
    function photoMarkup() {
        var photo = state.photoData
            ? '<button type="button" class="tz009-photo-tile" data-photo-select aria-label="Заменить фото"><img class="tz009-photo-preview" alt="" src="'+esc(state.photoData)+'"></button>'
              +'<button type="button" class="tz009-photo-remove" data-photo-remove aria-label="Удалить фото">×</button>'
            : '<button type="button" class="tz009-photo-tile tz009-photo-add" data-photo-select>'
              +'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" aria-hidden="true"><path d="M3 7h4l2-3h6l2 3h4v13H3z"/><circle cx="12" cy="13" r="3.3"/></svg>'
              +'<span>Добавить фото</span></button>';
        return '<div class="tz009-photo-picker">'+photo
            +'<input id="tz009-photo-input" class="tz009-photo-input" type="file" tabindex="-1" accept="image/jpeg,image/png,image/webp"></div>';
    }
    function bindPhotoPicker() {
        var input=overlay.querySelector('#tz009-photo-input');
        if(!input) return;
        overlay.querySelector('[data-photo-select]').onclick = function() { input.click(); };
        input.onchange=function(){
            var file=input.files&&input.files[0];
            if(!file) return;
            var error=overlay.querySelector('.tz009-error');
            if(!['image/jpeg','image/png','image/webp'].includes(file.type)) { if(error)error.textContent='Разрешены только JPG, PNG и WEBP.'; input.value=''; return; }
            var draft = state;
            (async function() {
                try {
                    if (typeof window.prepareIslandPhotoUploadFile !== 'function') throw new Error('Не удалось подключить обработчик фотографий. Обновите страницу.');
                    var prepared = await window.prepareIslandPhotoUploadFile(file, 'fulfillment');
                    var dataUrl = await new Promise(function(resolve, reject) {
                        var reader = new FileReader();
                        reader.onload=function(){ resolve(String(reader.result || '')); };
                        reader.onerror=function(){ reject(new Error('Не удалось прочитать фотографию.')); };
                        reader.readAsDataURL(prepared);
                    });
                    if (state !== draft || draft.pendingPayload) return;
                    saveDraft();
                    draft.photoData=dataUrl; draft.photoName=prepared.name || file.name; form();
                } catch (e) {
                    if(error) error.textContent=(e && e.message) || 'Не удалось обработать фотографию.';
                    input.value='';
                }
            }());
        };
        var remove=overlay.querySelector('[data-photo-remove]');
        if(remove)remove.onclick=function(){saveDraft();state.photoData='';state.photoName='';form();};
    }
    function form() {
        if(state.mode==='failed') {
            shell('<h3><span class="tz-outcome-mark is-failed">×</span> Мечта не сбылась</h3>'+dreamHead()+'<p>Очень жаль. Бывает и так. В следующий раз обязательно может получиться лучше.</p><p>Мечта перейдёт в «Увы». Будущие запланированные шаги будут отменены</p><label for="tz009-comment">Хочешь что-то сказать об этом?</label><textarea id="tz009-comment" maxlength="500" placeholder="Напиши, что чувствуешь или что пошло не так…"></textarea><div class="tz009-error" role="status"></div><div class="tz009-actions"><button type="button" class="island-btn-muted" data-cancel>Отмена</button><button type="button" class="island-btn-primary" data-fail>Окей</button></div>');
            overlay.querySelector('[data-cancel]').onclick=requestClose;
            overlay.querySelector('[data-fail]').onclick=function(){submitFailure(true);};
            return;
        }
        var selected=state.helpers.map(function(id){var u=residents.find(function(x){return x.id===id;});return u? [u.name,u.surname].filter(Boolean).join(' '):'';}).filter(Boolean);
        var helped=state.helpers.length>0||state.manualHelpers.length>0||state.thanks.trim().length>0;
        var selectedText=selected.concat(state.manualHelpers.map(function(x){return x+' (вручную)';})).join(', ');
        shell('<div class="tz009-fields"><h3><span class="tz-outcome-mark">✓</span> Мечта сбылась!</h3>'+dreamHead()
          +'<div class="tz009-help-layout"><div class="tz009-help-title" id="tz009-help-title">Кто помог исполнить?</div>'
          +photoMarkup()
          +'<div class="tz009-help-buttons" role="group" aria-labelledby="tz009-help-title"><button type="button" class="tz009-help-button '+(state.self?'is-active':'')+'" aria-pressed="'+state.self+'" data-help-self>Сделал сам</button><button type="button" class="tz009-help-button '+(helped?'is-active':'')+'" aria-pressed="'+helped+'" data-helped>Мне помогли</button></div></div>'
          +(selectedText?'<div class="tz009-selected">'+esc(selectedText)+'</div>':'')
          +(helped?'<label for="tz009-thanks">Напиши своими словами, кому ты благодарен</label><textarea id="tz009-thanks" maxlength="300" placeholder="Например: спасибо семье и друзьям">'+esc(state.thanks)+'</textarea><div class="tz009-thanks-count">'+state.thanks.length+'/300</div>':'')
          +'<label class="tz009-date">Дата исполнения<input id="tz009-date" type="text" class="island-date-field" placeholder="дд.мм.гг" value="'+isoToUiDate(state.date)+'"></label></div>'
          +'<div class="tz009-footer"><label class="tz009-publish"><span class="tz009-publish-label">Постим?</span><span class="tz009-publish-hint">'+esc(state.publishHint)+'</span><input role="switch" type="checkbox" data-tz="publish" '+(state.publish?'checked':'')+(state.publishAvailable===false?' disabled':'')+'></label>'
          +'<div class="tz009-error" role="status"></div><div class="tz009-actions"><button type="button" class="island-btn-muted" data-cancel>Отмена</button><button type="button" class="island-btn-primary" data-confirm>Подтвердить</button></div></div>');
        overlay.querySelector('[data-cancel]').onclick=requestClose;
        overlay.querySelector('[data-confirm]').onclick=submitFulfillment;
        bindPhotoPicker();
        initIslandDateCalendar();
        overlay.querySelector('[data-help-self]').onclick=function(){saveDraft();state.self=!state.self;form();};
        overlay.querySelector('[data-helped]').onclick=function(){saveDraft();picker();};
        var thanks=overlay.querySelector('#tz009-thanks'); if(thanks)thanks.oninput=function(){state.thanks=thanks.value.slice(0,300);state.external=state.manualHelpers.length>0||state.thanks.trim().length>0;var c=overlay.querySelector('.tz009-thanks-count');if(c)c.textContent=state.thanks.length+'/300';};
    }
    async function picker() {
        var draft = state;
        if(!residents.length) {
            try { var r=await fetch(API_BASE_URL+'/users/list?exclude_user_id='+currentUser.id,{cache:'no-store'}); if(!r.ok)throw Error(); var data=await r.json();residents=Array.isArray(data)?data:(data.users||[]); }
            catch(e){if(state===draft&&!draft.pendingPayload){form();overlay.querySelector('.tz009-error').textContent='Не удалось загрузить жителей. Повтори выбор.';}return;}
        }
        if(state!==draft||draft.pendingPayload)return;
        var manual=state.manualHelpers.map(function(name,i){return '<span class="tz009-manual-chip">'+esc(name)+'<button type="button" data-remove-manual="'+i+'" aria-label="Удалить '+esc(name)+'">×</button></span>';}).join('');
        shell('<div class="tz009-picker-top"><h3>Кто тебе помог?</h3><button type="button" class="island-btn-outline" data-done>Готово</button></div><input class="tz009-search" aria-label="Поиск по имени или фамилии" placeholder="Поиск по имени и фамилии"><div class="tz009-genders"><button type="button" data-gender="all">Все</button><button type="button" data-gender="m">М</button><button type="button" data-gender="f">Ж</button></div><div class="tz009-selected-list">'+(manual||'')+'</div><div class="tz009-helper-list"></div><div class="tz009-manual-add"><label for="tz009-manual-person">Добавить человека вручную</label><div><input id="tz009-manual-person" maxlength="120" placeholder="Имя и фамилия"><button type="button" class="island-btn-muted" data-add-manual>Добавить</button></div></div>');
        overlay.querySelector('[data-done]').onclick=form;
        overlay.querySelector('.tz009-search').value=search;
        overlay.querySelector('.tz009-search').oninput=function(e){search=e.target.value;helperRows();};
        overlay.querySelectorAll('[data-gender]').forEach(function(b){b.onclick=function(){gender=b.dataset.gender;helperRows();};});
        overlay.querySelector('[data-add-manual]').onclick=function(){var input=overlay.querySelector('#tz009-manual-person'),name=(input.value||'').trim();if(!name)return;if(!state.manualHelpers.includes(name))state.manualHelpers.push(name);state.external=true;picker();};
        overlay.querySelectorAll('[data-remove-manual]').forEach(function(b){b.onclick=function(){state.manualHelpers.splice(Number(b.dataset.removeManual),1);state.external=state.manualHelpers.length>0||state.thanks.trim().length>0;picker();};});
        helperRows();
    }
    function helperRows() {
        overlay.querySelectorAll('[data-gender]').forEach(function(b){b.className=b.dataset.gender===gender?'island-btn-primary':'island-btn-muted';});
        var shown=residents.filter(function(u){var g=String(u.gender||'').toLowerCase();var match=gender==='all'||(gender==='m'?['m','male','м','мужской'].includes(g):['f','female','ж','женский'].includes(g));return u.id!==currentUser.id&&match&&([u.name,u.surname].join(' ').toLowerCase().includes(search.toLowerCase()));});
        overlay.querySelector('.tz009-helper-list').innerHTML=shown.map(function(u){return '<label class="tz009-choice"><input type="checkbox" data-helper="'+u.id+'" '+(state.helpers.includes(u.id)?'checked':'')+'>'+(u.avatar_path?'<img alt="" src="'+esc(buildMediaUrl(u.avatar_path,''))+'">':'<span aria-hidden="true">👤</span>')+'<span>'+esc([u.name,u.surname].filter(Boolean).join(' '))+'</span></label>';}).join('')||'<p>Жители не найдены</p>';
        overlay.querySelectorAll('[data-helper]').forEach(function(el){el.onchange=function(){var id=Number(el.dataset.helper);state.helpers=state.helpers.filter(function(x){return x!==id;});if(el.checked)state.helpers.push(id);};});
    }
    function busy(value) { if(!state)return;state.busy=value;overlay.querySelectorAll('button,input,textarea').forEach(function(el){el.disabled=value;}); }
    function waitForRetry(kind,message) {
        if(!state)return;
        state.pendingKind=kind;
        if(kind==='publication')state.fulfillmentSaved=true;
        busy(false);
        overlay.querySelectorAll('input,textarea,[data-help-self],[data-helped],[data-photo-select],[data-photo-remove]').forEach(function(el){el.disabled=true;});
        var confirmButton=overlay.querySelector('[data-confirm]');
        if(confirmButton)confirmButton.textContent=kind==='publication'?'Повторить публикацию':'Повторить';
        var error=overlay.querySelector('.tz009-error');
        if(error)error.textContent=message;
    }
    async function submitFulfillment() {
        if(!state||state.busy||!closeWarning.classList.contains('hidden'))return;saveDraft();
        var err=overlay.querySelector('.tz009-error');
        state.registered=state.helpers.length>0; state.external=state.manualHelpers.length>0||state.thanks.trim().length>0;
        if(!state.self&&!state.registered&&!state.external){err.textContent='Укажи, кто помог исполнить мечту.';return;}
        if(!state.date || state.date>today()){err.textContent='Проверь дату исполнения.';return;}
        var payload=state.pendingPayload||{request_key:state.key,fulfilled_on:state.date,helper_ids:state.helpers,external_helpers:state.manualHelpers,private_thanks:state.thanks.trim().slice(0,300),external_help:state.external,publish:state.publish,photo_data:state.photoData||null,repeat:!!state.repeat};
        state.pendingPayload=payload;if(err)err.textContent='';busy(true);
        try {
            var r=await fetch(API_BASE_URL+'/dreams/'+state.dream.id+'/fulfillments',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
            var data=await r.json();
            if(!r.ok){
                var detail=typeof data.detail==='string'?data.detail:'Не удалось сохранить исполнение';
                if(r.status>=500||r.status===408||r.status===429){waitForRetry('response','Сервис временно недоступен. Фото и данные остаются в этом окне. Нажми «Повторить» — дубля не будет.');return;}
                if(state.fulfillmentSaved){waitForRetry('response',detail+' Исполнение сохранено. Фото остаётся в этом окне.');return;}
                state.pendingPayload=null;state.pendingKind='';busy(false);err=overlay.querySelector('.tz009-error');if(err)err.textContent=detail;return;
            }
            var publication=data&&data.publication?data.publication:{};
            if(publication.status!=='published'&&publication.status!=='not_published'){
                if(publication.status==='pending')waitForRetry('publication','Исполнение сохранено, но публикация пока не создана. Фото остаётся в этом окне. Нажми «Повторить публикацию» — дубля исполнения не будет.');
                else waitForRetry('response','Ответ сервера неполный. Фото и данные остаются в этом окне. Нажми «Повторить» — дубля не будет.');
                return;
            }
            state.pendingPayload=null;busy(false);requestClose();closeEditDreamModal();await refreshAfterDreamChange();
            var message='Мечта сбылась! Исполнение сохранено.';
            if(publication.status==='published')message='Мечта сбылась! Пост опубликован.';
            else if(publication.reason==='limit')message='Мечта сбылась! Сегодняшний лимит праздничных постов исчерпан.';
            else if(publication.reason==='dream_day_limit')message='Исполнение сохранено. Праздничный пост этой мечты сегодня уже есть.';
            else if(publication.reason==='private')message='Исполнение сохранено. Закрытая мечта не опубликована.';
            else if(publication.reason==='not_launched')message='Исполнение сохранено. Публикация пока недоступна.';
            showToast(message);
        } catch(e){if(!state)return;waitForRetry('response','Не удалось получить ответ. Фото и данные остаются в этом окне. Нажми «Повторить» — запрос уйдёт с тем же ключом и не создаст дубль.');}
    }
    async function submitFailure(cancelFuture) {
        if(state.busy)return;
        var data={comment:overlay.querySelector('#tz009-comment').value,cancel_future:cancelFuture};busy(true);
        try {var r=await fetch(API_BASE_URL+'/dreams/'+state.dream.id+'/failure',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});var answer=await r.json();if(!r.ok)throw Error(answer.detail||'Не удалось сохранить');busy(false);requestClose();closeEditDreamModal();await refreshAfterDreamChange();showToast('Мечта перенесена в «Увы».');}
        catch(e){if(!state)return;busy(false);overlay.querySelector('.tz009-error').textContent=e.message;}
    }
    function open(id,mode,repeat) {
        if(state && (state.busy || state.pendingPayload)) {
            requestClose();
            return;
        }
        var d=dreamById(id);
        if(!d)return;
        var draft={dream:d,mode:mode,repeat:mode==='fulfilled'&&repeat===true,key:crypto.randomUUID(),helpers:[],manualHelpers:[],self:true,registered:false,external:false,thanks:'',photoData:'',photoName:'',date:today(),publish:true,publishAvailable:true,publishHint:'',busy:false,pendingPayload:null,pendingKind:'',fulfillmentSaved:false};
        state=draft;
        form();
        if(mode!=='fulfilled')return;
        fetch(API_BASE_URL+'/dreams/'+id+'/fulfillment-publication-availability',{cache:'no-store'}).then(function(r){return r.ok?r.json():null;}).then(function(a){
            if(state!==draft||!a||state.pendingPayload)return;
            state.publishAvailable=a.available!==false;
            state.publishHint=a.hint||'';
            var publish=overlay.querySelector('[data-tz="publish"]');
            if(!state.publishAvailable)state.publish=false;
            if(!publish)return;
            if(!state.publishAvailable)publish.checked=false;
            publish.disabled=!state.publishAvailable;
            overlay.querySelector('.tz009-publish-hint').textContent=state.publishHint;
        }).catch(function(){});
    }
    var oldEditor=submitEditDream;
    submitEditDream=async function() {
        var id=Number(document.getElementById('edit-dream-id').value);
        var d=dreamById(id),select=document.getElementById('edit-dream-status');
        var target=getStatusList().find(function(x){return x.id===Number(select.value);});
        if(d&&target&&['done','failed'].includes(target.code)&&Number(select.value)!==Number(d.status_id)) {
            var mode=target.code==='done'?'fulfilled':'failed';
            select.value=d.status_id;
            await oldEditor();
            if(document.getElementById('modal-edit-dream').classList.contains('hidden'))open(id,mode,mode==='fulfilled'&&Number(d&&d.fulfillment_count)>0);
            return;
        }
        return oldEditor();
    };
    getStatusOptionsHtml=function(statusId,creation) {
        var id=Number((document.getElementById('edit-dream-id')||{}).value),d=dreamById(id)||{};
        return getStatusList().filter(function(o){
            if(creation)return ['planned','in_progress'].includes(o.code);
            return !((Number(statusId)===3||d.status_id===3||d.fulfillment_count>0)&&o.code==='failed');
        }).map(function(o){
            var label=o.code==='done'?'Сбылась':statusLabel(d,o.code);
            return '<option value="'+o.id+'"'+(o.id===statusId?' selected':'')+'>'+esc(label)+'</option>';
        }).join('');
    };
    var originalSave=saveDreamStatus;
    saveDreamStatus=async function(id,statusId,confirmIncomplete) {var target=getStatusList().find(function(x){return x.id===Number(statusId);});if(target&&['done','failed'].includes(target.code)){var selected=dreamById(id)||{};open(id,target.code==='done'?'fulfilled':'failed',target.code==='done'&&Number(selected.fulfillment_count)>0);return;}return originalSave(id,statusId,confirmIncomplete);};
    openAcceptCompletionModal=function(id){open(id,'fulfilled');};
    buildStatusPickerHtml=function(id,statusId) {var d=dreamById(id)||{},list=getStatusList();var current=list.find(function(x){return x.id===statusId;})||list[0];var completed=Number(d.fulfillment_count)>0||current.code==='done';var options=(completed?list.filter(function(o){return o.code==='done';}):list.filter(function(o){return o.code!=='failed'||!completed;})).map(function(o){var label=completed?'Ещё раз':(o.code==='done'?'Сбылась':statusLabel(d,o.code));return '<button type="button" class="status-picker-option" data-status-id="'+o.id+'">'+esc(label)+'</button>';}).join('');return '<div class="status-picker tz-status" data-dream-id="'+id+'"><button type="button" class="status-picker-current" data-code="'+current.code+'" aria-label="Изменить статус мечты">'+esc(statusLabel(d,current.code))+' <span aria-hidden="true">⌄</span></button><div class="status-picker-dropdown">'+options+'</div></div>';};
    document.addEventListener('click',function(e){var picker=e.target.closest('.tz-status');if(!picker)return;e.preventDefault();e.stopImmediatePropagation();var option=e.target.closest('[data-status-id]');if(option){picker.querySelector('.status-picker-dropdown').classList.remove('open');saveDreamStatus(Number(picker.dataset.dreamId),Number(option.dataset.statusId));}else if(e.target.closest('.status-picker-current'))picker.querySelector('.status-picker-dropdown').classList.toggle('open');},true);
    var originalList=renderDreamsMobileList;
    renderDreamsMobileList=function(dreams,block){originalList(dreams,block);var host=document.getElementById(block==='buddy'?'buddy-mobile-list':'dreams-mobile-list');if(!host)return;dreams.forEach(function(d){if(d.library_reading)return;var card=host.querySelector('[data-dream-id="'+d.id+'"]');var grid=card&&card.querySelector('.dream-list-grid');if(!grid)return;var price=grid.querySelector('.dream-list-price');if(!price){price=document.createElement('div');price.className='dream-list-price';grid.appendChild(price);}price.textContent=formatShowcasePrice(d.price)||'—';grid.insertAdjacentHTML('beforeend',buildStatusPickerHtml(d.id,d.status_id));});if(!dreams.length&&dreamsFilter==='failed')host.textContent='Это место для несбывшихся мечт, надеюсь ты заглянул сюда последний раз)';};
    var filter=document.getElementById('dreams-filter');
    filter.classList.add('has-counts');
    var failureButton=filter.querySelector('[data-filter="failed"]');
    if (failureButton) failureButton.classList.add('tz-failed-filter');
    var helpedButton=filter.querySelector('[data-filter="helped"]');
    var originalRefreshDreamsDisplay=refreshDreamsDisplay;
    async function loadHelpedDreams() {
        var helpedBlock=document.getElementById('helped-block'), list=document.getElementById('helped-list'), empty=document.getElementById('helped-empty'), error=document.getElementById('helped-error'), heading=document.getElementById('helped-heading');
        if(!helpedBlock||!list)return;
        list.innerHTML=''; empty.classList.add('hidden'); error.classList.add('hidden'); heading.textContent='Ты уже осуществил 0 мечт';
        try {
            var r=await fetch(API_BASE_URL+'/dreams/helped',{cache:'no-store'}); var data=await r.json(); if(!r.ok)throw Error(data.detail||'Не удалось загрузить список помощи');
            var items=Array.isArray(data.items)?data.items:[], total=Number(data.count)||0; heading.textContent='Ты уже осуществил '+total+' '+dreamCountWord(total);
            if(helpedButton){var badge=helpedButton.querySelector('.filter-count');if(!badge){badge=document.createElement('small');badge.className='filter-count';helpedButton.appendChild(badge);}badge.textContent=String(total);}
            if(!items.length){heading.textContent='Всё впереди!';empty.textContent='Однажды благодаря тебе чья-то мечта станет реальностью.';empty.classList.remove('hidden');return;}
            list.innerHTML=items.map(function(x){
                var image=x.image_url?(String(x.image_url).indexOf('http')===0?x.image_url:API_BASE_URL+x.image_url):('/assets/ui/showcase-dream-placeholder.png');
                var date=x.fulfilled_on?demoDateLabel(x.fulfilled_on):'Дата не указана';
                return '<article class="helped-card"><img class="helped-card-photo" alt="" src="'+esc(image)+'"><div><h3 class="helped-card-title">'+esc(x.title||'Мечта')+'</h3><p class="helped-card-meta">'+esc(x.owner_name||'Житель Острова')+' · '+esc(date)+'</p><p class="helped-card-note">Помог исполнить эту мечту</p></div></article>';
            }).join('');
        } catch(e) { error.textContent=e.message||'Не удалось загрузить список помощи'; error.classList.remove('hidden'); }
    }
    function showHelpedSection(){
        document.getElementById('dreams-block').classList.add('helped-mode');
        document.getElementById('dreams-table').classList.add('hidden'); document.getElementById('dreams-empty').classList.add('hidden'); document.getElementById('dreams-error').classList.add('hidden');
        document.getElementById('dreams-mobile-swipe').classList.add('hidden'); document.getElementById('dreams-mobile-list').classList.add('hidden'); document.getElementById('helped-block').classList.remove('hidden');
        loadHelpedDreams();
    }
    function hideHelpedSection(){var db=document.getElementById('dreams-block');if(db)db.classList.remove('helped-mode');var b=document.getElementById('helped-block');if(b)b.classList.add('hidden');}
    if(helpedButton) helpedButton.onclick=function(){dreamsFilter='helped';applyDreamsFilterUI();};
    if(failureButton) failureButton.onclick=function(){hideHelpedSection();dreamsFilter='failed';applyDreamsFilterUI();originalRefreshDreamsDisplay();};
    var previousFilter=filterDreamsByFilter;
    var previousNav=updateCabinetNavActive;
    updateCabinetNavActive=function(section) {
        previousNav(section);
        document.getElementById('dreams-title-row').classList.toggle('cabinet-submenu',['dreams','buddy','steps','diary','reports'].includes(section));
        document.getElementById('app-section-title').style.display=['dreams','steps'].includes(section)?'none':'';
        var heading=document.getElementById('tz009-filter-title');
        if(heading)heading.classList.toggle('hidden',section!=='dreams'||dreamsFilter!=='failed');
    };
    filterDreamsByFilter=function(dreams){var visible=(dreams||[]).filter(function(d){return !dreamIsArchived(d)&&!isHiddenSystemDream(d);});filter.querySelectorAll('[data-filter]').forEach(function(button){var key=button.dataset.filter;var rows=key==='archive'?(dreams||[]).filter(dreamIsArchived):key==='all'?visible:key==='helped'?[]:visible.filter(function(d){return (d.status||(d.status_obj||{}).code)===key;});var count=button.querySelector('.filter-count');if(!count){count=document.createElement('small');count.className='filter-count';button.appendChild(count);}if(key!=='helped')count.textContent=rows.length;});var title=document.getElementById('tz009-filter-title');if(!title){title=document.createElement('p');title.id='tz009-filter-title';document.getElementById('dreams-block').prepend(title);}title.textContent=dreamsFilter==='failed'?'Мечты, которые не сбылись':'';title.classList.toggle('hidden',dreamsFilter!=='failed');requestAnimationFrame(updateStickySpacer);if(dreamsFilter==='helped')return [];return dreamsFilter==='failed'?visible.filter(function(d){return d.status==='failed';}):previousFilter(dreams);};
    var previousRefreshDreamsDisplay=refreshDreamsDisplay;
    refreshDreamsDisplay=function(){if(dreamsFilter==='helped'){showHelpedSection();return;}hideHelpedSection();return previousRefreshDreamsDisplay.apply(this,arguments);};
    var oldSwitchMenu=switchMenu;
    switchMenu=function(section){hideHelpedSection();return oldSwitchMenu(section);};
    dreamsViewMode='list';
    // Карточки, включая праздничный шаблон, рисует общий feed-cards.js.

    // Публичная лента рисуется один раз, уже после установки праздничного шаблона.
    if (typeof window.bootPublicIsland === 'function') window.bootPublicIsland();
    else if (typeof isPublicIsland === 'function' && isPublicIsland() && typeof initPublicIsland === 'function') {
        initPublicIsland();
    }
})();
