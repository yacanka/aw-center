"""Plain-text project mail settings. Templates can only interpolate named document fields."""

import re

from rest_framework.exceptions import ValidationError

from .models import ResponsibilityRole


MAIL_FIELDS = frozenset({"project", "document_name", "document_no", "document_issue", "target_date", "company"})
VARIABLE = re.compile(r"\{([a-z_]+)\}")
FORBIDDEN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def default_mail_config():
    """Return a fresh project default without persisting anything on the first read."""
    return {
        "to_roles": ["CVE"],
        "cc_roles": [],
        "normal": {
            "subject": "[{project}] {document_name} · {document_no}",
            "body": (
                "Merhaba,\n\n{document_name} ({document_no}, revizyon {document_issue}) dokümanının "
                "güncel durumunu paylaşabilir misiniz?\nHedef tarih: {target_date}\n\nTeşekkürler."
            ),
        },
        "overdue": {
            "subject": "[{project}] Hedef tarihi geçen doküman · {document_name}",
            "body": (
                "Merhaba,\n\n{document_name} ({document_no}, revizyon {document_issue}) dokümanının "
                "{target_date} tarihli teslim hedefi geçti. Güncel durumu ve öngörülen teslim "
                "tarihini paylaşabilir misiniz?\n\nTeşekkürler."
            ),
        },
    }


def _roles(key, value):
    if not isinstance(value, list) or not all(
        isinstance(role, str) and role in ResponsibilityRole.values for role in value
    ):
        raise ValidationError({key: "Geçerli sorumluluk rollerini seçin."})
    return list(dict.fromkeys(value))


def _text(key, value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or FORBIDDEN.search(value):
        raise ValidationError({key: f"1 ile {limit} karakter arasında bir metin girin."})
    if key == "subject" and re.search(r"[\r\n\x85\u2028\u2029]", value):
        raise ValidationError({key: "Konu tek satır olmalıdır."})
    literal = VARIABLE.sub("", value)
    if "{" in literal or "}" in literal or set(VARIABLE.findall(value)) - MAIL_FIELDS:
        raise ValidationError({key: "Yalnızca desteklenen doküman değişkenlerini kullanın."})
    return value.replace("\r\n", "\n").replace("\r", "\n")


def _template(key, value):
    if not isinstance(value, dict) or set(value) != {"subject", "body"}:
        raise ValidationError({key: "Konu ve mesaj metnini belirtin."})
    return {"subject": _text("subject", value["subject"], 255), "body": _text("body", value["body"], 5000)}


def validate_mail_config(value):
    """Validate the complete mail configuration before storing or using it."""
    if not isinstance(value, dict) or set(value) != {"to_roles", "cc_roles", "normal", "overdue"}:
        raise ValidationError({"config": "Alıcı rollerini ve her iki şablonu belirtin."})
    return {
        "to_roles": _roles("to_roles", value["to_roles"]),
        "cc_roles": _roles("cc_roles", value["cc_roles"]),
        "normal": _template("normal", value["normal"]),
        "overdue": _template("overdue", value["overdue"]),
    }


def render_mail_text(template, values):
    """Substitute once so braces in document data remain literal text."""
    return VARIABLE.sub(lambda match: values.get(match[1]) or "—", template)
