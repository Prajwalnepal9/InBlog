from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_view
from rest_framework.authentication import TokenAuthentication
from rest_framework.authtoken.serializers import AuthTokenSerializer
from rest_framework.authtoken.views import ObtainAuthToken
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from ..api_serializers import APIErrorSerializer, AuthTokenResponseSerializer
from .common import api_error


class LoginRateThrottle(AnonRateThrottle):
    scope = "auth"


@extend_schema_view(
    post=extend_schema(
        request=AuthTokenSerializer,
        auth=[],
        responses={200: AuthTokenResponseSerializer, 400: APIErrorSerializer},
        operation_id="create_auth_token",
    )
)
class ThrottledObtainAuthToken(ObtainAuthToken):
    throttle_classes = [LoginRateThrottle]


@extend_schema(
    request=None,
    auth=[{"tokenAuth": []}],
    responses={
        204: OpenApiResponse(description="Authentication token revoked."),
        401: APIErrorSerializer,
    },
    operation_id="revoke_auth_token",
)
@api_view(["POST"])
@authentication_classes([TokenAuthentication])
@permission_classes([IsAuthenticated])
def token_logout(request, version=None):
    request.auth.delete()
    return Response(status=204)
