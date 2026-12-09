from app import engine, rules, tz_builder, llm, i18n
from app.schemas import TZState
from app.az_text import correct

def test_module_summary():
    s = TZState(language="az")
    engine.start(s)
    engine.process_turn(s, "anbar ve satis ucun erp", llm.HeuristicExtractor())
    assert rules.service_of(s) == "erp_crm"
    for fid in ("erp_industry", "erp_processes", "erp_users", "erp_branches", "erp_roles", "approver"):
        assert not any("developer" in c.lower() for c in engine.question_for("field:"+fid, s)[1])
    page = s.structure.pages[0]
    slot = "page:" + page.id
    q, chips, _ = engine.question_for(slot, s)
    assert "səhifə" not in q and "modul" in engine.why_for(slot, s)
    assert len(chips) == 1 and engine._deterministic(s,slot,chips[0]).skip_rest
    page.content = "satis ucun 15 sifaris"
    page.content_status = "answered"
    assert tz_builder.build_tz(s)["page_tree"][0]["content"] == "satış üçün 15 sifariş"
    assert page.content == "satis ucun 15 sifaris"
    s.language = "en"
    assert tz_builder.build_tz(s)["page_tree"][0]["content"] == page.content
    i18n.set_lang("az")

def test_literals():
    t = "https://satis.az/satis satis@example.org CRM-5 994"
    assert correct(t) == t

def test_failure_reference(monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    def fail(*args):
        raise ValueError("private input")
    from unittest.mock import Mock
    errors = Mock()
    monkeypatch.setattr(main.log, "error", errors)
    with TestClient(main.app) as c:
        sid = c.post("/sessions", json={"consent":True}).json()["session_id"]
        monkeypatch.setattr(engine,"process_turn",fail)
        r = c.post(f"/sessions/{sid}/messages",json={"text":"private input"})
        assert r.status_code == 500 and r.json()["detail"]["ref"] in str(errors.call_args)
        assert "private input" not in r.text + str(errors.call_args)
