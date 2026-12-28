"""Prepare a read-only draft for the user's mail client. No delivery or draft storage."""

from collections import defaultdict

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db.models import Q
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from orgs.mail_templates import default_mail_config, render_mail_text, validate_mail_config
from orgs.models import ProjectMailSettings, ResponsibleAssignment

from .panel_assignments import document_panel_data
from .quality import released_on
from .project_scope import ProjectComplianceMixin


def _assignments(project, panels, roles):
    """Read candidates for all panel/ATA/role combinations in a single query."""
    panel_ids = [panel["panel"] for panel in panels]
    rows = ResponsibleAssignment.objects.filter(
        Q(panel__isnull=True) | Q(panel_id__in=panel_ids, panel__project=project),
        project=project, responsibility_role__in=roles,
    ).order_by("person__name", "id").values_list(
        "panel_id", "ata_chapter__panel_id", "ata_chapter__ata", "responsibility_role", "person__email",
    )
    addresses = defaultdict(list)
    for panel_id, chapter_panel_id, chapter, role, address in rows:
        if chapter is not None and chapter_panel_id != panel_id:
            continue
        addresses[panel_id, chapter, role].append(address.strip())
    return addresses


def _matches(addresses, panel, role):
    """Use the first matching level, independently for each panel and role."""
    panel_id = panel["panel"]
    specific = [
        address for code in panel["ata_chapters"]
        for address in addresses.get((panel_id, code, role), ())
    ]
    return specific or addresses.get((panel_id, None, role)) or addresses.get((None, None, role), ())


def _valid_address(address):
    if any(token in address for token in ("\r", "\n", ",", ";")):
        return False
    try:
        validate_email(address)
    except ValidationError:
        return False
    return True


def _role_addresses(addresses, scopes, role, warnings):
    for panel in scopes:
        matches = _matches(addresses, panel, role)
        if not matches:
            warnings.append(f"{panel['name']} · {role} için sorumlu bulunamadı.")
        for address in matches:
            if _valid_address(address):
                yield address
            else:
                warnings.append(f"{panel['name']} · {role} için geçersiz e-posta adresi atlandı.")


def _recipients(document, config):
    panels = document_panel_data(document)["panel_assignments"]
    addresses = _assignments(document.project, panels, config["to_roles"] + config["cc_roles"])
    scopes = panels or [{"panel": None, "ata_chapters": [], "name": document.project.name}]
    recipients = {"to": [], "cc": []}
    warnings = []
    # Process the primary recipients first so CC cannot displace them.
    seen = set()
    for field in ("to", "cc"):
        for role in config[field + "_roles"]:
            for address in _role_addresses(addresses, scopes, role, warnings):
                if address.casefold() in seen:
                    continue
                recipients[field].append(address)
                seen.add(address.casefold())
    if not recipients["to"]:
        warnings.append("Kime alanı boş. Göndermeden önce alıcı ekleyin.")
    return {**recipients, "warnings": list(dict.fromkeys(warnings))}


def prepare_mail_draft(document):
    config = ProjectMailSettings.objects.filter(project=document.project).values_list("config", flat=True).first()
    config = validate_mail_config(config) if config else default_mail_config()
    target = document.current_target_date
    today = timezone.localdate()
    overdue = not released_on(document.release_date, today) and target is not None and target < today
    template = config["overdue" if overdue else "normal"]
    fields = {
        "project": document.project.name,
        "document_name": document.document_name,
        "document_no": document.document_no,
        "document_issue": document.document_issue,
        "company": document.company,
        "target_date": target.strftime("%d.%m.%Y") if target else None,
    }
    return {
        **_recipients(document, config),
        "overdue": overdue,
        "subject": " ".join(render_mail_text(template["subject"], fields).splitlines()),
        "body": render_mail_text(template["body"], fields),
    }


class DocumentMailDraftView(ProjectComplianceMixin, APIView):
    def get(self, request, project_slug, document_id):
        draft = prepare_mail_draft(self.document(document_id))
        return Response(draft, headers={"Cache-Control": "private, no-store"})
