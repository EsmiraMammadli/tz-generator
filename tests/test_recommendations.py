from fastapi.testclient import TestClient

from app import docgen, engine, rules, tz_builder
from app.llm import HeuristicExtractor
from app.main import app
from app.schemas import PageOp, TZState


def say(state, text):
    return engine.process_turn(state, text, HeuristicExtractor())


def all_items(summary):
    return [item for section in summary["sections"] for item in section["items"]]


def website(site="Korporativ sayt"):
    state = TZState()
    engine.start(state)
    for text in (site, "Atlas", "Məhsulların satışı", "Hər ikisi", "Yeni sayt (sıfırdan)"):
        result = say(state, text)
    assert state.pending_slot == "structure"
    return state, result


def test_structure_question_has_yes_no_and_a_rejection_asks_for_changes():
    state, result = website()
    assert "tövsiyə olunur. Razısınızmı?" in result.reply
    assert result.chips[:2] == ["Hə", "Yox"]
    no = say(state, "Yox")
    assert "nə istəyirsiniz?" in no.reply and not state.structure_confirmed
    assert count_confirmed(state) == 0 and state.pending_slot == "structure"
    say(state, "Bloq / Xəbərlər əlavə et")
    assert rules.has_module(state, "blog")
    say(state, "Hə")
    assert state.structure_confirmed and count_confirmed(state) > 0
    assert next(mod for mod in rules.all_modules(state) if mod.type == "blog").source == "user"


def count_confirmed(state):
    return sum(p["source"] == "confirmed" for p in tz_builder.page_tree(state))


def test_requested_page_content_module_and_analytics_have_customer_source():
    state, _ = website("Onlayn mağaza")
    say(state, "Hə")
    say(state, "Ana səhifədə müştəri rəyləri və kampaniya banneri olsun.")
    home = tz_builder.page_tree(state)[0]
    assert home["source"] == "confirmed" and home["content_source"] == "user"
    assert {m["source"] for m in home["modules"]} == {"user"}
    rules.set_field(state, "seo_analytics", "Google Analytics + Search Console", "user")
    summary = tz_builder.build_tz(state)
    items = all_items(summary)
    assert next(i for i in items if "Google Analytics qoşulması" in str(i["value"]))["source"] == "user"
    assert next(i for i in items if "Müştəri rəyləri" in str(i["value"]) and i["req"])["source"] == "user"
    assert next(section for section in summary["sections"] if section["number"] == 2)["source"] == "mixed"


def test_marking_an_existing_module_as_requested_preserves_approval():
    state, _ = website("Onlayn mağaza")
    say(state, "Hə")
    home = state.structure.pages[0]
    notes = engine.apply_page_ops(state, [PageOp(op="add_module", name=home.name, module_types=["banner"])])
    assert notes and state.structure_confirmed
    assert sum(m.type == "banner" and m.source == "user" for m in home.modules) == 1


def test_explicit_platform_replaces_platform_recommendation():
    state, _ = website()
    next_slot = state.pending_slot
    say(state, "Platforma: WordPress")
    say(state, "Verilənlər bazası: PostgreSQL")
    assert state.pending_slot == next_slot
    items = all_items(tz_builder.build_tz(state))
    assert any(i["value"] == "WordPress" and i["source"] == "user" for i in items)
    assert any("PostgreSQL" in str(i["value"]) and i["source"] == "user" for i in items)
    assert not any(i.get("recommendation_id", "").startswith(("website:platform", "website:database")) for i in items)


def test_summary_decisions_persist_and_export_with_the_right_source():
    with TestClient(app) as client:
        session = client.post("/sessions", json={"consent": True}).json()["session_id"]
        route = f"/sessions/{session}"
        client.post(route + "/messages", json={"text": "Korporativ sayt"})
        items = all_items(client.get(route + "/summary").json())
        key = next(i["recommendation_id"] for i in items if i.get("recommendation_id", "").startswith("website:platform"))
        db_key = "website:database"
        assert client.post(route + "/answers", json={"recommendations": {key: {"choice": "no"}}}).status_code == 422
        result = client.post(route + "/answers", json={"recommendations": {
            key: {"choice": "no", "alternative": "WordPress"},
            db_key: {"choice": "yes"},
        }})
        assert result.status_code == 200
        summary = client.get(route + "/summary").json()
        items = {i["recommendation_id"]: i for i in all_items(summary) if "recommendation_id" in i}
        assert items[key]["value"] == "WordPress" and items[key]["source"] == "user"
        assert items[db_key]["source"] == "confirmed"
        html = docgen.build_html(summary)
        assert "WordPress" in html and "Müştəri dedi" in html and "Müştəri razılaşdı" in html


def test_answered_analytics_recommendation_uses_the_existing_field():
    state, _ = website()
    from app.schemas import RecommendationAnswer
    tz_builder.apply_recommendation_answers(state, {"website:analytics": RecommendationAnswer(choice="yes")})
    assert rules.field_filled(state, "seo_analytics")
    assert state.fields["seo_analytics"].source == "confirmed"
    assert "Yandex" in state.fields["seo_analytics"].value
