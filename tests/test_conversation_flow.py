from fastapi.testclient import TestClient

from app import config, engine, rules, tz_builder
from app.llm import HeuristicExtractor
from app.main import app
from app.schemas import Extraction, PageOp, TZState


EXTRACTOR = HeuristicExtractor()


def reply(state, text):
    return engine.process_turn(state, text, EXTRACTOR)


def ecommerce():
    state = TZState()
    engine.start(state)
    for answer in ("Onlayn mağaza istəyirəm", "Atlas", "Tikinti materiallarının satışı", "Hər ikisi", "Yeni sayt (sıfırdan)"):
        reply(state, answer)
    assert state.pending_slot == "structure"
    return state


def test_homepage_description_does_not_open_a_custom_feature():
    state = ecommerce()
    page_names = [page.name for page in state.structure.pages]
    reply(state, "Xəbər bülleteni abunəliyi əlavə et")
    assert rules.has_module(state, "newsletter")
    assert [p.name for p in state.structure.pages] == page_names
    reply(state, "Struktur uyğundur")
    home, catalog_page = state.structure.pages[:2]

    text = "\n".join([
        "1. Header: Loqo, axtarış, səbət, seçilmişlər.",
        "2. Ana banner: Mövsümi kampaniyalar və əsas kolleksiyalar.",
        "3. Təkliflər: Qapıda ödəniş, çatdırılma və geri qaytarma şərtləri.",
        "4. Məhsul vitrinləri: Populyar məhsullar və müştəri rəyləri.",
    ]) * 12
    assert 2000 < len(text) <= config.MAX_MESSAGE_CHARS
    response = reply(state, text)
    assert home.content == text
    assert state.structure_confirmed and not state.custom_items
    assert state.pending_slot == f"page:{catalog_page.id}"
    assert catalog_page.name in response.reply
    assert "Bu funksiyadan kimlər" not in response.reply

    again = reply(state, text)
    assert "artıq" in again.reply and home.name in again.reply
    assert catalog_page.content == "" and catalog_page.content_status == "pending"


def test_multiple_named_page_answers_advance_past_each_answer() -> None:
    state = ecommerce()
    reply(state, "Struktur uyğundur")
    first, second, third = state.structure.pages[:3]
    response = reply(state, f"{first.name}: Kampaniya banneri\n{second.name}: Qiymət və brend filtrləri")
    assert first.content == "Kampaniya banneri"
    assert second.content == "Qiymət və brend filtrləri"
    assert state.pending_slot == f"page:{third.id}"
    assert third.name in response.reply


def test_custom_details_dont_create_bank_feature_or_overwrite_site_purpose():
    state = ecommerce()
    reply(state, "Struktur uyğundur")
    page = rules.find_page_by_id(state, state.pending_slot.partition(":")[2])
    reply(state, "Əsas banner və məhsul vitrinləri")
    feature = rules.add_custom(state, "Xüsusi sifariş forması")
    state.pending_slot = rules.next_slot(state)
    assert state.pending_slot == f"custom:{feature.id}:details"
    saved = rules.get(state, "purpose")
    value = "Müştərilər sifarişi yekunlaşdırır. Bank inteqrasiyası ilə ödəniş edirlər."
    result = reply(state, value)
    assert feature.answers["details"] == value
    assert rules.get(state, "purpose") == saved
    assert state.structure_confirmed and len(state.custom_items) == 1
    assert page.content == "Əsas banner və məhsul vitrinləri"
    assert state.pending_slot.startswith("page:") and result.show_tree is False
    assert any("Bank inteqrasiyası" in item for item in tz_builder.build_tz(state)["clarifications"])


def test_scoped_answer_ignores_unrelated_model_extraction():
    state = ecommerce()
    reply(state, "Struktur uyğundur")
    old_purpose = rules.get(state, "purpose")
    home = state.structure.pages[0]
    ext = Extraction(
        fields={"purpose": "ödənişi həyata keçirmək"},
        corrections={"purpose": "Bank"},
        page_ops=[PageOp(op="remove", name=home.name)],
    )
    assert engine.apply_extraction(state, state.pending_slot, "Banner və məhsullar", ext)
    assert state.structure_confirmed and home.content == "Banner və məhsullar"
    assert rules.get(state, "purpose") == old_purpose


def test_existing_session_recovers_page_description_from_legacy_custom_reply():
    state = ecommerce()
    reply(state, "Struktur uyğundur")
    first, second = state.structure.pages[:2]
    duplicate = rules.add_custom(state, first.name + " məzmunu", page=first.name)
    duplicate.answers["data_input"] = "Başlıq, kampaniya banneri, seçilmiş məhsullar və çatdırılma məlumatı."
    legacy_payload = state.model_dump()
    saved = TZState.model_validate(legacy_payload)
    output = reply(saved, "Məzmunu əvvəl göndərmişdim")
    assert saved.structure.pages[0].content == duplicate.answers["data_input"]
    assert saved.structure.pages[0].content_status == "answered"
    assert saved.structure_confirmed and not saved.custom_items
    assert saved.pending_slot == f"page:{second.id}" and second.name in output.reply


def test_api_and_summary_editor_keep_a_long_homepage_answer():
    content = "Ana banner və satışda olan məhsul siyahıları.\n" * 48
    with TestClient(app) as client:
        r = client.post("/sessions", json={"language": "az", "consent": True})
        path = f"/sessions/{r.json()['session_id']}"
        for answer in ("Onlayn mağaza istəyirəm", "Atlas", "Tikinti materialları", "Hər ikisi",
                       "Yeni sayt (sıfırdan)", "Struktur uyğundur", content):
            r = client.post(path + "/messages", json={"text": answer})
            assert r.status_code == 200
        page = client.get(path + "/summary").json()["page_tree"][0]
        assert page["content"] == content.strip()
        edited = content.strip() + "\nMüştəri rəyləri"
        r = client.post(path + "/answers", json={"page_content": {page["id"]: edited}})
        assert r.status_code == 200
        assert r.json()["summary"]["page_tree"][0]["content"] == edited
        assert client.post(path + "/answers", json={"page_content": {page["id"]: "a" * (config.MAX_MESSAGE_CHARS + 1)}}).status_code == 422


def test_existing_custom_integration_question_keeps_bank_under_the_feature():
    state = ecommerce()
    reply(state, "Struktur uyğundur")
    pending_page = state.pending_slot
    feature = rules.add_custom(state, "Xüsusi sifariş forması")
    feature.answers.update(who_uses="Müştərilər", data_input="Sifariş nömrəsi", outcome="Sifarişi ödəmək")
    state.pending_slot = f"custom:{feature.id}:integrations"
    reply(state, "bank")
    assert feature.answers["integrations"] == "bank"
    assert state.custom_items == [feature]
    assert state.structure_confirmed and state.pending_slot == pending_page


def test_ecommerce_standard_page_needs_no_duplicate_details():
    state = ecommerce()
    reply(state, "Struktur uyğundur")
    page = state.structure.pages[1]
    reply(state, "Banner və yeni gələn məhsullar")
    assert state.pending_slot == f"page:{page.id}"
    reply(state, "Əlavə yoxdur")
    assert page.content_status == "answered" and page.content == ""
    assert state.pending_slot == f"page:{state.structure.pages[2].id}"
