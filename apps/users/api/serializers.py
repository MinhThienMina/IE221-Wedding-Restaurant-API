from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from apps.users.models import User
from apps.users.services.accounts import register


class RegistrationSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "password", "email", "phone", "role"]
        read_only_fields = ["id", "role"]
        extra_kwargs = {"password": {"write_only": True, "trim_whitespace": False}}

    def validate(self, attrs):
        validate_password(attrs["password"], User(username=attrs["username"], email=attrs["email"]))
        return attrs

    def create(self, validated_data):
        return register(**validated_data)


class AccountSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "role", "is_staff", "is_active"]


class RoleSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "role", "is_staff", "is_active"]
        read_only_fields = ["id", "is_staff"]
