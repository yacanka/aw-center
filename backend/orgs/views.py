"""Project-scoped organization endpoints."""

from django.db import transaction
from django.db.models import Q
from django.db.models.deletion import ProtectedError
from django.forms import FileField, Form
from django.shortcuts import get_object_or_404

from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import ModelViewSet

from awcenter.file_security import EXCEL_POLICY, OOXML_WORKBOOK_POLICY, validate_request_upload
from utils.arrays import find_missing_elements

from .contact_access import access_admin, check_version, record
from .access_policy import authorized_project_ids, enabled_for_module, require_project_features, require_project_role
from .models import Panel, Person, Project, ProjectRoleAssignment, ResponsibleAssignment
from .panel_imports import (
    PanelImportColumnsMissing,
    create_panel_import_confirmation,
    execute_panel_import,
    prepare_panel_import,
    verify_panel_import_confirmation,
)
from .people_search import MAX_QUERY_LENGTH, rank_people
from .serializers import PanelSerializer, PersonSerializer, ResponsibleAssignmentSerializer


SAFE_ACTIONS = {"list", "retrieve", "assignments"}


def _locked_for_delete(request, instance):
    current = get_object_or_404(type(instance).objects.select_for_update(), pk=instance.pk)
    version = request.query_params.get("version", request.data.get("version", instance.version))
    check_version(current.version, version)
    return current


def _require_directory_manager(user):
    if not access_admin(user) and not user.has_perm("orgs.manage_people_directory"):
        raise PermissionDenied(detail={
            "detail": "Global people-directory permission is required.",
            "code": "PEOPLE_DIRECTORY_PERMISSION_REQUIRED",
        })


def _require_directory_project_role(user, minimum_role):
    # The records are shared. Authorize this route only when an existing project route
    # would allow the same operation for at least one enabled organization project.
    projects = (
        enabled_for_module("organization") if access_admin(user)
        else authorized_project_ids(user, "organization", minimum_role)
    )
    if not projects.exists():
        raise PermissionDenied(detail={
            "detail": "You do not have the required project role.",
            "code": "PROJECT_ROLE_REQUIRED",
        })


