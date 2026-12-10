"""Müştəri əlaqə məlumatı: ad və telefon ayrı soruşulur, yanlış tip rədd olunur, «developer ilə dəqiqləşdirəcəm» yoxdur,
bildiriş tam gəlir və təkrar getmir."""
import threading

from app import catalog, engine, rules
from app.llm import HeuristicExtractor
from app.schemas import TZState

from tests.test_api import client, finish_chat, start  # noqa: F401
from tests.test_notify import FakeSMTP, _configure  # noqa: F401

X = HeuristicExtractor()
SKIP = "Developer ilə dəqiqləşdirəcəm"
CONTACT_FIELDS = ("client_name", "client_phone", "contact_email", "contact_details", "map_location")


def _state_at(slot_field: str) -> TZState:
    s = TZState(language="az")
    engine.start(s)
    opt = next(o for o in catalog.field("service")["options"] if o["value"] == "website")
    rules.set_field(s, "service", opt["label"], "user")  # xidmət məlumdur: «email» sözü xidmət kimi oxunmasın
    s.pending_slot = f"field:{slot_field}"
    return s


def test_name_and_phone_are_separate_questions_in_flow():
    flow = catalog.flow()
    assert "client_name" in flow and "client_phone" in flow and "client_contact" not in flow
    assert flow.index("client_name") < flow.index("client_phone")


def test_contact_fields_have_no_developer_skip_option():
    for fid in CONTACT_FIELDS:
        assert not rules.is_skippable(fid), fid
        s = _state_at(fid)
        _, chips, _ = engine.question_for(f"field:{fid}", s)
        assert SKIP not in chips, fid


def test_skip_answer_is_refused_for_contact_fields():
    for fid in ("client_name", "client_phone", "contact_email"):
        s = _state_at(fid)
        r = engine.process_turn(s, SKIP, X)
        assert fid not in s.fields and fid not in s.skipped
        assert s.pending_slot == f"field:{fid}" and r.reply


def test_validators():
    for ok in ("Əli Məmmədov", "Ali", "Mary-Ann O'Neil", "Али Алиев"):
        assert rules.coerce_field("client_name", ok) == ok
    for bad in ("Ali123", "050 123 45 67", "a@b.az", "A", "12345"):
        assert rules.coerce_field("client_name", bad) is None
    for ok in ("+994 50 123 45 67", "0501234567", "(012) 497-00-00"):
        assert rules.coerce_field("client_phone", ok) == ok
    for bad in ("Ali", "123", "050 123 45 6x", "salam", "+" * 5):
        assert rules.coerce_field("client_phone", bad) is None


def test_wrong_type_name_is_reported_and_asked_again():
    s = _state_at("client_name")
    r = engine.process_turn(s, "0501234567", X)
    assert "client_name" not in s.fields and s.pending_slot == "field:client_name"
    assert "ad kimi görünmür" in r.reply and "Adınızı" in r.reply or "adınızı" in r.reply
    r = engine.process_turn(s, "Əli Məmmədov", X)
    assert s.fields["client_name"].value == "Əli Məmmədov"


def test_wrong_type_phone_is_reported_and_asked_again():
    s = _state_at("client_phone")
    r = engine.process_turn(s, "Əli Məmmədov", X)
    assert "client_phone" not in s.fields and "telefon nömrəsi kimi görünmür" in r.reply
    engine.process_turn(s, "+994 50 123 45 67", X)
    assert s.fields["client_phone"].value == "+994 50 123 45 67"


def test_wrong_email_is_reported():
    s = _state_at("contact_email")
    r = engine.process_turn(s, "email-deyil", X)
    assert "contact_email" not in s.fields and "e-poçt ünvanı kimi görünmür" in r.reply


def test_notification_has_client_name_and_phone(client, monkeypatch):
    _configure(monkeypatch)
    sid = start(client)["session_id"]
    finish_chat(client, sid)
    assert client.post(f"/sessions/{sid}/confirm").status_code == 200
    body = FakeSMTP.sent[0].get_body().get_content()
    assert "Müştəri: Əli Məmmədov" in body and "Telefon: +994 50 123 45 67" in body


