"""Təsdiqlənmiş TZ bildirişi: e-poçt (Resend və ya SMTP, DOCX əlavə ilə) və/və ya Telegram.

Heç vaxt istisna atmır: bildiriş uğursuz olarsa müştərinin təsdiqi pozulmur, yalnız log yazılır.
Mətn agentliyin özü üçündür (Azərbaycan dilində); müştərinin TZ dili ayrıca qeyd olunur.
Telegram tokeni və SMTP parolu loglara düşmür.
"""
from __future__ import annotations

import base64
import logging
import re
import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path

import httpx

from . import config
from .rules import EMAIL_RE

log = logging.getLogger("tz.notify")

DOCX_MIME = ("application", "vnd.openxmlformats-officedocument.wordprocessingml.document")


STATUS: dict = {}  # sid -> {"state": "pending|done", "client": off|ok|failed, ...}: müştəriyə «mail getdi/getmədi» göstərmək üçün
LAST: dict = {}  # son bildirişin nəticəsi/xətası (admin üçün; prosesdaxilidir)


def set_status(sid: str, value: dict) -> None:
    STATUS[sid] = value
    while len(STATUS) > 500:  # yaddaş böyüməsin
        STATUS.pop(next(iter(STATUS)))


def enabled() -> dict:
    return {"email": bool(config.NOTIFY_EMAIL.strip() and config.email_transport()),
            "telegram": bool(config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID)}


def _one_line(s: str, limit: int = 120) -> str:
    """Müştərinin yazdığı mətn başlığa düşür: sətir keçidləri (header injection) və idarəedici simvollar atılır."""
    s = re.sub(r"[\x00-\x1f\x7f]+", " ", str(s)).strip()
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _redact(text: str) -> str:
    for secret in (config.TELEGRAM_BOT_TOKEN, config.SMTP_PASSWORD, config.RESEND_API_KEY):
        if secret:
            text = text.replace(secret, "***")
    return text


def _field(tz: dict, fid: str) -> str:
    for sec in tz.get("sections", []):
        for it in sec.get("items", []):
            if it.get("field_id") == fid:
                return str(it.get("value", ""))
    return ""


def build_text(tz: dict, sid: str) -> str:
    b = tz.get("budget", {})
    lines = [
        f"Yeni təsdiqlənmiş TZ: {_one_line(tz.get('project_name', ''), 200)}",
        f"Tarix: {tz.get('date', '')} · TZ dili: {str(tz.get('language', 'az')).upper()}",
        f"Xidmət: {tz.get('service_label') or '—'}" + (f" · {_field(tz, 'site_type')}" if _field(tz, 'site_type') else ""),
        f"Müştəri: {_one_line(_field(tz, 'client_name') or '—')}",
        f"Telefon: {_one_line(_field(tz, 'client_phone') or '—')}",
    ]
    if client_email_of(tz):
        lines.append(f"Müştərinin e-poçtu: {client_email_of(tz)}")
    if _field(tz, "contact_email"):
        lines.append(f"Saytın müraciət e-poçtu: {_one_line(_field(tz, 'contact_email'))}")
    if b.get("cost_min") is not None:
        lines.append(f"Təxmini büdcə: {int(b['cost_min'])}–{int(b['cost_max'])} AZN, "
                     f"{b['weeks_range'][0]}–{b['weeks_range'][1]} həftə")
    open_q = tz.get("clarifications") or []
    lines.append(f"Açıq suallar: {len(open_q)}" if open_q else "Açıq sual yoxdur")
    lines += [f"- {_one_line(q, 200)}" for q in open_q[:15]]
    if len(open_q) > 15:
        lines.append(f"… və daha {len(open_q) - 15} sual (sənədə baxın)")
    lines.append(f"Sessiya: {sid}")
    return "\n".join(lines)


