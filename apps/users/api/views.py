from rest_framework import generics, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.users.models import User
from apps.users.permissions import IsSuperAdmin
from apps.users.services.accounts import change_role
from .serializers import AccountSerializer, RegistrationSerializer, RoleSerializer


class RegisterView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response({"id": user.pk, "role": user.role}, status=status.HTTP_201_CREATED)


class AccountList(generics.ListAPIView):
    permission_classes = [IsSuperAdmin]
    queryset = User.objects.order_by("id")
    serializer_class = AccountSerializer


class AccountRoleView(APIView):
    permission_classes = [IsSuperAdmin]

    def patch(self, request, pk):
        serializer = RoleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if "role" not in serializer.validated_data:
            return Response({"role": ["Bắt buộc nhập vai trò."]}, status=400)
        user = change_role(pk, serializer.validated_data["role"])
        return Response(RoleSerializer(user).data)
