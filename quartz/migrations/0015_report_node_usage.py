from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("quartz", "0014_custom_filters"),
    ]

    operations = [
        migrations.CreateModel(
            name="ReportNodeUsage",
            fields=[
                ("graphid", models.UUIDField(primary_key=True, serialize=False)),
                ("nodeids", models.JSONField(default=list)),
                ("generated_at", models.DateTimeField()),
            ],
        ),
    ]
