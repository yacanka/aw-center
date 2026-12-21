"""Bounded JIRA adapter used behind the integrations boundary."""

import logging
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from urllib.parse import urlparse

from django.conf import settings
from django.utils import timezone
from jira import JIRA, JIRAError

from integrations.tls import configure_session_tls

ASSIGNEE_FIELD_REJECTION = re.compile(
    r"(?:assignee field|field (?:'assignee'|\"assignee\"|assignee)) "
    r"(?:is not on (?:this|the appropriate) screen|is unknown|"
    r"cannot be set(?:\. It is not on the appropriate screen, or unknown)?)\.?",
    re.IGNORECASE,
)
ISSUE_KEY_PATTERN = re.compile(r"(?<![A-Z0-9_])[A-Z][A-Z0-9_]*-\d+(?![A-Z0-9_])")
logger = logging.getLogger(__name__)


def is_completed_status(status):
    """Use workflow categories, falling back for servers that omit them."""
    if isinstance(status, dict):
        name, category = status.get("name"), status.get("statusCategory")
    else:
        name = getattr(status, "name", "")
        category = getattr(status, "statusCategory", None)
    key = category.get("key") if isinstance(category, dict) else getattr(category, "key", None)
    if key:
        return key == "done"
    return str(name or "").casefold() in {"closed", "done", "resolved"}


class JiraConfigurationError(ValueError):
    """Represent an unsafe or incomplete server-side JIRA configuration."""


def tls_verification():
    """Resolve the configured CA bundle at call time, retaining secure defaults."""

    certificate = settings.JIRA_CERTIFICATE_FILE
    return str(certificate) if certificate.is_file() else settings.JIRA_VERIFY_SSL


def ISO_time_to_string(date_str):
    """Display the Istanbul calendar date of a JIRA timestamp."""

    try:
        value = datetime.fromisoformat(date_str)
    except ValueError:
        value = datetime.strptime(date_str, "%Y-%m-%d %H:%M:%S.%f")
    if value.tzinfo is not None:
        value = value.astimezone(ZoneInfo("Europe/Istanbul"))
    return value.strftime("%d.%m.%Y")


def split_text_by_chracter(text, character):
    """Return the text before a delimiter while preserving legacy behavior."""

    index = text.find(character)
    return text[:index].strip() if index != -1 else text


class JiraSubtaskLimitExceeded(ValueError):
    """The bounded subtask query would omit possible recipients."""


