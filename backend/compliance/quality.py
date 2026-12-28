"""Read-only evidence checks shared by web, Excel, and the offline viewer."""

import re


# A workflow stage describes expected evidence. Only an effective date proves delivery.
PRE_RELEASE = {"to_be_issued", "in_design", "docproof", "doc_proof"}
POST_RELEASE = {
    "airworthiness_review", "aw_review", "authority_review", "authority_approved",
    "to_be_updated", "to_be_re-submitted", "to_be_resubmitted", "sent_to_airworthiness",
    "sent_to_airbus", "airbus_comments_received", "authority_comments_received",
    "cover_page_issued/sent_to_authority",
}
METHOD_CODE = re.compile(r"/\s*CA\s*([0-9M])(?![a-z0-9])", re.I)
RULES = {
    "missing_document_no": ("Q01", "critical", "Missing published document number"),
    "missing_document_issue": ("Q02", "warning", "Missing document issue"),
    "missing_release": ("Q03", "critical", "Published status without release date"),
    "missing_cover_issue": ("Q04", "warning", "Missing cover page issue"),
    "unexpected_release": ("Q05", "critical", "Release date before publication stage"),
    "future_release": ("Q06", "critical", "Future release date"),
    "moc_mismatch": ("Q07", "warning", "Document code and MoC differ"),
    "cam_single": ("Q08", "warning", "/CAM requires multiple methods"),
    "missing_target": ("Q09", "warning", "Missing target date"),
    "missing_panel": ("Q10", "information", "Missing panel"),
    "missing_ata": ("Q11", "information", "Missing ATA"),
    "blank_cover_page": ("Q12", "information", "Blank cover page"),
    "unknown_status": ("Q13", "warning", "Unknown status"),
    "out_of_order_dates": ("Q14", "warning", "Out-of-order workflow dates"),
    "unchecked_moc": ("U01", "unchecked", "MoC details unavailable"),
    "unchecked_stage": ("U02", "unchecked", "Publication stage not classified"),
}
QUALITY_KEYS = tuple(RULES)
UNCHECKED = {"unchecked_moc", "unchecked_stage"}


def released_on(release, today):
    return release is not None and release <= today


def fixed_stage(status):
    if status in PRE_RELEASE:
        return "pre"
    if status in POST_RELEASE:
        return "post"
    return "unknown" if not status or status == "unknown" else None


def _blank(value):
    return not (value or "").strip()


def document_quality(document, entries, today):
    """One finding per rule and document, regardless of the number of panel memberships."""
    status = document.get("status")
    stage = fixed_stage(status) or document.get("publication_stage") or "unknown"
    release = document.get("release_date")
    published = stage == "post" or released_on(release, today)
    match = METHOD_CODE.search(document["document_name"])
    code = match[1].upper() if match else None
    methods = document.get("moc_values") or []
    scalar = document.get("moc")
    legacy = scalar == "M" and not methods
    return {
        "missing_document_no": published and _blank(document.get("document_no")),
        "missing_document_issue": published and _blank(document.get("document_issue")),
        "missing_release": stage == "post" and release is None,
        "missing_cover_issue": published and _blank(document.get("cover_page_issue")),
        "unexpected_release": stage == "pre" and release is not None,
        "future_release": release is not None and release > today,
        "moc_mismatch": bool(code and code != "M" and not legacy and scalar != code),
        "cam_single": code == "M" and not legacy and len(methods) < 2,
        "missing_target": not (document.get("revised_target_date") or document.get("target_date")),
        "missing_panel": not document["panel_id"],
        "missing_ata": _blank(document.get("ata")),
        "blank_cover_page": _blank(document.get("cover_page_no")),
        "unknown_status": not status or status == "unknown",
        "out_of_order_dates": any(b[1] < a[1] for a, b in zip(entries, entries[1:])),
        "unchecked_moc": legacy,
        "unchecked_stage": stage == "unknown",
    }
