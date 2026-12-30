import logging
from django.conf import settings
from django.http import HttpResponse
from django.utils.http import content_disposition_header
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response

from awcenter.api_errors import ErrorCodes, error_response
from compliance.dashboard_access import dashboard_can_search_document

from integrations.connections.service import ConnectionsError

from .config import integration_status
from .dataset import DatasetFile
from .exceptions import (
    TeamcenterAuthenticationError,
    TeamcenterConfigurationError,
    TeamcenterConnectionError,
    TeamcenterProtocolError,
    TeamcenterServiceError,
    public_failure,
)
from .models import ModelReference
from .operations import compare_objects, document_issues, related_objects
from .serializers import (
    CompareObjectsSerializer,
    DocumentIssueSerializer,
    DownloadDatasetSerializer,
    ExecuteSavedQuerySerializer,
    GetPropertiesSerializer,
    ItemSerializer,
    LoadObjectsSerializer,
    ModelReferenceSerializer,
    RelatedObjectsSerializer,
    SearchSerializer,
    WhereUsedSerializer,
)
from .services import execute_with_client

LOGGER = logging.getLogger(__name__)


def validate(serializer_class, data):
    """Let the shared DRF handler report specific invalid fields and rows."""
    serializer = serializer_class(data=data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def execute(request, operation):
    """Execute a Teamcenter operation with sanitized error mapping."""
    if not settings.TEAMCENTER_BASE_URL:
        return integration_error(
            "Teamcenter is not configured.",
            "TEAMCENTER_NOT_CONFIGURED",
            503,
        )
    try:
        result = execute_with_client(operation, owner=request.user)
        if isinstance(result, DatasetFile):
            response = HttpResponse(result.content, content_type="application/octet-stream")
            response["Content-Disposition"] = content_disposition_header(True, result.filename)
            response["X-Content-Type-Options"] = "nosniff"
        else:
            response = Response(result)
        response["Cache-Control"] = "no-store"
        return response
    except ConnectionsError as error:
        return integration_error(error.detail, error.code, error.status)
    except TeamcenterConfigurationError:
        return integration_error("Teamcenter is not configured.", "TEAMCENTER_NOT_CONFIGURED", 503)
    except TeamcenterAuthenticationError:
        return integration_error("Teamcenter authentication failed.", "TEAMCENTER_AUTH_FAILED", 502)
    except (TeamcenterConnectionError, TeamcenterProtocolError, TeamcenterServiceError) as error:
        LOGGER.warning("Teamcenter operation failed: %s", type(error).__name__)
        return integration_error(*public_failure(error), response_status=502)
    except ValueError:
        return integration_error("Invalid Teamcenter operation parameters.", ErrorCodes.VALIDATION_ERROR, 400)


def integration_error(detail: str, code: str, response_status: int):
    """Return a standardized integration error response."""
    return error_response(detail, code, response_status=response_status)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def status_view(request):
    """Return non-secret Teamcenter configuration status."""
    return Response(integration_status())


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def probe(request):
    """Authenticate and report whether Teamcenter is reachable."""
    return execute(request, lambda client: {
        "connected": True,
        "service_root": client.config.service_root,
        "server_version": client.server_version(),
    })


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def document_issue(request):
    """Return just the displayed revision hits for one Active Workspace page."""
    values = validate(DocumentIssueSerializer, request.data)
    project_slug = values.pop("project_slug", None)
    number = values["document_number"]
    if project_slug is not None and not dashboard_can_search_document(
        request.user, number, number, project_slug, provider="teamcenter",
    ):
        return error_response("Document check is unavailable.", "PROJECT_ROLE_REQUIRED", response_status=403)
    return execute(request, lambda client: document_issues(client, **values))


@api_view(["GET"])
@permission_classes([IsAdminUser])
def saved_queries(request):
    """Return saved queries visible to the connected user."""
    return execute(request, lambda client: client.find_saved_queries())


@api_view(["POST"])
@permission_classes([IsAdminUser])
def workflow_status(request):
    reference = ModelReference(**validate(ModelReferenceSerializer, request.data))
    return execute(request, lambda client: client.get_workflow_status(reference))


@api_view(["POST"])
@permission_classes([IsAdminUser])
def download_dataset(request):
    values = validate(DownloadDatasetSerializer, request.data)
    dataset = ModelReference(**values["dataset"])
    return execute(request, lambda client: client.download_dataset(dataset, values.get("file_uid")))


@api_view(["POST"])
@permission_classes([IsAdminUser])
def search(request):
    values = validate(SearchSerializer, request.data)
    return execute(request, lambda client: client.search(**values))


@api_view(["POST"])
@permission_classes([IsAdminUser])
def get_item(request):
    values = validate(ItemSerializer, request.data)
    return execute(request, lambda client: client.get_item(**values))


@api_view(["POST"])
@permission_classes([IsAdminUser])
def where_used(request):
    values = validate(WhereUsedSerializer, request.data)
    objects = [ModelReference(**item) for item in values["objects"]]
    rule = ModelReference(values["rule_uid"], "RevisionRule") if "rule_uid" in values else None
    return execute(request, lambda client: client.where_used(objects, values["levels"], values["precise"], rule))


@api_view(["POST"])
@permission_classes([IsAdminUser])
def related(request):
    values = validate(RelatedObjectsSerializer, request.data)
    source = ModelReference(**values["object"])
    return execute(request, lambda client: related_objects(
        client, source, values["relation"], values["start"], values["limit"],
    ))


@api_view(["POST"])
@permission_classes([IsAdminUser])
def compare(request):
    values = validate(CompareObjectsSerializer, request.data)
    objects = [ModelReference(**item) for item in values["objects"]]
    return execute(request, lambda client: compare_objects(client, objects, values["properties"]))


@api_view(["POST"])
@permission_classes([IsAdminUser])
def execute_saved_query(request):
    """Execute a bounded Teamcenter saved query."""
    values = validate(ExecuteSavedQuerySerializer, request.data)
    return execute(
        request,
        lambda client: client.execute_saved_query(
            values["query_uid"], values["entries"], values["values"], values["maximum"]
        )
    )


@api_view(["POST"])
@permission_classes([IsAdminUser])
def load_objects(request):
    """Load a bounded list of Teamcenter objects."""
    values = validate(LoadObjectsSerializer, request.data)
    return execute(request, lambda client: client.load_objects(values["uids"]))


@api_view(["POST"])
@permission_classes([IsAdminUser])
def get_properties(request):
    """Read selected Teamcenter properties."""
    values = validate(GetPropertiesSerializer, request.data)
    objects = [ModelReference(**item) for item in values["objects"]]
    return execute(request, lambda client: client.get_properties(objects, values["properties"]))
