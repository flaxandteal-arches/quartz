from django.db import models


class ReportNodeUsage(models.Model):
    graphid = models.UUIDField(primary_key=True)
    nodeids = models.JSONField(default=list)
    generated_at = models.DateTimeField()
