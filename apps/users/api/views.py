from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema, inline_serializer
from rest_framework import generics, serializers, status
from rest_framework.filters import SearchFilter
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.users.models import User
from apps.users.permissions import IsSuperAdmin
from apps.users.services.accounts import change_role
from .serializers import AccountSerializer, RegistrationSerializer, RoleSerializer


class RegisterView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        tags=["Xác thực & Tài khoản"],
        summary="Đăng ký tài khoản khách hàng",
        request=RegistrationSerializer,
        responses={
            201: inline_serializer(
                name="RegisterResponse",
                fields={"id": serializers.IntegerField(), "role": serializers.CharField()},
            )
        },
    )
    def post(self, request):
        serializer = RegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response({"id": user.pk, "role": user.role}, status=status.HTTP_201_CREATED)


@extend_schema(
    tags=["Xác thực & Tài khoản"],
    summary="Danh sách tài khoản (Super Admin)",
    parameters=[
        OpenApiParameter(
            name="role",
            type=OpenApiTypes.STR,
            location=OpenApiParameter.QUERY,
            description="Lọc theo vai trò (CUSTOMER, MANAGER, SUPER_ADMIN).",
            enum=[choice[0] for choice in User.Role.choices],
        ),
    ],
)
class AccountList(generics.ListAPIView):
    permission_classes = [IsSuperAdmin]
    queryset = User.objects.order_by("id")
    serializer_class = AccountSerializer

    filter_backends = [SearchFilter]
    search_fields = ["username", "first_name", "last_name", "email"]

    def get_queryset(self):
        qs = super().get_queryset()
        role = self.request.query_params.get("role")
        return qs.filter(role=role) if role else qs


class AccountRoleView(APIView):
    permission_classes = [IsSuperAdmin]

    @extend_schema(
        tags=["Xác thực & Tài khoản"],
        summary="Phân quyền hoặc khóa/mở tài khoản (Super Admin)",
        request=RoleSerializer,
        responses={200: RoleSerializer},
    )
    def patch(self, request, pk):
        serializer = RoleSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        if not serializer.validated_data:
            return Response({"detail": "Cần role hoặc is_active."}, status=400)
        user = change_role(pk, **serializer.validated_data)
        return Response(RoleSerializer(user).data)
