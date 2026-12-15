import time

from django.core.management.base import BaseCommand

from arches.app.models.models import GraphModel
from arches.app.models.system_settings import settings as arches_settings
from quartz.utils.report_usage import store_graph_usage


class Command(BaseCommand):
    help = (
        "Scan each resource graph's tiles and store which nodes hold data, for "
        "the report-usage endpoint. Slow on large graphs; re-run when data changes."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--graph",
            default=None,
            help="Limit to one graph (matched by slug, else name contains). "
            "Default: all resource graphs.",
        )

    def handle(self, *args, **options):
        graphs = GraphModel.objects.filter(
            isresource=True,
            slug__isnull=False,
        ).exclude(pk=arches_settings.SYSTEM_SETTINGS_RESOURCE_MODEL_ID)

        if options["graph"]:
            matched = graphs.filter(slug=options["graph"])
            if not matched.exists():
                matched = graphs.filter(name__icontains=options["graph"])
            graphs = matched

        if not graphs.exists():
            self.stderr.write(
                "No matching resource graphs found. Have you run load_package?"
            )
            return

        for graph in graphs:
            started = time.monotonic()
            row = store_graph_usage(graph.pk)
            self.stdout.write(
                f"{graph.name}: {len(row.nodeids)} used nodes "
                f"in {time.monotonic() - started:.1f}s"
            )