def _send_resend(subject: str, text: str, recipients: list[str], attachment: tuple[str, bytes] | None,
                 reply_to: str | None) -> None:
    payload: dict = {"from": config.RESEND_FROM, "to": recipients, "subject": subject, "text": text}
    if reply_to:
        payload["reply_to"] = reply_to
    if attachment:
        filename, data = attachment
        payload["attachments"] = [{"filename": filename, "content": base64.b64encode(data).decode("ascii")}]
    response = httpx.post(
        "https://api.resend.com/emails",
        headers={"Authorization": f"Bearer {config.RESEND_API_KEY}"},
        json=payload,
        timeout=15,
    )
    response.raise_for_status()


def send_email(subject: str, text: str, attachment: tuple[str, bytes] | None = None,
               to: str | None = None, reply_to: str | None = None) -> None:
    transport = config.email_transport()
    recipients = [address.strip() for address in (to or config.NOTIFY_EMAIL).split(",") if address.strip()]
    if not transport or not recipients:
        raise ValueError("Mail transport or recipient is missing")
    subject = _one_line(subject)
    if transport == "resend":
        _send_resend(subject, text, recipients, attachment, reply_to)
        return

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = config.SMTP_FROM or config.SMTP_USER or config.NOTIFY_EMAIL.split(",")[0].strip() or config.AGENCY_EMAIL
    msg["To"] = ", ".join(recipients)
    if reply_to:
        msg["Reply-To"] = reply_to
    msg.set_content(text)
    if attachment:
        name, data = attachment
        msg.add_attachment(data, maintype=DOCX_MIME[0], subtype=DOCX_MIME[1], filename=name)
    ctx = ssl.create_default_context()
    if config.SMTP_PORT == 465:
        smtp = smtplib.SMTP_SSL(config.SMTP_HOST.strip(), config.SMTP_PORT, timeout=15, context=ctx)
    else:
        smtp = smtplib.SMTP(config.SMTP_HOST.strip(), config.SMTP_PORT, timeout=15)
    with smtp:
        if config.SMTP_PORT != 465 and config.SMTP_TLS:
            smtp.starttls(context=ctx)
        if config.SMTP_USER:
            smtp.login(config.SMTP_USER, config.SMTP_PASSWORD)
        smtp.send_message(msg)


def send_telegram(text: str, attachment: tuple[str, bytes] | None = None) -> None:
    base = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}"
    r = httpx.post(f"{base}/sendMessage", data={"chat_id": config.TELEGRAM_CHAT_ID, "text": text[:4096]}, timeout=20)
    r.raise_for_status()
    if attachment:
        name, data = attachment
        r = httpx.post(f"{base}/sendDocument", data={"chat_id": config.TELEGRAM_CHAT_ID},
                       files={"document": (name, data, "/".join(DOCX_MIME))}, timeout=30)
        r.raise_for_status()


CLIENT_MAIL = {
    "az": ("Texniki tapşırığınız hazırdır", "Salam, {name}!\n\nTexniki tapşırığınız təsdiqləndi və bu məktubun əlavəsindədir (DOCX).\n"
           "166 Tech komandası tezliklə sizinlə əlaqə saxlayacaq.\n\nSual olarsa, bu məktuba cavab yaza bilərsiniz.\n\n{agency}"),
    "en": ("Your technical specification is ready", "Hello, {name}!\n\nYour technical specification has been confirmed and is attached (DOCX).\n"
           "The 166 Tech team will contact you soon.\n\nIf you have questions, just reply to this e-mail.\n\n{agency}"),
    "ru": ("Ваше техническое задание готово", "Здравствуйте, {name}!\n\nВаше техническое задание подтверждено и приложено к письму (DOCX).\n"
           "Команда 166 Tech скоро свяжется с вами.\n\nЕсли есть вопросы, просто ответьте на это письмо.\n\n{agency}"),
}


