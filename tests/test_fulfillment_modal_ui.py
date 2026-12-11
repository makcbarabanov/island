"""Static regression checks for the TZ009 fulfillment modal UX."""
from pathlib import Path


ROOT = Path(__file__).parents[1]
JS = (ROOT / "assets/ui/fulfillment.js").read_text(encoding="utf-8")
CSS = (ROOT / "assets/ui/fulfillment.css").read_text(encoding="utf-8")


def test_modal_uses_compact_two_button_helper_flow_without_decorative_header():
    assert 'data-help-self' in JS
    assert 'data-helped' in JS
    assert 'Сделал сам' in JS and 'Мне помогли' in JS
    assert 'tz009-mountains' not in JS
    assert 'data-picker' not in JS


def test_helper_picker_supports_search_multi_select_and_manual_people():
    assert 'Поиск по имени или фамилии' in JS
    assert 'data-helper' in JS
    assert 'Добавить человека вручную' in JS
    assert 'data-add-manual' in JS
    assert 'data-remove-manual' in JS
    assert 'manualHelpers' in JS
    assert 'helper_ids:state.helpers' in JS


def test_photo_slot_is_fixed_and_preserves_single_preview():
    assert 'tz009-photo-preview' in CSS
    assert 'width:var(--tz009-photo-size); height:var(--tz009-photo-size)' in CSS
    assert 'grid-template-rows:repeat(2,minmax(0,1fr))' in CSS
    assert 'data-photo-select' in JS and 'data-photo-remove' in JS
    assert 'photo_data:state.photoData||null' in JS


def test_close_control_is_red_without_circle_and_thanks_is_capped():
    assert 'background:transparent' in CSS
    assert 'border-radius:0' in CSS
    assert 'color:#c62828' in CSS
    assert 'maxlength="300"' in JS
    assert "slice(0,300)" in JS


def test_helper_picker_done_button_reserves_space_for_close_control():
    assert ".tz009-picker-top" in CSS
    assert "padding-right:38px" in CSS


def test_pending_publication_keeps_payload_photo_and_request_key_for_retry():
    assert "publication.status!=='published'&&publication.status!=='not_published'" in JS
    assert "state.pendingPayload=payload" in JS
    assert "var payload=state.pendingPayload||" in JS
    assert "Фото остаётся в этом окне" in JS
    assert "Повторить публикацию" in JS


def test_pending_close_uses_one_guard_for_buttons_and_programmatic_cancel():
    assert "function requestClose()" in JS
    assert "close(force)" not in JS
    assert "close(true)" not in JS
    assert "window.confirm" not in JS
    assert "'.tz009-close').onclick=requestClose" in JS
    assert "'[data-cancel]').onclick=requestClose" in JS
    assert "overlay.addEventListener('cancel'" in JS
    assert "if(state && (state.busy || state.pendingPayload))" in JS
    assert "Продолжить оформление" in JS
    assert "Закрыть без публикации" in JS


def test_fulfillment_fields_scroll_separately_from_status_and_actions():
    assert '<div class="tz009-fields">' in JS
    assert '<div class="tz009-footer"><label class="tz009-publish">' in JS
    assert ".tz009-fields { min-height:0; overflow-y:auto; }" in CSS
    assert ".tz009-footer { flex:0 0 auto; }" in CSS
    assert ".tz009-footer .tz009-error:not(:empty)" in CSS


def test_transient_server_errors_keep_pending_payload_but_final_errors_release_it():
    assert "r.status>=500||r.status===408||r.status===429" in JS
    assert "state.pendingPayload=null;state.pendingKind='';busy(false)" in JS
    assert "запрос уйдёт с тем же ключом" in JS


def test_diary_replaces_dom_only_after_a_successful_response():
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    body = html.split("async function loadStepDiary()", 1)[1].split("\n        function renderStepsList", 1)[0]
    assert "list.innerHTML = ''" not in body
    assert body.index("var data = await res.json();") < body.index("list.replaceChildren(nextList);")
    assert "Уже показанные записи сохранены" in body


def test_external_helpers_are_separate_from_private_thanks_without_json_encoding():
    core = (ROOT / "fulfillment_core.py").read_text(encoding="utf-8")
    main = (ROOT / "main.py").read_text(encoding="utf-8")
    migration = (ROOT / "_sql/mig_tz009_external_helpers.sql").read_text(encoding="utf-8")
    assert "external_helpers:state.manualHelpers" in JS
    assert "external_helpers" in core and "external_helpers" in main
    assert "private_thanks:state.thanks.trim().slice(0,300)" in JS
    assert "ADD COLUMN IF NOT EXISTS external_helpers text[]" in migration
    assert "JSON.stringify(value)" not in JS