class PanelInUse(APIException):
    """Report the data-integrity conflict instead of leaking it as a server error."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "PANEL_IN_USE"


class ProjectOrganizationMixin:
    """Resolve one enabled project and apply the canonical organization role."""

    permission_classes = [IsAuthenticated]
    project = None

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.project = get_object_or_404(
            Project,
            slug=kwargs["project_slug"],
            enabled=True,
        )
        if access_admin(request.user) and self.project.module_links.filter(domain="certification").exists():
            return
        required_role = (
            ProjectRoleAssignment.Role.VIEWER
            if getattr(self, "action", None) in SAFE_ACTIONS
            else ProjectRoleAssignment.Role.MANAGER
        )
        require_project_role(
            request.user,
            self.project,
            ProjectRoleAssignment.Domain.ORGANIZATION,
            required_role,
        )

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["project"] = self.project
        return context


class PanelViewSet(ProjectOrganizationMixin, ModelViewSet):
    serializer_class = PanelSerializer

    def get_queryset(self):
        return Panel.objects.filter(project=self.project).select_related("project").prefetch_related("ata_chapters")

    def perform_create(self, serializer):
        serializer.save(project=self.project)

    def perform_destroy(self, instance):
        try:
            with transaction.atomic():
                record(instance.project, self.request.user, "panel_removed", panel=instance.pk)
                instance.delete()
        except ProtectedError as error:
            raise PanelInUse(
                "This panel is used by compliance documents or a pending cover page number allocation."
            ) from error


class PanelImportPreviewView(ProjectOrganizationMixin, APIView):
    """Inspect a panel workbook without changing project data."""

    def post(self, request, project_slug):
        require_project_features(self.project, "certification", "office")
        uploaded_file = validate_request_upload(request, "file", OOXML_WORKBOOK_POLICY)
        plan = prepare_panel_import(uploaded_file, self.project)
        if plan.mapping["missing_columns"]:
            missing = ", ".join(plan.mapping["missing_columns"])
            raise PanelImportColumnsMissing(
                f"Missing required Excel columns: {missing}."
            )
        return Response(
            {
                **plan.mapping,
                **plan.counts,
                "invalid_panels": list(plan.errors),
                "confirmation_token": create_panel_import_confirmation(
                    uploaded_file,
                    request.user,
                    self.project,
                    plan,
                ),
                "database_state_protected": True,
            }
        )


class PanelImportConfirmView(ProjectOrganizationMixin, APIView):
    """Apply only the exact panel workbook reviewed in preview."""

    def post(self, request, project_slug):
        require_project_features(self.project, "certification", "office")
        uploaded_file = validate_request_upload(request, "file", OOXML_WORKBOOK_POLICY)
        fingerprint = verify_panel_import_confirmation(
            request.data.get("confirmation_token"),
            uploaded_file,
            request.user,
            self.project,
        )
        plan = execute_panel_import(uploaded_file, self.project, fingerprint)
        return Response(
            {
                "detail": "Panel import completed.",
                "code": "PANEL_IMPORT_COMPLETED",
                **plan.counts,
                "invalid_panels": list(plan.errors),
            },
            status=status.HTTP_201_CREATED,
        )


class ResponsibleAssignmentViewSet(ProjectOrganizationMixin, ModelViewSet):
    serializer_class = ResponsibleAssignmentSerializer

    @transaction.atomic
    def perform_create(self, serializer):
        item = serializer.save(project=self.project)
        record(self.project, self.request.user, "assignment_created", assignment=item.pk, person=item.person_id)

    @transaction.atomic
    def perform_update(self, serializer):
        item = serializer.save()
        record(self.project, self.request.user, "assignment_changed", assignment=item.pk, person=item.person_id)

    @transaction.atomic
    def perform_destroy(self, instance):
        item = _locked_for_delete(self.request, instance)
        record(self.project, self.request.user, "assignment_removed", assignment=item.pk, person=item.person_id)
        item.delete()

    def get_queryset(self):
        queryset = ResponsibleAssignment.objects.filter(
            project=self.project
        ).select_related("panel", "panel__project", "person", "ata_chapter")
        panel = self.request.query_params.get("panel")
        if panel:
            queryset = queryset.filter(
                Q(ata_chapter__ata__iexact=panel) |
                Q(ata_chapter__isnull=True, panel__ata_chapters__ata__iexact=panel),
            ).distinct()
        panel_id = self.request.query_params.get("panel_id")
        if panel_id:
            panel_id = serializers.IntegerField(min_value=1).run_validation(panel_id)
            queryset = queryset.filter(panel_id=panel_id)
        return queryset


class PeopleDirectoryViewSet(ModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = PersonSerializer

    def get_queryset(self):
        queryset = Person.objects.select_related("user").order_by("name", "person_id")
        for field in ("person_id", "name", "email"):
            value = self.request.query_params.get(field)
            if value:
                queryset = queryset.filter(**{f"{field}__icontains": value})
        return queryset

    @action(detail=True, methods=["get"])
    def assignments(self, request, **kwargs):
        person = self.get_object()
        projects = authorized_project_ids(request.user, ProjectRoleAssignment.Domain.ORGANIZATION, ProjectRoleAssignment.Role.VIEWER)
        queryset = person.responsible_assignments.select_related("project", "panel", "ata_chapter")
        if not access_admin(request.user):
            queryset = queryset.filter(project_id__in=projects)
        page = self.paginate_queryset(queryset)
        return self.get_paginated_response([{
            "id": assignment.pk, "version": assignment.version, "project": assignment.project.slug,
            "project_name": assignment.project.name, "panel": assignment.panel_id,
            "panel_name": assignment.panel.name if assignment.panel_id else "", "role": assignment.responsibility_role,
            "ata_chapter": assignment.ata_chapter_id, "panel_ata": assignment.ata_chapter.ata if assignment.ata_chapter_id else "",
        } for assignment in page])

    def perform_create(self, serializer):
        _require_directory_manager(self.request.user)
        serializer.save()

    def perform_update(self, serializer):
        _require_directory_manager(self.request.user)
        serializer.save()

    @transaction.atomic
    def perform_destroy(self, instance):
        _require_directory_manager(self.request.user)
        try:
            _locked_for_delete(self.request, instance).delete()
        except ProtectedError as error:
            raise ValidationError(
                {"person": "Remove this person's assignments before deleting them."}
            ) from error

    def list(self, request, *args, **kwargs):
        search_text = request.query_params.get("search", "").strip()
        if not search_text:
            return super().list(request, *args, **kwargs)
        if len(search_text) > MAX_QUERY_LENGTH:
            raise ValidationError({"search": "Search text must not exceed 100 characters."})
        people = rank_people(self.get_queryset(), search_text)
        page = self.paginate_queryset(people)
        return self.get_paginated_response(
            self.get_serializer(page, many=True).data
        )


class PersonViewSet(ProjectOrganizationMixin, PeopleDirectoryViewSet):
    """Keep project-scoped people lookups available to assignment forms."""


class SharedPeopleViewSet(PeopleDirectoryViewSet):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        role = "viewer" if self.action in SAFE_ACTIONS else "manager"
        _require_directory_project_role(request.user, role)


class UploadForm(Form):
    file = FileField()


class UploadPeople(APIView):
    permission_classes = [IsAuthenticated]
    reference_columns = ("Person ID", "Name", "Email")

    def post(self, request, project_slug=None):
        if project_slug is None:
            _require_directory_project_role(request.user, "manager")
        else:
            project = get_object_or_404(enabled_for_module("organization"), slug=project_slug)
            if not access_admin(request.user):
                require_project_role(request.user, project, "organization", "manager")
            require_project_features(project, "certification", "office")
        _require_directory_manager(request.user)

        excel_file = validate_request_upload(request, "file", EXCEL_POLICY)
        form = UploadForm(request.POST, request.FILES)
        if not form.is_valid():
            raise ValidationError({"file": "A valid Excel workbook is required."})

        import pandas as pd

        dataframe = pd.read_excel(excel_file).fillna("")
        missing = find_missing_elements(
            dataframe.columns,
            self.reference_columns,
            ignore_case=True,
        )
        if missing:
            raise ValidationError({"columns": f"Missing columns: {missing}"})
        dataframe.columns = [
            str(column).strip().lower().replace(" ", "_")
            for column in dataframe.columns
        ]

        preview = request.data.get("preview") == "true"
        errors = []
        with transaction.atomic():
            for row_number, row in dataframe.iterrows():
                serializer = PersonSerializer(data=row.to_dict())
                if serializer.is_valid():
                    serializer.save()
                else:
                    errors.append(
                        {"row": int(row_number) + 2, "errors": serializer.errors}
                    )
            if preview:
                transaction.set_rollback(True)
        return Response(
            {
                "accepted_count": len(dataframe) - len(errors),
                "rejected_count": len(errors),
                "detail": "People directory preview." if preview else "People directory import completed.",
                "code": "PEOPLE_IMPORT_PREVIEW" if preview else "PEOPLE_IMPORT_COMPLETED",
                "rejected": errors,
            },
            status=status.HTTP_200_OK,
        )
