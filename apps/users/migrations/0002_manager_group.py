from django.db import migrations


def create_manager_group(apps, schema_editor):
    group, _ = apps.get_model("auth", "Group").objects.get_or_create(name="Manager")
    content_types = apps.get_model("contenttypes", "ContentType").objects
    permissions = apps.get_model("auth", "Permission").objects
    for name in ("Hall", "MenuPackage", "ExtraService"):
        model = apps.get_model("catalog", name)
        opts = model._meta
        ct, _ = content_types.get_or_create(app_label="catalog", model=opts.model_name)
        for action in ("add", "change", "view"):
            perm, _ = permissions.get_or_create(
                content_type=ct, codename=f"{action}_{opts.model_name}",
                defaults={"name": f"Can {action} {opts.verbose_name}"},
            )
            group.permissions.add(perm)


class Migration(migrations.Migration):
    dependencies = [("users", "0001_initial"), ("catalog", "0001_initial")]
    operations = [migrations.RunPython(create_manager_group, migrations.RunPython.noop)]
