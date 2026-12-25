from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import generics, serializers
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.exceptions import TokenError
from apps.users.models import User


class ProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "first_name", "last_name", "email", "phone", "role"]
        read_only_fields = ["id", "username", "role"]


@extend_schema(tags=["Xác thực & Tài khoản"], summary="Xem hoặc cập nhật hồ sơ cá nhân")
class ProfileView(generics.RetrieveUpdateAPIView):
    serializer_class = ProfileSerializer
    http_method_names = ["get", "patch", "head", "options"]

    def get_object(self):
        return self.request.user


class PasswordInput(serializers.Serializer):
    old_password = serializers.CharField(trim_whitespace=False)
    new_password = serializers.CharField(trim_whitespace=False)


class PasswordView(APIView):
    @extend_schema(
        tags=["Xác thực & Tài khoản"],
        summary="Đổi mật khẩu tài khoản hiện tại",
        request=PasswordInput,
        responses={204: None},
    )
    def post(self, request):
        form = PasswordInput(data=request.data)
        form.is_valid(raise_exception=True)
        user = request.user
        if not user.check_password(form.validated_data["old_password"]):
            raise serializers.ValidationError({"old_password": "Mật khẩu hiện tại không đúng."})
        password = form.validated_data["new_password"]
        try:
            validate_password(password, user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"new_password": exc.messages}) from exc
        user.set_password(password)
        user.save(update_fields=["password"])
        return Response(status=204)


class LogoutView(APIView):
    @extend_schema(
        tags=["Xác thực & Tài khoản"],
        summary="Đăng xuất (thu hồi refresh token)",
        request=inline_serializer(name="LogoutInput", fields={"refresh": serializers.CharField()}),
        responses={204: None},
    )
    def post(self, request):
        raw = request.data.get("refresh")
        try:
            token = RefreshToken(raw) if isinstance(raw, str) and raw else None
            if token is None or str(token["user_id"]) != str(request.user.pk):
                raise TokenError()
            token.blacklist()
        except TokenError:
            raise serializers.ValidationError({"refresh": "Refresh token không hợp lệ."})
        return Response(status=204)
