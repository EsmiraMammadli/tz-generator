"""Real söhbətlərdə tapılan səhvlər: hər biri üçün reqressiya testi."""
from app import catalog, engine, rules
from app.llm import HeuristicExtractor
from app.schemas import CustomRequest, Extraction, PageOp, TZState

X = HeuristicExtractor()


class FakeLLM:
    def __init__(self, *exts):
        self.exts, self.calls = list(exts), 0

    def extract(self, ctx):
        self.calls += 1
        return self.exts.pop(0) if len(self.exts) > 1 else self.exts[0]


def say(s, text, ex=X):
    return engine.process_turn(s, text, ex)


def at_structure():
    s = TZState(language="az")
    engine.start(s)
    for t in ("Korporativ sayt", "Atlas", "Məqsəd", "Hər ikisi", "Yeni sayt (sıfırdan)"):
        say(s, t)
    assert s.pending_slot == "structure"
    return s


def test_typed_confirmation_of_structure_is_not_a_custom_request():
    for phrase in ("qesengdi qalsin bele", "olar", "yaxsidir", "tamam", "belə qalsın"):
        s = at_structure()
        say(s, phrase)
        assert s.structure_confirmed and not s.custom_items, phrase


def test_llm_custom_request_echoing_confirmation_is_ignored():
    s = at_structure()
    fake = FakeLLM(Extraction(custom_requests=[CustomRequest(title="qesengdi qalsin bele")]))
    say(s, "qesengdi qalsin bele", fake)
    assert s.structure_confirmed and not s.custom_items and fake.calls == 0


def test_free_text_without_keywords_in_structure_is_not_invented_as_requirement():
    s = at_structure()
    r = say(s, "hmm bilmirem nese")
    assert not s.custom_items and not s.structure_confirmed


def test_typed_later_answer_marks_page_open_not_content():
    s = at_structure()
    say(s, "Struktur uyğundur")
    pid = s.pending_slot.split(":")[1]
    say(s, "sonra gondererem")
    p = rules.find_page_by_id(s, pid)
    assert p.content_status == "open" and p.content == ""


def test_later_with_all_marks_remaining_pages_open():
    s = at_structure()
    say(s, "Struktur uyğundur")
    say(s, "ozum gonderecem sonra onlarida")
    assert all(p.content_status == "open" for p in s.structure.pages)


def test_typed_no_screenshots_is_accepted_like_the_button():
    s = TZState(language="az")
    engine.start(s)
    s.pending_slot = "field:reference_screenshots"
    say(s, "yoxdu")
    assert s.fields["reference_screenshots"].value == catalog.field("reference_screenshots")["default"]
    s.pending_slot = "field:reference_sites"
    say(s, "oda yoxdu men reqib zad gostermek istemirem")
    assert s.fields["reference_sites"].value == catalog.field("reference_sites")["default"]


def test_typed_negative_with_link_is_not_treated_as_none():
    assert not rules.is_negative("bəyəndiyim sayt https://nike.com, başqa yoxdur")


def test_extra_field_not_hallucinated_from_word_prefix():
    # «ikiside eyni vaxtda» heç vaxt «2 raund» olmamalıdır
    s = TZState(language="az")
    engine.start(s)
    for t in ("Korporativ sayt", "Atlas", "Məqsəd"):
        say(s, t)
    fake = FakeLLM(Extraction(fields={"revision_rounds": "2 raund", "audience": "Şirkətlər (B2B)"}))
    s.pending_slot = "field:audience"
    say(s, "ikiside eyni vaxtda", fake)
    assert "revision_rounds" not in s.fields
    assert not rules.grounded("revision_rounds", "2 raund", "ikiside eyni vaxtda")
    assert rules.grounded("revision_rounds", "2 raund", "iki raund olsun")


def test_fake_phone_numbers_rejected():
    for bad in ("0000000000", "000 00 000 000", "1111111", "+994 00 000 00 00"):
        assert rules.coerce_field("client_phone", bad) is None, bad
    assert rules.coerce_field("client_phone", "+994 50 123 45 67")


