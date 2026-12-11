/* Approved TZ009 only; all persistence uses authenticated production API. */
(function () {
    'use strict';
    var state = null, residents = [], gender = 'all', search = '';
    var esc = escapeHtml;
    function dreamById(id) { return (currentUserDreamsCache || []).concat(buddyDreamsCache || []).find(function(d) { return Number(d.id) === Number(id); }); }
    function today() { return new Date().toLocaleDateString('sv-SE', {timeZone:'Europe/Moscow'}); }
    function statusLabel(d, code) { return code === 'done' ? 'Сбылась ×' + (Number(d.fulfillment_count) || 1) : ({planned:'В плане',in_progress:'В работе',failed:'Не сбылась'}[code] || 'В плане'); }
    function close() { if (state && state.busy) return; islandCalClose(); overlay.classList.add('hidden'); state = null; }
    var overlay = document.createElement('div');
    overlay.id='tz009-modal'; overlay.className='modal-overlay tz009-overlay hidden'; overlay.setAttribute('role','dialog'); overlay.setAttribute('aria-modal','true');
    document.body.appendChild(overlay);
    overlay.addEventListener('click',function(e) { if(e.target===overlay) close(); });
    document.addEventListener('keydown',function(e) { if(e.key==='Escape' && state) { e.stopPropagation(); close(); } });
    function shell(content) {
        overlay.innerHTML='<div class="modal tz009-dialog"><button type="button" class="tz009-close" aria-label="Закрыть">×</button><div class="tz009-content">'+content+'</div></div>';
        overlay.querySelector('.tz009-close').onclick=close;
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
        if (!state.photoData) {
            return '<div class="tz009-photo-picker"><label class="tz009-photo-add" for="tz009-photo-input"><span class="tz009-photo-clip" aria-hidden="true">📎</span><span>Добавить фото</span></label><input id="tz009-photo-input" class="tz009-photo-input" type="file" accept="image/jpeg,image/png,image/webp"></div>';
        }
        return '<div class="tz009-photo-picker tz009-photo-preview-wrap"><img class="tz009-photo-preview" alt="Предпросмотр фото исполнения" src="'+esc(state.photoData)+'"><div class="tz009-photo-actions"><label class="tz009-photo-replace" for="tz009-photo-input">Заменить фото</label><button type="button" class="tz009-photo-remove" data-photo-remove>Удалить</button></div><input id="tz009-photo-input" class="tz009-photo-input" type="file" accept="image/jpeg,image/png,image/webp"></div>';
    }
    function bindPhotoPicker() {
        var input=overlay.querySelector('#tz009-photo-input');
        if(!input) return;
        input.onchange=function(){
            var file=input.files&&input.files[0];
            if(!file) return;
            var error=overlay.querySelector('.tz009-error');
            if(!['image/jpeg','image/png','image/webp'].includes(file.type)) { if(error)error.textContent='Разрешены только JPG, PNG и WEBP.'; input.value=''; return; }
            if(file.size>8*1024*1024) { if(error)error.textContent='Фото должно быть не больше 8 МБ.'; input.value=''; return; }
            var reader=new FileReader();
            reader.onload=function(){ state.photoData=String(reader.result||''); state.photoName=file.name; form(); };
            reader.onerror=function(){ if(error)error.textContent='Не удалось прочитать фото.'; };
            reader.readAsDataURL(file);
        };
        var remove=overlay.querySelector('[data-photo-remove]');
        if(remove)remove.onclick=function(){state.photoData='';state.photoName='';form();};
    }
    function form() {
        if(state.mode==='failed') {
            shell('<h3><span class="tz-outcome-mark is-failed">×</span> Мечта не сбылась</h3>'+dreamHead()+'<p>Очень жаль. Бывает и так. В следующий раз обязательно может получиться лучше.</p><p>Мечта перейдёт в «Увы». Будущие запланированные шаги будут отменены</p><label for="tz009-comment">Хочешь что-то сказать об этом?</label><textarea id="tz009-comment" maxlength="500" placeholder="Напиши, что чувствуешь или что пошло не так…"></textarea><div class="tz009-error" role="status"></div><div class="tz009-actions"><button type="button" class="island-btn-muted" data-cancel>Отмена</button><button type="button" class="island-btn-primary" data-fail>Окей</button></div>');
            overlay.querySelector('[data-cancel]').onclick=close;
            overlay.querySelector('[data-fail]').onclick=function(){submitFailure(true);};
            return;
        }
        var selected=state.helpers.map(function(id){var u=residents.find(function(x){return x.id===id;});return u? [u.name,u.surname].filter(Boolean).join(' '):'';}).filter(Boolean);
        var helped=state.helpers.length>0||state.manualHelpers.length>0||state.thanks.trim().length>0;
        var selectedText=selected.concat(state.manualHelpers.map(function(x){return x+' (вручную)';})).join(', ');
        shell('<h3><span class="tz-outcome-mark">✓</span> Мечта сбылась!</h3>'+dreamHead()+'<div class="tz009-help-title">Кто помог исполнить?</div>'
          +'<div class="tz009-help-buttons"><button type="button" class="tz009-help-button '+(state.self?'is-active':'')+'" data-help-self>Сделал сам</button><button type="button" class="tz009-help-button '+(helped?'is-active':'')+'" data-helped>Мне помогли</button></div>'
          +(selectedText?'<div class="tz009-selected">'+esc(selectedText)+'</div>':'')
          +(helped?'<label for="tz009-thanks">Напиши своими словами, кому ты благодарен</label><textarea id="tz009-thanks" maxlength="300" placeholder="Например: спасибо семье и друзьям">'+esc(state.thanks)+'</textarea><div class="tz009-thanks-count">'+state.thanks.length+'/300</div>':'')
          +photoMarkup()
          +'<label class="tz009-date">Дата исполнения<input id="tz009-date" type="text" class="island-date-field" placeholder="дд.мм.гг" value="'+isoToUiDate(state.date)+'"></label>'
          +'<label class="tz009-publish"><span class="tz009-publish-label">Постим?</span>'+(state.publishHint?'<span class="tz009-publish-hint">'+esc(state.publishHint)+'</span>':'')+'<input role="switch" type="checkbox" data-tz="publish" '+(state.publish?'checked':'')+(state.publishAvailable===false?' disabled':'')+'></label>'
          +'<div class="tz009-error" role="status"></div><div class="tz009-actions"><button type="button" class="island-btn-muted" data-cancel>Отмена</button><button type="button" class="island-btn-primary" data-confirm>Подтвердить</button></div>');
        overlay.querySelector('[data-cancel]').onclick=close;
        overlay.querySelector('[data-confirm]').onclick=submitFulfillment;
        bindPhotoPicker();
        initIslandDateCalendar();
        overlay.querySelector('[data-help-self]').onclick=function(){saveDraft();state.self=!state.self;form();};
        overlay.querySelector('[data-helped]').onclick=function(){saveDraft();picker();};
        var thanks=overlay.querySelector('#tz009-thanks'); if(thanks)thanks.oninput=function(){state.thanks=thanks.value.slice(0,300);state.external=state.manualHelpers.length>0||state.thanks.trim().length>0;var c=overlay.querySelector('.tz009-thanks-count');if(c)c.textContent=state.thanks.length+'/300';};
    }
    async function picker() {
        if(!residents.length) {
            try { var r=await fetch(API_BASE_URL+'/users/list?exclude_user_id='+currentUser.id,{cache:'no-store'}); if(!r.ok)throw Error(); var data=await r.json();residents=Array.isArray(data)?data:(data.users||[]); }
            catch(e){form();overlay.querySelector('.tz009-error').textContent='Не удалось загрузить жителей. Повтори выбор.';return;}
        }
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
    async function submitFulfillment() {
        if(state.busy)return;saveDraft();
        var err=overlay.querySelector('.tz009-error');
        state.registered=state.helpers.length>0; state.external=state.manualHelpers.length>0||state.thanks.trim().length>0;
        if(!state.self&&!state.registered&&!state.external){err.textContent='Укажи, кто помог исполнить мечту.';return;}
        if(!state.date || state.date>today()){err.textContent='Проверь дату исполнения.';return;}
        var manualThanks=state.manualHelpers.length?'Помогли: '+state.manualHelpers.join(', '):'';
        var allThanks=[manualThanks,state.thanks.trim()].filter(Boolean).join('\n').slice(0,300);
        var payload=state.pendingPayload||{request_key:state.key,fulfilled_on:state.date,helper_ids:state.helpers,private_thanks:allThanks,external_help:state.external,publish:state.publish,photo_data:state.photoData||null};
        state.pendingPayload=payload;busy(true);
        try {
            var r=await fetch(API_BASE_URL+'/dreams/'+state.dream.id+'/fulfillments',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
            var data=await r.json();if(!r.ok){state.pendingPayload=null;throw Error(typeof data.detail==='string'?data.detail:'Не удалось сохранить исполнение');}
            busy(false);close();closeEditDreamModal();await refreshAfterDreamChange();
            showToast(data.publication.status==='published'?'Мечта сбылась! Пост опубликован.':data.publication.reason==='limit'?'Мечта сбылась! Сегодняшний лимит праздничных постов исчерпан.':'Мечта сбылась! Исполнение сохранено.');
        } catch(e){if(!state){showToast('Исполнение сохранено. Обнови список мечт.');return;}busy(false);err.textContent=state.pendingPayload?'Ответ не получен. Повтори подтверждение — дубля не будет.':e.message;}
    }
    async function submitFailure(cancelFuture) {
        if(state.busy)return;
        var data={comment:overlay.querySelector('#tz009-comment').value,cancel_future:cancelFuture};busy(true);
        try {var r=await fetch(API_BASE_URL+'/dreams/'+state.dream.id+'/failure',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});var answer=await r.json();if(!r.ok)throw Error(answer.detail||'Не удалось сохранить');busy(false);close();closeEditDreamModal();await refreshAfterDreamChange();showToast('Мечта перенесена в «Увы».');}
        catch(e){if(!state)return;busy(false);overlay.querySelector('.tz009-error').textContent=e.message;}
    }
    function open(id,mode) { var d=dreamById(id);if(!d)return;state={dream:d,mode:mode,key:crypto.randomUUID(),helpers:[],manualHelpers:[],self:true,registered:false,external:false,thanks:'',photoData:'',photoName:'',date:today(),publish:true,publishAvailable:true,publishHint:'',busy:false};form();fetch(API_BASE_URL+'/dreams/'+id+'/fulfillment-publication-availability',{cache:'no-store'}).then(function(r){return r.ok?r.json():null;}).then(function(a){if(!state||state.dream.id!==id||!a)return;state.publishAvailable=a.available!==false;state.publishHint=a.hint||'';if(!state.publishAvailable)state.publish=false;form();}).catch(function(){}); }
    var oldEditor=submitEditDream;
    submitEditDream=async function() {
        var id=Number(document.getElementById('edit-dream-id').value);
        var d=dreamById(id),select=document.getElementById('edit-dream-status');
        var target=getStatusList().find(function(x){return x.id===Number(select.value);});
        if(d&&target&&['done','failed'].includes(target.code)&&Number(select.value)!==Number(d.status_id)) {
            var mode=target.code==='done'?'fulfilled':'failed';
            select.value=d.status_id;
            await oldEditor();
            if(document.getElementById('modal-edit-dream').classList.contains('hidden'))open(id,mode);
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
    saveDreamStatus=async function(id,statusId,confirmIncomplete) {var target=getStatusList().find(function(x){return x.id===Number(statusId);});if(target&&['done','failed'].includes(target.code)){open(id,target.code==='done'?'fulfilled':'failed');return;}return originalSave(id,statusId,confirmIncomplete);};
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
        document.getElementById('dreams-title-row').classList.toggle('cabinet-submenu',['dreams','steps','diary','reports'].includes(section));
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
    var oldAuthor=feedAuthorHtml;
    feedAuthorHtml=function(post,demo){var html=oldAuthor(post,demo);if(post.type==='fulfillment')return html.replace(/<div class="feed-kind">[\s\S]*?<\/div>/,'<div class="feed-kind">'+esc(demoDateLabel(post.payload.fulfilled_on))+'</div>');var h=post.payload&&post.payload.help_snapshot;if(post.type==='day'&&h){var word=dreamCountWord(h.dreams);if(word==='мечта')word='мечту';var phrase='Помог исполнить '+h.dreams+' '+word+' '+h.residents+' '+({1:'жителю'}[h.residents%10]&&h.residents%100!==11?'жителю':'жителям');html=html.replace('class="feed-author"','class="feed-author tz-help-header"').replace('</div></div>','</div><div class="tz-help-badge">'+demoIcon('heart-handshake')+esc(phrase)+'</div></div>');}return html;};
    var oldCards=renderFeedCards;
    renderFeedCards=function(posts,demo){return (posts||[]).map(function(post){if(post.type!=='fulfillment')return oldCards([post],demo);var p=post.payload||{},reactions=feedReactionHtml(post);var helpers=(p.helpers||[]).map(function(h){return '<span class="tz-celebration-helper">'+(h.avatar_path?'<img alt="" src="'+esc(buildMediaUrl(h.avatar_path,''))+'">':'')+esc(h.name)+'</span>';}).join('');return '<article class="feed-post tz-celebration">'+feedAuthorHtml(post,demo)+'<div class="tz-celebration-content"><h3 class="tz-celebration-banner"><span>🎉 Мечта сбылась!</span></h3><h4 class="tz-celebration-title">'+esc(p.title)+' ✅</h4><img class="tz-celebration-photo" alt="" src="'+esc(p.image||'/assets/ui/showcase-dream-placeholder.png')+'">'+(helpers?'<div class="tz-celebration-helpers"><b>Помогли исполнить мечту:</b><div>'+helpers+'</div></div>':'')+'<p class="tz-celebration-slogan">'+demoIcon('heart-handshake')+'Мечты реальнее вместе!</p></div><div class="'+reactions.className+'">'+reactions.html.replace('Верю в тебя','Верю').replace('Я с тобой','С тобой')+'</div></article>';}).join('');};
    var oldPhoto=demoPhoto;demoPhoto=function(d){return d&&d.photo_url?API_BASE_URL+d.photo_url:oldPhoto(d);};
    var oldCollective=renderCollectiveCard;
    renderCollectiveCard=function(post,demo){var html=oldCollective(post,demo),n=post.payload.collective.fulfilled_dreams;if(Number.isInteger(n)&&n>0){var word=dreamCountWord(n);var verb=word==='мечта'?'исполнилась':word==='мечты'?'исполнились':'исполнилось';html=html.replace('</h3>','</h3><p class="feed-collective-count">Сегодня '+verb+' '+n+' '+word+'</p>');}return html;};

    // The public route starts its first fetch before this extension script is loaded.
    // Re-render it once the TZ009 renderer is installed, otherwise a fulfillment
    // post is painted by the legacy daily-report renderer on a direct shared URL.
    if (typeof isPublicIsland === 'function' && isPublicIsland() && typeof initPublicIsland === 'function') {
        initPublicIsland();
    }
})();
