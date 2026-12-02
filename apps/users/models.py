from django.contrib.auth.models import AbstractUser, Group, UserManager
from django.db import models, transaction


class AccountManager(UserManager):
    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields["role"] = "SUPER_ADMIN"
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    class Role(models.TextChoices):
        CUSTOMER = "CUSTOMER", "Khách hàng"
        MANAGER = "MANAGER", "Quản lý"
        SUPER_ADMIN = "SUPER_ADMIN", "Super Admin"

    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=20)
    role = models.CharField(max_length=20, choices=Role, default=Role.CUSTOMER)
    REQUIRED_FIELDS = ["email", "phone"]
    objects = AccountManager()

    @transaction.atomic
    def save(self, *args, **kwargs):
        fields = kwargs.get("update_fields")
        if fields is not None and "role" not in fields:
            return super().save(*args, **kwargs)
        self.is_staff = self.role != self.Role.CUSTOMER
        self.is_superuser = self.role == self.Role.SUPER_ADMIN
        if fields is not None:
            kwargs["update_fields"] = set(fields) | {"is_staff", "is_superuser"}
        super().save(*args, **kwargs)
        group = Group.objects.get(name="Manager")
        if self.role == self.Role.MANAGER:
            self.groups.add(group)
        else:
            self.groups.remove(group)
