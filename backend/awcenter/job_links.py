"""Compose authorized feature references without coupling the job kernel to JIRA."""

from django.db.models import CharField, Exists, OuterRef, Q, Value
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast, Replace

from attention.job_attention import actionable_jobs
from automations.ecr_access import readable_ecr_workflows
from automations.models import EcrWorkflow
from compliance.dashboard_access import (
    DASHBOARD_DOORS_MODULE_KEY, dashboard_doors_modules, doors_import_projects, integration_projects,
)
from compliance.doors_export_access import (
    DOORS_EXPORT_KINDS, doors_export_project_slugs, has_doors_export_permission,
)
from compliance.models import CoverPageNumberAllocation
from integrations.jira.access_policy import readable_resources
from integrations.jira.issue_draft_models import JiraIssueDraft
from integrations.jira.job_access import readable_snapshot_jobs
from integrations.jira.meeting_jobs import MEETING_JOB_KIND
from integrations.jira.permissions import DOCUMENTS, MINUTES, can_use
from integrations.jira.template_jobs import JOB_KIND as TEMPLATE_JOB_KIND


def jobs_needing_attention(actor, owned):
    """Project the cross-feature attention policy into the generic job list."""
    return actionable_jobs(actor, owned)


def _restrict_reference(owned, kind, parameter, permitted):
    """Authorize old attempts by the original resource, not only its latest job."""
    alias = f"scope_{parameter}"
    identifiers = permitted.order_by().annotate(
        reference=Replace(Cast("pk", CharField()), Value("-"), Value(""))
    ).values("reference")
    return owned.alias(**{
        alias: Replace(KeyTextTransform(parameter, "parameters"), Value("-"), Value(""), output_field=CharField())
    }).filter(~Q(kind=kind) | Q(**{f"{alias}__in": identifiers}))


def _restrict_integration_jobs(actor, owned):
    """Keep scoped imports tied to the authorized project and original module mapping."""
    writable = integration_projects(actor, writing=True)
    owned = _restrict_reference(
        owned, "compliance.allocate_cover_page_number", "allocation_id",
        CoverPageNumberAllocation.objects.filter(actor=actor, project__in=writable),
    )
    scoped_project = Q(kind="compliance.describe_numbering_format")
    scoped_doors = Q(kind="doors.run_dxl", parameters__has_key="project_slug")
    scoped_module = Q(kind="doors.run_dxl", parameters__has_key=DASHBOARD_DOORS_MODULE_KEY)
    # A module path alone cannot identify the project that owns an import.
    mappings = dashboard_doors_modules(actor).filter(
        module_path=OuterRef("import_module"),
        project__slug=OuterRef("import_project"),
    )
    return owned.alias(
        import_project=KeyTextTransform("project_slug", "parameters"),
        import_module=KeyTextTransform(DASHBOARD_DOORS_MODULE_KEY, "parameters"),
    ).filter(
        ~scoped_project | Q(import_project__in=writable.values("slug")),
        ~scoped_doors | Q(import_project__in=doors_import_projects(actor).values("slug")),
        ~scoped_module | Exists(mappings),
    )


def visible_owned_jobs(actor, jobs):
    """Enforce live permission checks on owned jobs and downloads."""
    owned = readable_snapshot_jobs(actor, jobs.filter(owner=actor))
    # An active superuser has every permission except when restricted to Dashboard.
    can_export = has_doors_export_permission(actor)
    if not actor.is_superuser or not can_export:
        owned = owned.exclude(kind="doors.run_dxl", parameters__has_key="doors_target_slug")
    if not actor.is_staff:
        # Only the write variant of link_requirements is fenced for reconciliation.
        owned = owned.exclude(
            Q(kind__in=("teamcenter.set_properties", "doors.update_object", "doors.create_object"))
            | Q(kind="doors.link_requirements", reconcile_on_lease_loss=True)
        )
    owned = _restrict_reference(
        owned, "dcc.publish_jira_draft", "draft_id", readable_resources(actor, JiraIssueDraft.objects.all())
    )
    owned = _restrict_reference(
        owned, "automations.publish_ecr_jira", "workflow_id", readable_ecr_workflows(actor, EcrWorkflow.objects.all())
    )
    owned = _restrict_integration_jobs(actor, owned)
    if not can_use(actor, MINUTES):
        owned = owned.exclude(kind=MEETING_JOB_KIND)
    if not can_use(actor, DOCUMENTS):
        owned = owned.exclude(kind=TEMPLATE_JOB_KIND)
    if not can_export:
        return owned.exclude(kind__in=DOORS_EXPORT_KINDS)
    return owned.alias(export_project=KeyTextTransform("project_slug", "parameters")).filter(
        ~Q(kind__in=DOORS_EXPORT_KINDS) | Q(export_project__in=doors_export_project_slugs(actor))
    )


def job_links(actor, jobs):
    source_ids = [job.pk for job in jobs if job.kind == MEETING_JOB_KIND]
    if not source_ids:
        return {}
    drafts = readable_resources(actor, JiraIssueDraft.objects.filter(source_job_id__in=source_ids))
    return {
        item["source_job_id"]: {
            "id": str(item["id"]), "status": item["status"], "version": item["version"],
            "jira_issue_key": item["jira_issue_key"],
        }
        for item in drafts.values("source_job_id", "id", "status", "version", "jira_issue_key")
    }
