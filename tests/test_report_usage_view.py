"""Tests for the report-usage endpoint and the shared "node is populated" rule.

Run:
    python manage.py test tests.test_report_usage_view --settings="tests.test_settings"
"""

from http import HTTPStatus
from unittest import mock

from django.contrib.auth.models import User
from django.core.cache import caches
from django.test import override_settings
from django.test.utils import captured_stdout
from django.urls import reverse

from arches.app.models import models
from arches.app.utils.betterJSONSerializer import JSONDeserializer
from arches.app.utils.data_management.resource_graphs.importer import (
    import_graph as ResourceGraphImporter,
)

from quartz.management.commands.setup_search_filter_configs import _node_is_populated
from quartz.utils import report_usage
from tests.base_test import ArchesTestCase

DO_GRAPH_ID = "a535a235-8481-11ea-a6b9-f875a44e0e11"
EMPTY_I18N = {"en": {"value": "", "direction": "ltr"}}
FILLED_I18N = {"en": {"value": "Hall", "direction": "ltr"}}

CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"},
    "user_permission": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"},
    "report_usage": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
}


@override_settings(CACHES=CACHES)
class ReportUsageTests(ArchesTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        with captured_stdout():
            with open("tests/fixtures/resource_graphs/Digital_Object.json") as f:
                ResourceGraphImporter(
                    JSONDeserializer().deserialize(f)["graph"], overwrite_graphs=True
                )
        nodes = list(
            models.Node.objects.filter(
                graph_id=DO_GRAPH_ID, nodegroup__isnull=False
            ).order_by("nodeid")[:7]
        )
        (
            cls.filled,
            cls.blank,
            cls.null,
            cls.array,
            cls.i18n_empty,
            cls.i18n_filled,
            cls.own_only,
        ) = nodes
        cls.nodegroup = models.NodeGroup.objects.get(pk=cls.filled.nodegroup_id)
        cls.superuser = User.objects.create_superuser("ru_super", email="", password="x")
        cls.other = models.ResourceInstance.objects.create(graph_id=DO_GRAPH_ID)
        cls.resource = models.ResourceInstance.objects.create(graph_id=DO_GRAPH_ID)
        cls.tile(
            cls.other,
            {
                str(cls.filled.nodeid): "x",
                str(cls.blank.nodeid): "",
                str(cls.null.nodeid): None,
                str(cls.array.nodeid): [],
                str(cls.i18n_empty.nodeid): EMPTY_I18N,
                str(cls.i18n_filled.nodeid): FILLED_I18N,
            },
        )

    @classmethod
    def tile(cls, resource, data):
        return models.TileModel.objects.create(
            resourceinstance=resource, nodegroup=cls.nodegroup, data=data
        )

    def setUp(self):
        caches["report_usage"].clear()
        self.client.force_login(self.superuser)

    def get(self, resource=None):
        return self.client.get(reverse("report_usage", args=[(resource or self.resource).pk]))

    def aliases(self, response):
        return {node["alias"] for node in response.json()["nodes"]}

    def test_lists_only_nodes_with_a_non_empty_value(self):
        response = self.get()
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(
            self.aliases(response), {self.filled.alias, self.i18n_filled.alias}
        )
        body = response.json()
        self.assertEqual(body["graphid"], DO_GRAPH_ID)
        self.assertIn(str(self.nodegroup.pk), body["nodegroups"])
        self.assertTrue(body["cards"])

    def test_node_filled_only_on_this_resource_shows_despite_primed_cache(self):
        self.get()
        self.tile(self.resource, {str(self.own_only.nodeid): "mine"})
        self.assertIn(self.own_only.alias, self.aliases(self.get()))
        self.assertNotIn(self.own_only.alias, self.aliases(self.get(self.other)))

    def test_graph_query_runs_once_across_calls(self):
        with mock.patch.object(
            report_usage, "graph_usage", wraps=report_usage.graph_usage
        ) as graph_usage:
            self.get()
            self.get()
        self.assertEqual(graph_usage.call_count, 1)

    def test_unreadable_resource_is_403(self):
        with mock.patch(
            "quartz.views.report_usage.user_can_read_resource", return_value=False
        ):
            self.assertEqual(self.get().status_code, HTTPStatus.FORBIDDEN)

    def test_unreadable_nodegroup_is_left_out(self):
        with mock.patch(
            "quartz.views.report_usage.get_nodegroups_by_perm", return_value=[]
        ):
            body = self.get().json()
        self.assertEqual((body["nodes"], body["cards"]), ([], []))

    def test_unknown_resource_is_403_without_read_permission(self):
        url = reverse("report_usage", args=["11111111-1111-1111-1111-111111111111"])
        with mock.patch(
            "quartz.views.report_usage.user_can_read_resource", return_value=False
        ):
            self.assertEqual(self.client.get(url).status_code, HTTPStatus.FORBIDDEN)

    def test_unknown_resource_is_404(self):
        url = reverse("report_usage", args=["11111111-1111-1111-1111-111111111111"])
        self.assertEqual(self.client.get(url).status_code, HTTPStatus.NOT_FOUND)

    def test_node_is_populated_uses_the_same_rule(self):
        graph = models.GraphModel.objects.get(pk=DO_GRAPH_ID)
        self.assertTrue(_node_is_populated(graph, self.filled))
        for node in (self.blank, self.null, self.array, self.i18n_empty):
            self.assertFalse(_node_is_populated(graph, node), node.alias)
