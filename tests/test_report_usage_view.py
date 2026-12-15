"""Tests for the report-usage endpoint and the shared "node is populated" rule.

Run:
    python manage.py test tests.test_report_usage_view --settings="tests.test_settings"
"""

from http import HTTPStatus
from unittest import mock

from django.contrib.auth.models import User
from django.core.management import call_command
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
        cls.superuser = User.objects.create_superuser(
            "ru_super", email="", password="x"
        )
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
        self.client.force_login(self.superuser)

    def get(self, resource=None):
        return self.client.get(
            reverse("report_usage", args=[(resource or self.resource).pk])
        )

    def aliases(self, response):
        return {node["alias"] for node in response.json()["nodes"]}

    def generate(self):
        with captured_stdout():
            call_command("setup_report_usage")

    def test_lists_only_nodes_with_a_non_empty_value(self):
        self.generate()
        response = self.get()
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(
            self.aliases(response), {self.filled.alias, self.i18n_filled.alias}
        )
        body = response.json()
        self.assertEqual(body["graphid"], DO_GRAPH_ID)
        self.assertTrue(body["generated_at"])
        self.assertIn(str(self.nodegroup.pk), body["nodegroups"])
        self.assertTrue(body["cards"])

    def test_command_stores_used_nodes_and_respects_graph_filter(self):
        with captured_stdout():
            call_command("setup_report_usage", graph="no such graph")
        self.assertFalse(report_usage.ReportNodeUsage.objects.exists())
        with captured_stdout():
            call_command("setup_report_usage", graph="Digital Object")
        row = report_usage.ReportNodeUsage.objects.get(pk=DO_GRAPH_ID)
        self.assertEqual(
            set(row.nodeids), {str(self.filled.nodeid), str(self.i18n_filled.nodeid)}
        )

    def test_before_generation_returns_only_own_nodes_and_null_date(self):
        self.tile(self.resource, {str(self.own_only.nodeid): "mine"})
        body = self.get().json()
        self.assertIsNone(body["generated_at"])
        self.assertEqual({n["alias"] for n in body["nodes"]}, {self.own_only.alias})

    def test_view_reads_the_stored_list_not_a_live_scan(self):
        self.generate()
        later = models.ResourceInstance.objects.create(graph_id=DO_GRAPH_ID)
        self.tile(later, {str(self.own_only.nodeid): "added after setup"})
        self.assertNotIn(self.own_only.alias, self.aliases(self.get()))
        self.assertIn(self.own_only.alias, self.aliases(self.get(later)))

    def test_blank_shapes_are_unused(self):
        def i18n(*values):
            return {
                lang: {"value": v, "direction": "ltr"}
                for lang, v in zip(("en", "fr"), values)
            }

        blank = [
            "  ",
            [""],
            [None],
            [{}],
            i18n("  "),
            i18n(None),
            i18n("", " "),
            [i18n("")],
            {"en": ""},
            {"url": "", "url_label": ""},
        ]
        used = [
            i18n("", "oui"),
            {"url": "http://x", "url_label": ""},
            0,
            False,
            [{"uri": "http://x/1", "labels": [{"value": ""}]}],
        ]
        nodes = list(
            models.Node.objects.filter(
                graph_id=DO_GRAPH_ID, nodegroup__isnull=False
            ).order_by("nodeid")[7 : 7 + len(blank) + len(used)]
        )
        resource = models.ResourceInstance.objects.create(graph_id=DO_GRAPH_ID)
        self.tile(resource, {str(n.nodeid): v for n, v in zip(nodes, blank + used)})
        self.assertEqual(
            set(report_usage.resource_usage(resource.pk)["nodes"]),
            {str(n.nodeid) for n in nodes[len(blank) :]},
        )

    def test_unreadable_resource_is_403(self):
        with mock.patch(
            "quartz.views.report_usage.user_can_read_resource", return_value=False
        ):
            self.assertEqual(self.get().status_code, HTTPStatus.FORBIDDEN)

    def test_unreadable_nodegroup_is_left_out(self):
        self.generate()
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
