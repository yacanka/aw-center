import time
from collections.abc import Mapping

from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth.models import Group, Permission
from django.shortcuts import get_object_or_404
from django.db import transaction
from django.db.models import Prefetch, Q
from django.db.models.deletion import ProtectedError
from orgs.models import ProjectRoleAssignment, ResponsibleAssignment
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .dashboard_role import is_dashboard_user
from .permissions import GroupPermission, UserPermission
from .models import get_user_preferences
from .role_changes import role_for_write, role_impact, role_version
from .password_reset_notifications import pad_password_reset_response
from .throttles import (
    PasswordResetAccountThrottle,
    PasswordResetAddressThrottle,
    PasswordResetCapabilityThrottle,
    PasswordResetConfirmAddressThrottle,
)
from awcenter.pagination import paginated_response
from .serializers import (
    PasswordChangeSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    GroupSerializer,
    PermissionSerializer,
    UserPreferencesSerializer,
    UserProfileSerializer,
    UserAdministrationSerializer,
)

User = get_user_model()


class UserHasProtectedRecords(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "USER_HAS_PROTECTED_RECORDS"
    default_detail = (
        "This account has protected audit records and cannot be deleted. "
        "Ask a superuser to deactivate it instead."
    )


class UserProfileView(APIView):
    """Update only the authenticated user's own profile; session CSRF applies."""

    permission_classes = [IsAuthenticated]

    def patch(self, request):
        serializer = UserProfileSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class UserView(APIView):
    def get_permissions(self):
        return [IsAuthenticated(), UserPermission()]

    def _user_queryset(self):
        return User.objects.select_related("preferences", "directory_person").prefetch_related(
            Prefetch("directory_person__responsible_assignments",
                     queryset=ResponsibleAssignment.objects.select_related("project")),
            "user_permissions__content_type",
            "groups__permissions__content_type",
            Prefetch("project_role_assignments", queryset=ProjectRoleAssignment.objects.select_related("project")),
            Prefetch("groups__project_role_assignments", queryset=ProjectRoleAssignment.objects.select_related("project")),
        )

    def get(self, request, pk=None):
        if pk:
            user = get_object_or_404(self._user_queryset(), pk=pk)
            serializer = UserAdministrationSerializer(user, context={"request": request})
            return Response(serializer.data)

        users = self._user_queryset().order_by("id")
        search = request.query_params.get("search", "").strip()[:200]
        if search:
            users = users.filter(Q(username__icontains=search) | Q(email__icontains=search)
                                 | Q(first_name__icontains=search) | Q(last_name__icontains=search))
        account = request.query_params.get("account")
        if account == "active":
            users = users.filter(is_active=True)
        elif account == "inactive":
            users = users.filter(is_active=False)
        elif account == "admin":
            users = users.filter(Q(is_staff=True) | Q(is_superuser=True))
        first_name = request.query_params.get("first_name")
        last_name = request.query_params.get("last_name")
        username = request.query_params.get("username")
        email = request.query_params.get("email")
        if first_name:
            users = users.filter(first_name__icontains=first_name)
        if last_name:
            users = users.filter(last_name__icontains=last_name)
        if username:
            users = users.filter(username__icontains=username)
        if email:
            users = users.filter(email__icontains=email)
        return paginated_response(request, users, UserAdministrationSerializer)

    def post(self, request):
        serializer = UserAdministrationSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @transaction.atomic
    def put(self, request, pk):
        user = get_object_or_404(self._user_queryset().select_for_update(of=("self",)), pk=pk)
        serializer = UserAdministrationSerializer(user, data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    @transaction.atomic
    def patch(self, request, pk):
        user = get_object_or_404(self._user_queryset().select_for_update(of=("self",)), pk=pk)
        serializer = UserAdministrationSerializer(user, data=request.data, partial=True, context={"request": request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    @transaction.atomic
    def delete(self, request, pk):
        user = get_object_or_404(self._user_queryset().select_for_update(of=("self",)), pk=pk)
        if user.pk == request.user.pk or user.is_superuser:
            raise ValidationError({"detail": "You cannot delete yourself or a superuser."})
        if user.is_staff and not request.user.is_superuser:
            raise PermissionDenied("Only superusers can delete administrators.")
        try:
            user.delete()
        except ProtectedError as error:
            raise UserHasProtectedRecords() from error
        return Response("User deleted.", status=status.HTTP_204_NO_CONTENT)


class GroupView(APIView):
    permission_classes = [IsAuthenticated, GroupPermission]

    def _group_queryset(self):
        return Group.objects.prefetch_related("permissions__content_type")

    def _role_details(self, group, actor):
        data = GroupSerializer(group).data
        if actor.is_superuser:
            data.update(version=role_version(group), **role_impact(group))
        return data

    def get(self, request, pk=None):
        if pk:
            group = get_object_or_404(self._group_queryset(), pk=pk)
            return Response(self._role_details(group, request.user))

        groups = self._group_queryset().order_by("name")
        name = request.query_params.get("name")
        if name:
            groups = groups.filter(name__icontains=name)
        return paginated_response(request, groups, GroupSerializer)

    def post(self, request):
        serializer = GroupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        group = serializer.save()
        return Response(self._role_details(group, request.user), status=status.HTTP_201_CREATED)

    @transaction.atomic
    def patch(self, request, pk):
        group = role_for_write(pk, request.data.get("version"))
        serializer = GroupSerializer(group, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        group = serializer.save()
        return Response(self._role_details(group, request.user), status=status.HTTP_200_OK)

    @transaction.atomic
    def delete(self, request, pk):
        group = role_for_write(pk, request.data.get("version"))
        group.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


PUBLIC_ENDPOINTS = {
    "SessionView": "Public session bootstrap/login endpoint with explicit CSRF protection.",
    "PasswordResetRequestAPIView": "Public request endpoint; response does not reveal account existence.",
    "PasswordResetConfirmAPIView": "Public confirmation endpoint; uid and token prove reset authorization.",
    "InvitationInspectView": "Public token inspection; the high-entropy token proves access.",
    "InvitationAcceptView": "Public single-use account creation authorized by a locked invitation.",
}


class PasswordChangeView(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request):
        # Authentication can precede another password change or account deactivation.
        # Validate against the locked current row, never the request's stale snapshot.
        request.user = get_object_or_404(
            User.objects.select_for_update(), pk=request.user.pk, is_active=True,
        )
        serializer = PasswordChangeSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)

        user = request.user
        user.set_password(serializer.validated_data["new_password"])
        user.save(update_fields=["password"])
        update_session_auth_hash(request, user)

        return Response({"message": "Password is updated successfully."}, status=status.HTTP_200_OK)


class PermissionListView(APIView):
    permission_classes = [IsAuthenticated, UserPermission]

    def get(self, request):
        permissions = Permission.objects.select_related("content_type").order_by("content_type__app_label", "codename")
        return paginated_response(request, permissions, PermissionSerializer)


class UserPreferencesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        serializer = UserPreferencesSerializer(get_user_preferences(request.user))
        return Response(serializer.data)

    def put(self, request):
        serializer = UserPreferencesSerializer(request.user.preferences, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def patch(self, request):
        if (is_dashboard_user(request.user) and isinstance(request.data, Mapping)
                and set(request.data) - {"theme"}):
            raise PermissionDenied("Dashboard User can only update the theme preference.")
        serializer = UserPreferencesSerializer(request.user.preferences, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)


class ResetPreferencesView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        from .preference_service import reset_appearance
        serializer = UserPreferencesSerializer(reset_appearance(request.user))
        return Response({
            "message": "Preferences reset to defaults",
            "preferences": serializer.data,
        })


class PasswordResetRequestAPIView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [PasswordResetAddressThrottle, PasswordResetAccountThrottle]

    def post(self, request):
        started_at = time.monotonic()
        try:
            serializer = PasswordResetRequestSerializer(data=request.data, context={"request": request})
            serializer.is_valid(raise_exception=True)
            serializer.save()
            return Response(
                {"detail": "If the email is registered, a link has been sent."},
                status=status.HTTP_200_OK,
            )
        finally:
            pad_password_reset_response(started_at)


class PasswordResetConfirmAPIView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [
        PasswordResetConfirmAddressThrottle,
        PasswordResetCapabilityThrottle,
    ]

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({"detail": "Password updated."}, status=status.HTTP_200_OK)
