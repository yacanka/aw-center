import logging
from django.conf import settings
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response

from awcenter.api_errors import ErrorCodes, error_response

from integrations.connections.service import ConnectionsError

from .config import integration_status
from .exceptions import (
    TeamcenterAuthenticationError,
    TeamcenterConfigurationError,
    TeamcenterConnectionError,
    TeamcenterProtocolError,
    TeamcenterServiceError,
)
from .models import ModelReference
from .operations import compare_objects, document_issues, related_objects
from .serializers import (
    CompareObjectsSerializer,
    DocumentIssueSerializer,
    ExecuteSavedQuerySerializer,
    GetPropertiesSerializer,
    ItemSerializer,
    LoadObjectsSerializer,
    RelatedObjectsSerializer,
    SearchSerializer,
    WhereUsedSerializer,
)
from .services import execute_with_client

LOGGER = logging.getLogger(__name__)


def validate(serializer_class, data):
    """Validate request data and return values or a contract response."""
    serializer = serializer_class(data=data)
    if serializer.is_valid():
        return serializer.validated_data, None
    response = error_response(
        "Invalid Teamcenter request.",
        ErrorCodes.VALIDATION_ERROR,
        errors=serializer.errors,
        response_status=status.HTTP_400_BAD_REQUEST,
    )
    return None, response


def execute(request, operation):
    """Execute a Teamcenter operation with sanitized error mapping."""
    if not settings.TEAMCENTER_BASE_URL:
        return integration_error(
            "Teamcenter is not configured.",
            "TEAMCENTER_NOT_CONFIGURED",
            503,
        )
    try:
        response = Response(execute_with_client(operation, owner=request.user))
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
        return integration_error("Teamcenter operation failed.", "TEAMCENTER_OPERATION_FAILED", 502)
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
    values, failure = validate(DocumentIssueSerializer, request.data)
    if failure:
        return failure
    return execute(request, lambda client: document_issues(client, **values))


@api_view(["GET"])
@permission_classes([IsAdminUser])
def saved_queries(request):
    """Return saved queries visible to the connected user."""
    return execute(request, lambda client: client.find_saved_queries())


@api_view(["POST"])
@permission_classes([IsAdminUser])
def search(request):
    values, failure = validate(SearchSerializer, request.data)
    if failure:
        return failure
    return execute(request, lambda client: client.search(**values))


@api_view(["POST"])
@permission_classes([IsAdminUser])
def get_item(request):
    values, failure = validate(ItemSerializer, request.data)
    if failure:
        return failure
    return execute(request, lambda client: client.get_item(**values))


@api_view(["POST"])
@permission_classes([IsAdminUser])
def where_used(request):
    values, failure = validate(WhereUsedSerializer, request.data)
    if failure:
        return failure
    objects = [ModelReference(**item) for item in values["objects"]]
    rule = ModelReference(values["rule_uid"], "RevisionRule") if "rule_uid" in values else None
    return execute(request, lambda client: client.where_used(objects, values["levels"], values["precise"], rule))


@api_view(["POST"])
@permission_classes([IsAdminUser])
def related(request):
    values, failure = validate(RelatedObjectsSerializer, request.data)
    if failure:
        return failure
    source = ModelReference(**values["object"])
    return execute(request, lambda client: related_objects(
        client, source, values["relation"], values["start"], values["limit"],
    ))


@api_view(["POST"])
@permission_classes([IsAdminUser])
def compare(request):
    values, failure = validate(CompareObjectsSerializer, request.data)
    if failure:
        return failure
    objects = [ModelReference(**item) for item in values["objects"]]
    return execute(request, lambda client: compare_objects(client, objects, values["properties"]))


@api_view(["POST"])
@permission_classes([IsAdminUser])
def execute_saved_query(request):
    """Execute a bounded Teamcenter saved query."""
    values, failure = validate(ExecuteSavedQuerySerializer, request.data)
    if failure:
        return failure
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
    values, failure = validate(LoadObjectsSerializer, request.data)
    if failure:
        return failure
    return execute(request, lambda client: client.load_objects(values["uids"]))


@api_view(["POST"])
@permission_classes([IsAdminUser])
def get_properties(request):
    """Read selected Teamcenter properties."""
    values, failure = validate(GetPropertiesSerializer, request.data)
    if failure:
        return failure
    objects = [ModelReference(**item) for item in values["objects"]]
    return execute(request, lambda client: client.get_properties(objects, values["properties"]))
