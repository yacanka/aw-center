"""Apply the immutable JIRA job scope before counting or paginating jobs."""

from django.db.models import BooleanField, F, Func, Q, Subquery

from orgs.access_policy import authorized_project_ids, enabled_for_module

from .permissions import DCC, MINUTES, SUBTASKS, can_use
from .subtask_jobs import JOB_KIND as SUBTASK_JOB


class _EveryProjectAllowed(Func):
    """Check the entire JSON array in SQL, including jobs with several projects."""

    output_field = BooleanField()

    def __init__(self, projects):
        super().__init__(F("parameters"), Subquery(projects.order_by()))

    def as_sqlite(self, compiler, connection, **kwargs):
        column, projects = self.source_expressions
        field, _ = compiler.compile(column)
        scope, params = compiler.compile(projects)
        return (
            f"(json_type({field}, '$.project_ids') = 'array' "
            f"AND json_array_length({field}, '$.project_ids') > 0 "
            f"AND NOT EXISTS (SELECT 1 FROM json_each({field}, '$.project_ids') p "
            f"WHERE p.type <> 'integer' OR p.value NOT IN {scope}))",
            params,
        )

    def as_postgresql(self, compiler, connection, **kwargs):
        column, projects = self.source_expressions
        field, _ = compiler.compile(column)
        scope, params = compiler.compile(projects)
        ids = f"({field} -> 'project_ids')"
        return (
            f"CASE WHEN jsonb_typeof({ids}) = 'array' THEN jsonb_array_length({ids}) > 0 "
            f"AND NOT EXISTS (SELECT 1 FROM jsonb_array_elements({ids}) p "
            f"WHERE jsonb_typeof(p.value) <> 'number' OR p.value::text NOT IN "
            f"(SELECT allowed.id::text FROM {scope} AS allowed(id))) ELSE FALSE END",
            params,
        )


def readable_snapshot_jobs(user, jobs):
    """Mirror the originating DCC, meeting or subtask grant and any ECR publisher scope."""
    document = Q(kind="dcc.create_document")
    batch = Q(kind=SUBTASK_JOB)
    if not can_use(user, DCC):
        jobs = jobs.exclude(document)
    if not can_use(user, MINUTES):
        jobs = jobs.exclude(batch & Q(parameters__has_key="meeting") & Q(parameters__meeting=True))
    if not can_use(user, SUBTASKS):
        jobs = jobs.filter(~batch | Q(parameters__meeting=True))
    enabled = _EveryProjectAllowed(enabled_for_module("jira").values("pk"))
    publisher = _EveryProjectAllowed(authorized_project_ids(user, "jira", "publisher"))
    return jobs.filter(
        ~(document | batch) | Q(enabled),
        ~(batch & Q(parameters__has_key="ecr_workflow_id")) | Q(publisher),
    )