class JiraConnector:
    """Adapt an ephemeral JIRA session cookie or personal access token."""

    def __init__(self, server_url, jira_session_id=None, *, personal_access_token=None):
        parsed_url = validated_server_url(server_url)
        if (jira_session_id is None) == (personal_access_token is None):
            raise ValueError("Provide exactly one JIRA credential.")
        token_options = {}
        if personal_access_token is not None:
            token_options["token_auth"] = validated_personal_access_token(personal_access_token)
        else:
            jira_session_id = validated_session_id(jira_session_id)
        certificate = tls_verification()
        if not settings.DEBUG and certificate is False:
            raise JiraConfigurationError("TLS verification cannot be disabled in production.")
        options = {"server": server_url, "verify": certificate}
        try:
            self.jira = JIRA(
                options=options,
                get_server_info=False,
                timeout=10,
                **token_options,
            )
        except JIRAError:
            logger.warning("JIRA client initialization was rejected.")
            raise
        configure_session_tls(self.jira._session, certificate)
        if jira_session_id is not None:
            self.jira._session.cookies.set(
                "JSESSIONID",
                jira_session_id,
                domain=parsed_url.hostname,
                path=parsed_url.path.rstrip("/") or "/",
            )
        self.issue_key = None

    def current_user(self):
        """Return the authenticated JIRA identity or propagate the upstream failure."""

        return self.jira.myself()

    def myself(self):
        """Compatibility wrapper returning no identity when JIRA rejects the session."""

        try:
            return self.current_user()
        except JIRAError:
            logger.warning("JIRA user lookup was rejected.")
            return None
        except Exception as error:
            logger.warning(
                "JIRA user lookup failed failure_type=%s",
                error.__class__.__name__,
            )
            return None

    def set_issue(self, url_or_key):
        """Resolve and store a bounded JIRA issue key."""

        match = ISSUE_KEY_PATTERN.search(str(url_or_key or ""))
        if not match:
            raise ValueError("Can not resolve issue.")
        self.issue_key = match.group(0)

    def get_issue_key(self):
        return self.issue_key

    def get_client(self):
        return self.jira

    def check_issue_key(self):
        if self.issue_key is None:
            raise ValueError("Set an issue key in JiraConnector.")

    def get_issue(self, log=False, *, include_field_names=False):
        self.check_issue_key()
        if include_field_names:
            return self.jira.issue(self.issue_key, expand="names")
        return self.jira.issue(self.issue_key)

    def _write_once(self, operation, **kwargs):
        """Let marker reconciliation handle ambiguous writes on this request-local client."""
        session = self.jira._session
        read_retries = session.max_retries
        try:
            session.max_retries = 0
            return operation(**kwargs)
        finally:
            session.max_retries = read_retries

    def create_issue(self, issue_dict):
        try:
            return self._write_once(self.jira.create_issue, fields=issue_dict, prefetch=False)
        except JIRAError:
            logger.warning("JIRA issue creation was rejected.")
            raise

    def find_issue_by_label(self, label):
        """Return the oldest issue carrying one server-generated idempotency label."""

        query = f'labels = "{label}" ORDER BY created ASC'
        issues = self.jira.search_issues(query, maxResults=1, fields="key")
        return issues[0] if issues else None

    def find_attachment_by_filename(self, issue_key, filename):
        """Return one attachment carrying a server-generated exact filename."""

        self.set_issue(issue_key)
        issue = self.jira.issue(self.issue_key, fields="attachment")
        attachments = getattr(issue.fields, "attachment", ()) or ()
        return next(
            (
                attachment
                for attachment in attachments
                if str(getattr(attachment, "filename", "")) == str(filename)
            ),
            None,
        )

    def create_subtask(
        self,
        summary,
        description="",
        assignee=None,
        priority=None,
        duedate=None,
        due_date=None,
        extra_fields=None,
    ):
        """Create a sub-task, including the site's fallback assignee field."""

        effective_due_date = duedate if duedate is not None else due_date
        fields = self.build_subtask_fields(
            summary,
            description,
            assignee,
            effective_due_date,
            extra_fields,
        )
        if priority:
            fields["priority"] = {"name": priority}
        return self.create_subtask_from_fields(fields, assignee)

    def create_subtask_from_fields(self, fields, assignee=None):
        """Create prevalidated subtask fields with the site's assignee fallback."""

        prepared_fields = dict(fields)
        try:
            return self._write_once(self.jira.create_issue, fields=prepared_fields, prefetch=False)
        except JIRAError as error:
            if not assignee or "assignee" not in prepared_fields or not self.is_default_assignee_error(error):
                logger.warning("JIRA sub-task creation was rejected.")
                raise
        fallback_fields = prepared_fields.copy()
        del fallback_fields["assignee"]
        fallback_fields["customfield_28701"] = {"name": assignee}
        try:
            return self._write_once(self.jira.create_issue, fields=fallback_fields, prefetch=False)
        except JIRAError:
            logger.warning("JIRA fallback sub-task creation was rejected.")
            raise

    @staticmethod
    def is_default_assignee_error(error):
        # Only a validation rejection establishes that the first POST did not create a subtask.
        if error.status_code != 400:
            return False
        # The SDK flattens errors to their values, losing the rejected field name.
        if error.response is not None:
            try:
                payload = error.response.json()
            except ValueError:
                return bool(ASSIGNEE_FIELD_REJECTION.fullmatch(error.response.text.strip()))
            if not isinstance(payload, dict):
                return False
            if "errors" in payload:
                errors = payload["errors"]
                return (
                    isinstance(errors, dict)
                    and errors.keys() == {"assignee"}
                    and isinstance(errors["assignee"], str)
                    and bool(errors["assignee"].strip())
                    and payload.get("errorMessages", []) == []
                    and not payload.get("message")
                    and not payload.get("errorMessage")
                )
        # Older servers may only identify the field in a validation message.
        return bool(ASSIGNEE_FIELD_REJECTION.fullmatch(str(error.text or "").strip()))

    def get_subtask_fields(self):
        self.check_issue_key()
        project_key = self.issue_key.split("-")[0]
        return self.get_create_fields(project_key, "Sub-task")

    def get_create_fields(self, project_key, issue_type_name):
        metadata = self.jira.createmeta(
            projectKeys=project_key,
            issuetypeNames=issue_type_name,
            expand="projects.issuetypes.fields",
        )
        projects = metadata.get("projects", [])
        issue_types = projects[0].get("issuetypes", []) if projects else []
        fields = issue_types[0].get("fields", {}) if issue_types else {}
        return [
            {
                "id": key,
                "name": value.get("name", key),
                "required": value.get("required", False),
                "hasDefaultValue": value.get("hasDefaultValue", False),
                "schema": value.get("schema", {}),
                "allowedValues": value.get("allowedValues", []),
            }
            for key, value in fields.items()
        ]

    def get_create_field_allowed_values(self, project_key, issue_type_name, field_id):
        fields = self.get_create_fields(project_key, issue_type_name)
        field = next((item for item in fields if item["id"] == field_id), None)
        return field.get("allowedValues", []) if field else []

    def build_subtask_fields(
        self,
        summary,
        description="",
        assignee=None,
        duedate=None,
        extra_fields=None,
    ):
        fields = {
            "project": self.issue_key.split("-")[0],
            "summary": summary,
            "description": description,
            "issuetype": {"name": "Sub-task"},
            "parent": {"key": self.issue_key},
        }
        if duedate is not None:
            fields["duedate"] = self.format_due_date(duedate)
        if extra_fields:
            fields.update(
                {key: value for key, value in extra_fields.items() if value not in [None, ""]}
            )
        if assignee:
            fields["assignee"] = {"name": assignee}
        return fields

    @staticmethod
    def format_due_date(duedate):
        if isinstance(duedate, int):
            return (timezone.localdate(timezone=timezone.get_default_timezone()) + timedelta(days=duedate)).isoformat()
        return duedate

    def get_open_subtask(self, max_items=200):
        self.check_issue_key()
        query = f'parent = "{self.issue_key}" ORDER BY key ASC'
        offset, opened = 0, []
        while offset <= max_items:
            page = self.jira.search_issues(
                query, startAt=offset, maxResults=min(50, max_items + 1 - offset), fields="assignee,status",
            )
            offset += len(page)
            total = getattr(page, "total", None)
            if offset > max_items or isinstance(total, int) and total > max_items:
                raise JiraSubtaskLimitExceeded()
            opened.extend(task for task in page if not is_completed_status(task.fields.status))
            if not page or isinstance(total, int) and offset >= total:
                break
        return opened

    def add_attachment(self, file, filename=None):
        self.check_issue_key()
        return self._write_once(
            self.jira.add_attachment,
            issue=self.issue_key,
            attachment=file,
            filename=filename,
        )


def validated_server_url(server_url):
    """Reject credential-bearing or non-production-safe JIRA URLs."""

    parsed = urlparse(str(server_url or "").strip())
    allowed_schemes = {"http", "https"} if settings.DEBUG else {"https"}
    if (
        parsed.scheme.lower() not in allowed_schemes
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise JiraConfigurationError("JIRA is not configured safely.")
    return parsed


def validated_session_id(value):
    """Require a bounded opaque credential without logging or persisting it."""

    credential = str(value or "").strip()
    if not 8 <= len(credential) <= 4096 or any(char.isspace() for char in credential):
        raise ValueError("The JIRA session credential is invalid.")
    return credential


def validated_personal_access_token(value):
    """Bound PATs to printable ASCII so they are safe in an HTTP header."""

    credential = validated_session_id(value)
    if any(not 33 <= ord(character) <= 126 for character in credential):
        raise ValueError("The JIRA personal access token is invalid.")
    return credential
