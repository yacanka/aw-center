"""Project registry contract constants shared by backend checks.

Adding a capability is a backend/frontend contract change. Update this file,
frontend/src/models/projectRegistry.ts, registry integrity/API tests, and the
consumer documentation in the same change so unsupported capabilities cannot
silently reach clients.
"""

PROJECT_CAPABILITY_JIRA = "jira"
PROJECT_CAPABILITY_COMPLIANCE = "compliance"
PROJECT_CAPABILITY_ORGANIZATION = "organization"

ISSUE_CHECK_PROVIDERS = ("docproof", "teamcenter")

ALLOWED_PROJECT_CAPABILITIES = frozenset(
    (
        PROJECT_CAPABILITY_JIRA,
        PROJECT_CAPABILITY_COMPLIANCE,
        PROJECT_CAPABILITY_ORGANIZATION,
    )
)
