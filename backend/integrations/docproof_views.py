"""DocProof integration endpoints."""

import logging

from requests.exceptions import RequestException
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from awcenter.api_errors import error_response
from compliance.dashboard_access import dashboard_can_search_document
from integrations.connections.service import ConnectionsError
from integrations.transport_errors import transport_failure
from integrations.docproof import (
    DocProofAccessDenied,
    DocProofIncompleteResults,
    DocProofPublishedRevisionUnavailable,
    REQUEST_TIMEOUT_SECONDS,
    base_url,
    find_document_issue,
    find_latest_edms_object_id,
    normalize_document_number,
    search_document_issue,
    search_issue_number,
)
from users.dashboard_role import is_dashboard_user

LOGGER = logging.getLogger(__name__)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def search(request):
    """Search DocProof and return the published issue number for a document."""
    document_number = request.query_params.get("document_no")
    if not str(document_number or "").strip():
        return error_response("Document number required.", "DOCPROOF_NUMBER_REQUIRED", response_status=400)
    normalized = normalize_document_number(document_number)
    project_slugs = request.query_params.getlist("project_slug")
    if len(project_slugs) > 1:
        return error_response("Select one project.", "PROJECT_ROLE_REQUIRED", response_status=400)
    project_slug = project_slugs[0] if project_slugs else None
    if (project_slug is not None or is_dashboard_user(request.user)) and not dashboard_can_search_document(
        request.user, document_number, normalized, project_slug, provider="docproof",
    ):
        return error_response(
            "The document is unavailable in your compliance projects.",
            code="PROJECT_ROLE_REQUIRED",
            response_status=403,
        )
    return search_response(normalized, owner=request.user)


def search_response(document_number: str, *, owner) -> Response:
    """Build the existing DocProof search API response."""
    try:
        issue_number, failure_reason = search_document_issue(document_number, owner=owner)
    except ConnectionsError as error:
        return error_response(error.detail, error.code, response_status=error.status)
    except RequestException as exception:
        LOGGER.warning("DocProof request failed: %s", exception.__class__.__name__)
        return docproof_failure_response(exception)
    if issue_number is None:
        message = missing_document_message(document_number, failure_reason)
        code = "DOCPROOF_UNPUBLISHED" if failure_reason == "unpublished" else "DOCPROOF_NOT_FOUND"
        return error_response(message, code, response_status=400)
    return Response(issue_number, status=200)


def docproof_failure_response(error):
    """Keep DocProof search and tracking refresh failures consistent."""

    if isinstance(error, DocProofPublishedRevisionUnavailable):
        return error_response(
            "Published in EDMS. The latest revision could not be verified.",
            "DOCPROOF_PUBLISHED_REVISION_UNAVAILABLE", response_status=502,
        )
    if isinstance(error, DocProofIncompleteResults):
        return error_response(
            "DocProof did not return a complete, unambiguous result.",
            "DOCPROOF_INCOMPLETE_RESULTS", response_status=502,
        )
    if isinstance(error, DocProofAccessDenied):
        return error_response("DocProof denied access to this document.", "DOCPROOF_ACCESS_DENIED", response_status=403)
    detail, code = transport_failure("DocProof", error) or (
        "AW Center could not retrieve the published revision from DocProof.", "DOCPROOF_UNAVAILABLE",
    )
    return error_response(detail, code, response_status=503)


def missing_document_message(document_number: str, failure_reason: str | None) -> str:
    """Return the legacy user-facing missing document message."""
    if failure_reason == "unpublished":
        return f"Can not find published document in EDMS: {document_number}"
    return f"Can not find or access document: {document_number}"