def test_parallel_confirm_notifies_only_once(client, monkeypatch):
    calls = _configure(monkeypatch)
    sid = start(client)["session_id"]
    finish_chat(client, sid)
    codes = []
    ts = [threading.Thread(target=lambda: codes.append(client.post(f"/sessions/{sid}/confirm").status_code)) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert set(codes) == {200}
    assert len(FakeSMTP.sent) == 1 and len(calls) == 2  # bir e-poçt, bir Telegram mesajı + bir sənəd


# ---------- müştəriyə TZ-nin e-poçtla göndərilməsi ----------
CLIENT_ANSWERS = None


def _answers_with_client_email(email: str):
    from tests.test_api import ANSWERS
    i = ANSWERS.index("+994 50 123 45 67") + 1
    return ANSWERS[:i] + [email] + ANSWERS[i:]


def _run(client, answers):
    sid = start(client)["session_id"]
    last = None
    for a in answers:
        last = client.post(f"/sessions/{sid}/messages", json={"text": a}).json()
    return sid, last


def test_client_email_question_is_off_by_default_even_with_mail_configured(client, monkeypatch):
    """MVP: müştəridən e-poçt soruşulmur və ona mail getmir (CLIENT_EMAIL_COPY=1 olmadıqca)."""
    monkeypatch.setattr(rules.config, "SMTP_HOST", "smtp.test")
    monkeypatch.setattr(rules.config, "CLIENT_EMAIL_COPY", False)
    assert "client_email" not in rules.applicable_fields(TZState(language="az"))
    from app import notify
    monkeypatch.setattr(notify, "send_email", lambda *a, **k: (_ for _ in ()).throw(AssertionError("müştəriyə mail getməməlidir")), raising=True)
    tz = {"project_name": "X", "sections": [{"items": [{"field_id": "client_email", "value": "musteri@example.com"}]}]}
    assert notify.notify_confirmed(tz, None, "sid-mvp")["client"] == "off"


def test_client_email_question_hidden_without_smtp(client, monkeypatch):
    monkeypatch.setattr(rules.config, "SMTP_HOST", "")
    assert "client_email" not in rules.applicable_fields(TZState(language="az"))


def test_client_gets_docx_by_email(client, monkeypatch):
    monkeypatch.setattr(rules.config, "CLIENT_EMAIL_COPY", True)
    _configure(monkeypatch, telegram=False)
    sid, last = _run(client, _answers_with_client_email("musteri@example.com"))
    assert last["ready_for_summary"]
    assert client.post(f"/sessions/{sid}/confirm").status_code == 200
    to_client = [m for m in FakeSMTP.sent if m["To"] == "musteri@example.com"]
    assert len(to_client) == 1 and len(FakeSMTP.sent) == 2  # müştəriyə + agentliyə
    m = to_client[0]
    assert [p.get_filename() for p in m.iter_attachments()][0].endswith(".docx")
    assert "Əli Məmmədov" in m.get_body().get_content() and m["Reply-To"]
    agency = next(x for x in FakeSMTP.sent if x is not m)
    assert "musteri@example.com" in agency.get_body().get_content()


def test_client_declines_email_sends_nothing_to_client(client, monkeypatch):
    _configure(monkeypatch, telegram=False)
    sid, last = _run(client, _answers_with_client_email("E-poçtla göndərməyin"))
    assert last["ready_for_summary"]
    assert client.post(f"/sessions/{sid}/confirm").status_code == 200
    assert len(FakeSMTP.sent) == 1 and FakeSMTP.sent[0]["To"] == "dev@agency.az, boss@agency.az"


def test_client_mail_works_without_agency_notify_email(client, monkeypatch):
    monkeypatch.setattr(rules.config, "CLIENT_EMAIL_COPY", True)
    _configure(monkeypatch, telegram=False)
    monkeypatch.setattr(rules.config, "NOTIFY_EMAIL", "")  # agentlik bildirişi söndürülüb, SMTP qalır
    sid, _ = _run(client, _answers_with_client_email("musteri@example.com"))
    assert client.post(f"/sessions/{sid}/confirm").status_code == 200
    assert [m["To"] for m in FakeSMTP.sent] == ["musteri@example.com"]


def test_client_email_is_validated(client, monkeypatch):
    _configure(monkeypatch, telegram=False)
    s = _state_at("client_email")
    r = engine.process_turn(s, "email-deyil", X)
    assert "client_email" not in s.fields and "e-poçt ünvanı kimi görünmür" in r.reply
    engine.process_turn(s, "ali@example.com", X)
    assert s.fields["client_email"].value == "ali@example.com"
    assert not any("developer" in c.lower() for c in engine.question_for("field:client_email", s)[1])