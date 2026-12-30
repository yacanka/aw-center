"""Project feature keys used by catalog validation and projections."""

from orgs.project_catalog import PROJECT_FEATURES

PROJECT_CAPABILITY_JIRA = "jira"
ISSUE_CHECK_PROVIDERS = ("docproof", "teamcenter")
ALLOWED_PROJECT_CAPABILITIES = frozenset(PROJECT_FEATURES)
CATALOG_SCHEMA_VERSION = 2
