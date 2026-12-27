"""Validation and safe API errors for the ECR workflow."""

from rest_framework.exceptions import APIException, ValidationError


class EcrVersionConflict(APIException):
    status_code = 409
    default_code = "ECR_VERSION_CONFLICT"
    default_detail = "The ECR workflow changed. Refresh it before continuing."


class EcrStateConflict(APIException):
    status_code = 409
    default_code = "ECR_STATE_CONFLICT"
    default_detail = "The ECR workflow is not in a state that accepts this action."


class EcrPdfInvalid(APIException):
    status_code = 422
    default_code = "ECR_PDF_INVALID"
    default_detail = "The PDF does not contain a supported ECR document."


def approved_snapshot(workflow):
    """Use frozen corrections for publication, retaining the original PDF evidence."""

    corrections = (workflow.publication_state or {}).get("corrections", {})
    return {**workflow.snapshot, **corrections}


def ecr_parent_description(snapshot, *, require_complete=False):
    """Render the bounded parent-issue description used by preflight and publication."""

    labels = (
        ("ECR number", "ecr_number"),
        ("Title", "title"),
        ("Project", "project"),
        ("Change class", "change_class"),
        ("Change type", "change_type"),
        ("Effectivity", "effectivity"),
        ("Track type", "track_type"),
        ("Record of change", "record_of_change"),
        ("Requestor", "requestor"),
        ("Originator", "originator"),
        ("ATA", "ata"),
        ("Sub-ATA", "subata"),
        ("Initiator", "initiator"),
        ("Justification", "justification"),
        ("Proposed solution", "proposed_solution"),
        ("Consequence of nonimplementation", "nonimplementation_consequence"),
        ("Impacted groups", "impacted_groups"),
    )
    description = "\n".join(f"{label}: {snapshot.get(key, '')}" for label, key in labels)
    if require_complete and len(description) > 30000:
        raise ValidationError("The reviewed ECR exceeds the 30,000-character JIRA description limit.")
    return description[:30000]


def validate_ecr_version(actual, expected) -> None:
    """Enforce optimistic concurrency for every workflow mutation."""

    if int(actual) != int(expected):
        raise EcrVersionConflict()