def client_email_of(tz: dict) -> str:
    """Müştərinin sənəd üçün yazdığı etibarlı e-poçt (düymə ilə «göndərməyin» seçilibsə və ya yanlışdırsa boş)."""
    v = _field(tz, "client_email").strip()
    return v if EMAIL_RE.match(v) and not re.search(r"[\x00-\x1f\x7f,;]", v) else ""


def send_client_copy(tz: dict, attachment: tuple[str, bytes] | None) -> None:
    lang = tz.get("language") if tz.get("language") in CLIENT_MAIL else "az"
    subject, body = CLIENT_MAIL[lang]
    name = _one_line(_field(tz, "client_name"), 80) or ""
    agency = "\n".join(x for x in (config.AGENCY_NAME, config.AGENCY_SITE, config.AGENCY_PHONE, config.AGENCY_EMAIL) if x)
    send_email(f"{config.AGENCY_NAME}: {subject}", body.format(name=name, agency=agency).replace(", !", "!"), attachment,
               to=client_email_of(tz), reply_to=config.AGENCY_EMAIL or None)


def notify_confirmed(tz: dict, docx_path: Path | str | None, sid: str) -> dict:
    """Hər kanal ayrıca yoxlanılır: biri çökərsə digəri yenə göndərilir. Nəticə: off | ok | failed."""
    on = enabled()
    transport = config.email_transport()
    out = {"email": "off", "telegram": "off", "client": "off"}
    has_client_address = bool(client_email_of(tz))
    to_client = has_client_address and bool(transport) and config.CLIENT_EMAIL_COPY
    context = {"sid": sid, "mail_transport": transport or "off", "client_recipient_present": has_client_address}
    if not (on["email"] or on["telegram"] or to_client):
        LAST["error"] = ("mail söndürülüb: " + ("müştəri e-poçtu verilməyib/yanlışdır" if not has_client_address else "")
                         + (" · " if not has_client_address and not transport else "")
                         + ("mail yolu yoxdur (SMTP_HOST və ya RESEND_API_KEY+RESEND_FROM)" if not transport else "")).strip(" ·")
        set_status(sid, {"state": "done", **out})
        log.info("notify_done", extra={"ctx": {**context, **out}})
        return out
    attachment = None
    try:
        p = Path(docx_path) if docx_path else None
        if p and p.is_file():
            attachment = (f"Texniki_Tapsiriq_{sid[:8]}.docx", p.read_bytes())
    except OSError:
        log.warning("notify_attachment_unreadable")
    try:
        text = build_text(tz, sid)
    except Exception:  # noqa: BLE001 - mətn qurula bilmirsə də ən azı qısa bildiriş getsin
        text = f"Yeni təsdiqlənmiş TZ. Sessiya: {sid}"
    subject = f"Yeni TZ: {tz.get('project_name', '')}"
    for channel, send in (("email", lambda: send_email(subject, text, attachment)),
                          ("telegram", lambda: send_telegram(text, attachment)),
                          ("client", lambda: send_client_copy(tz, attachment))):
        if not (to_client if channel == "client" else on[channel]):
            continue
        try:
            if channel == "client" and attachment is None:
                raise FileNotFoundError("DOCX attachment unavailable")
            send()
            out[channel] = "ok"
        except Exception as e:  # noqa: BLE001 - heç vaxt təsdiqi pozmasın
            out[channel] = "failed"
            LAST["error"] = f"{channel}: {type(e).__name__}: {_redact(str(e))[:160]}"
            log.error("notify_failed", extra={"ctx": {"channel": channel, "sid": sid,
                                                      "mail_transport": transport or "off",
                                                      "error": f"{type(e).__name__}: {_redact(str(e))[:200]}"}})
    LAST.update({"result": dict(out), "sid": sid[:8], "transport": transport or "off", "client_address": has_client_address})
    if "failed" not in out.values():
        LAST.pop("error", None)
    set_status(sid, {"state": "done", **out})
    log.info("notify_done", extra={"ctx": {**context, **out}})
    return out