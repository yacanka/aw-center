"""Authenticated, owner-scoped comparison entry points."""

from dataclasses import asdict
from datetime import timedelta
from functools import wraps
import json
from uuid import UUID

from django.conf import settings
from django.core.files import File
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import APIException
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from awcenter.api_errors import error_response
from awcenter.file_security import validate_request_upload
from awcenter.private_files import open_verified_private_file, PrivateFileIntegrityError
from jobs.api import job_creation_response
from jobs.models import Job, JobStatus
from jobs.services import create_job, require_idempotency_key

from .contracts import CompareError, MAX_COLUMNS, PRESETS, resolve_options
from .packaging import INPUT_POLICY, create_package


class InspectionUnavailable(APIException):
    status_code = 409
    default_code = 'COMPARE_ARTIFACT_UNAVAILABLE'


def comparison_errors(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        try:
            return view(*args, **kwargs)
        except CompareError as error:
            return error_response(error.detail, error.code, response_status=400)
    return wrapped


def parameters(request):
    value = request.data.get('parameters', {})
    try:
        value = json.loads(value) if isinstance(value, str) else value
    except (ValueError, TypeError, RecursionError) as error:
        raise CompareError('The comparison settings could not be read as JSON.') from error
    if not isinstance(value, dict):
        raise CompareError('The comparison settings must be submitted as one object.')
    return value


def owned_inspection(request, identifier):
    try:
        identifier = UUID(str(identifier))
    except ValueError as error:
        raise CompareError('The inspection identifier is invalid. Inspect the two tables again.') from error
    cutoff = timezone.now() - timedelta(days=settings.JOB_ARTIFACT_RETENTION_DAYS)
    return get_object_or_404(Job, pk=identifier, owner=request.user, kind='comparison.inspect',
                             status=JobStatus.SUCCEEDED, completed_at__gte=cutoff)


def _open_inspection_file(file, digest, description):
    try:
        return open_verified_private_file(file, digest)
    except FileNotFoundError as error:
        raise InspectionUnavailable(f'The stored {description} is missing.') from error
    except PrivateFileIntegrityError as error:
        raise InspectionUnavailable(f'The stored {description} could not be verified.') from error


def inspection_data(job):
    with _open_inspection_file(job.output_file, job.output_sha256, 'table inspection result') as handle:
        return json.load(handle)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def presets(request):
    return Response({'presets': [{'id': key, **value} for key, value in PRESETS.items()], 'default': 'balanced'})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
@comparison_errors
def inspection_detail(request, job_id):
    return Response(inspection_data(owned_inspection(request, job_id)))


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@comparison_errors
def create_inspection(request):
    return enqueue(request, inspection=True)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@comparison_errors
def create_comparison(request):
    return enqueue(request, inspection=False)


def enqueue(request, *, inspection):
    key = require_idempotency_key(request.headers.get('Idempotency-Key', ''))
    supplied = parameters(request)
    source_id = request.data.get('inspection_id')
    if source_id:
        source = owned_inspection(request, source_id)
        inspected = inspection_data(source)
        merged = {**inspected['options'], **supplied}
        options = resolve_options(merged, 'excel')
        selection = supplied.get('selection', inspected['selection']) if inspection else inspected['selection']
        if not inspection:
            validate_inspection_options(inspected, options, supplied)
        with _open_inspection_file(source.input_file, source.input_sha256, 'workbook pair') as handle:
            return persist(request, File(handle, name='comparison.zip'), 'excel', options, selection, inspection, key, source)
    first = validate_request_upload(request, 'first', INPUT_POLICY)
    second = validate_request_upload(request, 'second', INPUT_POLICY)
    package, family = create_package(first, second)
    if inspection and family != 'excel':
        raise CompareError('Inspection is only required for Excel workbooks.')
    if not inspection and family == 'excel':
        raise CompareError('Inspect the Excel tables before comparing them.', 'COMPARE_INSPECTION_REQUIRED')
    options = resolve_options(supplied, family)
    return persist(request, package, family, options, supplied.get('selection', {}), inspection, key)


def validate_inspection_options(inspected, options, supplied):
    if inspected['matching']['requires_input']:
        raise CompareError(inspected['matching']['reason'], 'COMPARE_MATCHING_REQUIRED')
    previous = inspected['options']
    changed_thresholds = any(getattr(options, name) != previous[name] for name in ('equal_ratio', 'weak_equal_ratio'))
    if changed_thresholds or 'selection' in supplied:
        raise CompareError('Inspect the tables again after changing matching settings.', 'COMPARE_INSPECTION_REQUIRED')


def persist(request, package, family, options, selection, inspection, key, source=None):
    validate_selection(selection)
    job, created = create_job(owner=request.user, kind='comparison.inspect' if inspection else 'comparison.compare',
        title='Inspect comparison tables' if inspection else 'Compare files',
        parameters={'family': family, 'options': asdict(options), 'selection': selection},
        uploaded_file=package, idempotency_key=key, request_id=getattr(request, 'request_id', ''), source_job=source)
    return job_creation_response(job, created)


def validate_selection(selection):
    if not isinstance(selection, dict):
        raise CompareError('The worksheet and column selections must be submitted together as one object.')
    # Bound JSON independently from the upload body and avoid persisting arbitrary
    # browser state. Detailed column validation happens against the parsed tables.
    if set(selection) - {'first', 'second', 'columns', 'matching'}:
        raise CompareError('The selection includes unsupported table settings. Inspect the two tables again.')
    if len(json.dumps(selection)) > 16000:
        raise CompareError('The table settings exceed the 16,000-character limit.')
    _validate_table(selection.get('first', {}), 'old')
    _validate_table(selection.get('second', {}), 'new')
    _validate_matching(selection.get('matching', {}))
    _validate_columns(selection.get('columns', []))


def _validate_table(table, side):
    if not isinstance(table, dict) or set(table) - {'sheet', 'header_row'}:
        raise CompareError(f'Only the worksheet and header row can be selected for the {side} table.')
    if 'sheet' in table and (not isinstance(table['sheet'], str) or not 1 <= len(table['sheet']) <= 31):
        raise CompareError(f'The worksheet name for the {side} table must contain 1 to 31 characters.')
    if 'header_row' in table and (type(table['header_row']) is not int or not 1 <= table['header_row'] <= 20):
        raise CompareError(f'Select a header row from rows 1–20 of the {side} table.')


def _validate_matching(matching):
    if not isinstance(matching, dict) or set(matching) - {'mode', 'keys'}:
        raise CompareError('The row matching settings can include only the matching method and identity columns.')
    if matching.get('mode', 'auto') not in ('auto', 'keys', 'position'):
        raise CompareError('Match rows using Automatic suggestion, Identity columns or Row order.')
    keys = matching.get('keys', [])
    if not isinstance(keys, list) or len(keys) > 3 or any(type(v) is not int or not 0 <= v < MAX_COLUMNS for v in keys):
        raise CompareError(f'Select up to three identity columns from the first {MAX_COLUMNS} columns.')


def _validate_columns(columns):
    if not isinstance(columns, list) or len(columns) > MAX_COLUMNS:
        raise CompareError(f'Select at most {MAX_COLUMNS} pairs of old and new columns.')
    for number, pair in enumerate(columns, 1):
        if (not isinstance(pair, list) or len(pair) != 2
                or any(type(value) is not int or not 0 <= value < MAX_COLUMNS for value in pair)):
            raise CompareError(f'Column mapping {number} needs one column from each table.')