def test_ack_in_wrong_language_is_dropped():
    s = TZState(language="en")
    engine.start(s)
    ack = engine._ack(Extraction(ack="Aydındır!"), s)
    assert ack != "Aydındır!"
    assert engine._ack(Extraction(ack="Got it!"), s) == "Got it!"
    assert engine._ack_in_language("Принято!", "ru") and not engine._ack_in_language("Принято!", "az")


def test_greeting_is_not_stored_as_answer():
    s = TZState(language="az")
    engine.start(s)
    s.pending_slot = "field:contact_details"
    for g in ("salam", "salam salam salmaaaa", "hello"):
        r = say(s, g)
        assert "contact_details" not in s.fields and s.pending_slot == "field:contact_details", g
        assert r.reply.startswith("Salam") or r.reply.startswith("Hello")


def test_contact_details_need_a_phone_and_address_needs_letters():
    assert rules.coerce_field("contact_details", "salam salam") is None
    assert rules.coerce_field("contact_details", "+994 12 345 67 89, Bakı, 09:00-18:00")
    assert rules.coerce_field("map_location", "salam") is None
    assert rules.coerce_field("map_location", "Bakı, Yasamal rayonu")
    s = TZState(language="az")
    engine.start(s)
    say(s, "Korporativ sayt")
    s.pending_slot = "field:contact_details"
    r = say(s, "Bakıda ofisimiz var")
    assert "contact_details" not in s.fields and "telefon nömrəsi" in r.reply


def test_typed_developer_phrase_on_required_field_gets_clear_message():
    s = TZState(language="az")
    engine.start(s)
    s.pending_slot = "field:contact_email"
    r = say(s, "developer ile deqiqleshdirecem")
    assert "contact_email" not in s.fields and "məcburidir" in r.reply


def test_typed_developer_phrase_with_typo_skips_skippable_field():
    s = TZState(language="az")
    engine.start(s)
    s.pending_slot = "field:competitors"
    say(s, "developer ile deqiqleshdirecem")
    assert "competitors" in s.skipped


def test_structure_ops_report_missing_pages_and_capitalise_new_ones():
    s = at_structure()
    r = say(s, "bloq əlavə et, qiymətlər səhifəsini sil, Haqqımızda səhifəsinin adını Şirkət et")
    names = [p.name for p in s.structure.pages]
    assert "Bloq / Xəbərlər" in names and "Şirkət" in names
    assert "tapılmadı" in r.reply and "qiymətlər" in r.reply.lower()


def test_first_long_message_runs_second_extraction_for_service_fields(monkeypatch):
    from app import llm
    monkeypatch.setattr(llm, "llm_mode", lambda: "litellm")
    monkeypatch.setattr(engine, "llm_mode", lambda: "litellm")
    first = Extraction(fields={"service": "Veb sayt / onlayn mağaza", "site_type": "Onlayn mağaza", "company_name": "Atlas"})
    second = Extraction(fields={"languages": "AZ + EN", "audience": "Şirkətlər (B2B)", "revision_rounds": "2 raund"})
    fake = FakeLLM(first, second)
    s = TZState(language="az")
    engine.start(s)
    say(s, "Atlas şirkətiyik, tikinti materialları satırıq, onlayn mağaza istəyirik, AZ və EN dillərində, şirkətlərə satırıq", fake)
    assert fake.calls == 2
    assert s.fields["languages"].value == "AZ + EN" and s.fields["audience"].value == "Şirkətlər (B2B)"
    assert "revision_rounds" not in s.fields  # mətndə yoxdur


def test_user_added_page_name_is_capitalised():
    s = at_structure()
    engine.apply_page_ops(s, [PageOp(op="add", name="bloq", module_types=["blog"])])
    names = [p.name for p in s.structure.pages]
    assert "Bloq" in names and "bloq" not in names
