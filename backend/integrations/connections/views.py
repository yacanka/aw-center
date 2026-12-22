import json
from urllib.parse import unquote

from rest_framework import serializers
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from awcenter.api_errors import error_response

from .service import PROVIDERS, ConnectionsError, can_connect, connection_status, provider_configured
from .workflows import connect, disconnect


class ConnectThrottle(SimpleRateThrottle):
    rate = "8/minute"
    scope = "personal_integration_connect"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": str(request.user.pk)}


class CredentialSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=4096, required=False, write_only=True)
    jsessionid = serializers.CharField(max_length=4096, required=False, write_only=True)

    def validate(self, attrs):
        cookie = self.context["provider"] == "docproof"
        field = "jsessionid" if cookie else "token"
        value = attrs.get(field, "")
        if (
            set(attrs) != {field}
            or set(self.initial_data) != {field}
            or not isinstance(self.initial_data[field], str)
            or not value
            or any(not 33 <= ord(character) <= 126 for character in value)
            or (cookie and any(character in value for character in ('"', ',', ';', '\\')))
        ):
            raise serializers.ValidationError("Enter a valid integration credential.")
        return {"credential": value}


class TeamcenterCredentialSerializer(serializers.Serializer):
    """Only accept the individual session cookie values, never a Cookie header."""

    jsessionid = serializers.CharField(max_length=4096, write_only=True, trim_whitespace=False)
    xsrf_token = serializers.CharField(max_length=4096, write_only=True, trim_whitespace=False)
    _csrf = serializers.CharField(max_length=4096, write_only=True, required=False, trim_whitespace=False)

    def validate(self, attrs):
        if set(self.initial_data) != set(attrs) or any(
            not isinstance(self.initial_data[key], str) or not valid_cookie(value)
            for key, value in attrs.items()
        ) or not valid_cookie(unquote(attrs["xsrf_token"])):
            raise serializers.ValidationError("Enter valid Teamcenter session cookies.")
        return {"credential": json.dumps(attrs, sort_keys=True)}


def valid_cookie(value):
    return bool(value) and all(33 <= ord(c) <= 126 and c not in ('"', ',', ';', '\\') for c in value)


class DisconnectSerializer(serializers.Serializer):
    confirm_open_allocations = serializers.BooleanField(default=False)
    connection_version = serializers.IntegerField(min_value=1, required=False)


class PersonalConnectionView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def get_throttles(self):
        return [ConnectThrottle()] if self.request.method == "POST" else []

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "no-store"
        return response

    def _provider_error(self, request, provider):
        if provider not in PROVIDERS:
            return error_response("Integration not found.", "NOT_FOUND", response_status=404)
        if request.query_params:
            return error_response("Use the request body for connection inputs.", "INVALID_INPUT")
        return None

    def get(self, request, provider):
        error = self._provider_error(request, provider)
        if error is not None:
            return error
        return Response({
            **connection_status(request.user, provider),
            "can_connect": can_connect(request.user, provider),
            "configured": provider_configured(provider),
        })

    def post(self, request, provider):
        if (error := self._provider_error(request, provider)) is not None:
            return error
        cls = TeamcenterCredentialSerializer if provider == "teamcenter" else CredentialSerializer
        serializer = cls(data=request.data, context={"provider": provider})
        serializer.is_valid(raise_exception=True)
        try:
            state = connect(request.user, provider, serializer.validated_data["credential"])
        except ConnectionsError as error:
            return error_response(error.detail, error.code, response_status=error.status)
        return Response(state, status=202 if state["state"] == "checking" else 200)

    def delete(self, request, provider):
        if (error := self._provider_error(request, provider)) is not None:
            return error
        serializer = DisconnectSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            disconnect(
                request.user, provider, confirm=serializer.validated_data["confirm_open_allocations"],
                version=serializer.validated_data.get("connection_version"),
            )
        except ConnectionsError as error:
            response = error_response(error.detail, error.code, response_status=error.status)
            response.data.update(error.extra)
            return response
        return Response(status=204)
