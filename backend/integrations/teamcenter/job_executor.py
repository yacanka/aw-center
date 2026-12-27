"""Durable Teamcenter external-write executor."""

import json

from django.conf import settings
from django.contrib.auth import get_user_model

from jobs.artifacts import materialize_job_input, temporary_output
from jobs.contracts import (
    JobExecutionFailure,
    JobExecutionResult,
    JobExecutionUncertain,
)
from jobs.execution import update_progress

from integrations.teamcenter.exceptions import (
    TeamcenterAuthenticationError,
    TeamcenterConfigurationError,
    TeamcenterConnectionError,
    TeamcenterProtocolError,
    TeamcenterServiceError,
    public_failure,
)
from integrations.connections.service import ConnectionsError
from .operations import build_property_updates
from .serializers import SetPropertiesSerializer
from .services import execute_with_client


def execute_set_properties(job):
    """Apply one validated batch and produce a content-free private receipt."""

    input_path = materialize_job_input(job)
    output_path = temporary_output(".json")
    result_ready = False
    try:
        if not settings.TEAMCENTER_BASE_URL:
            raise JobExecutionFailure(
                "Teamcenter is not enabled.",
                "TEAMCENTER_NOT_CONFIGURED",
            )
        payload = load_payload(input_path)
        serializer = SetPropertiesSerializer(data=payload)
        if not serializer.is_valid():
            raise JobExecutionFailure(
                "The saved Teamcenter changes no longer meet the object and property requirements.",
                "TEAMCENTER_INPUT_INVALID",
            )
        updates = build_property_updates(serializer.validated_data["updates"])
        update_progress(job.id, 20, "Teamcenter update input verified.")
        owner = get_user_model().objects.filter(pk=job.owner_id, is_active=True, is_staff=True).first()
        if owner is None:
            raise JobExecutionFailure(
                "Administrator access is required for Teamcenter writes.", "TEAMCENTER_WRITE_FORBIDDEN",
            )
        version = job.parameters.get("connection_version")
        if type(version) is not int or version < 1:
            raise JobExecutionFailure("Reconnect and submit a new update.", "INTEGRATION_CONNECTION_REQUIRED")
        try:
            execute_with_client(lambda client: client.set_properties(updates), owner=owner, expected_version=version)
        except ConnectionsError as error:
            raise JobExecutionFailure(error.detail, error.code) from error
        except (TeamcenterConnectionError, TeamcenterProtocolError, TeamcenterServiceError) as error:
            # SOA partial errors do not guarantee rollback of the other changes.
            detail, _ = public_failure(error)
            raise JobExecutionUncertain(
                f"{detail} Check each property in Teamcenter before submitting any missing changes."
            ) from error
        except TeamcenterAuthenticationError as error:
            raise JobExecutionFailure(
                "Reconnect your Teamcenter session in Integration Hub.", "TEAMCENTER_AUTH_FAILED",
            ) from error
        except TeamcenterConfigurationError as error:
            raise JobExecutionFailure(
                "Teamcenter configuration failed.",
                "TEAMCENTER_NOT_CONFIGURED",
            ) from error
        receipt = {
            "status": "completed",
            "updated_objects": len(serializer.validated_data["updates"]),
        }
        output_path.write_text(
            json.dumps(receipt, sort_keys=True, separators=(",", ":")),
            encoding="utf-8",
        )
        result_ready = True
        return JobExecutionResult(
            output_path,
            "teamcenter-update-receipt.json",
            "Teamcenter property update completed.",
            receipt,
        )
    finally:
        input_path.unlink(missing_ok=True)
        if not result_ready:
            output_path.unlink(missing_ok=True)


def load_payload(path):
    """Load one bounded JSON object from a verified private artifact."""

    if path.stat().st_size > 1024 * 1024:
        raise JobExecutionFailure(
            "The Teamcenter property update exceeds 1 MB.",
            "TEAMCENTER_INPUT_INVALID",
        )
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise JobExecutionFailure(
            "AW Center could not read the saved Teamcenter changes.", "JOB_FILE_IO_ERROR",
        ) from error
    except (ValueError, RecursionError) as error:
        raise JobExecutionFailure(
            "AW Center could not decode the saved Teamcenter changes.",
            "TEAMCENTER_INPUT_INVALID",
        ) from error
    if not isinstance(payload, dict):
        raise JobExecutionFailure(
            "The saved Teamcenter changes are missing the property update request.",
            "TEAMCENTER_INPUT_INVALID",
        )
    return payload
