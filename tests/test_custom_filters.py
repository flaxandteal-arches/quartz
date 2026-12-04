"""Tests for the custom-filters search component and its config merge."""

import json
from unittest import mock

from django.test import RequestFactory

from arches.app.models.models import GraphModel, Node, NodeGroup, SearchComponent
from arches.app.search.elasticsearch_dsl_builder import Query
from arches_controlled_lists.models import List, ListItem, ListItemValue

from quartz.search_components.custom_filters import (
    COMPONENT_NAME,
    CustomFilters,
    effective_config,
)
from tests.base_test import ArchesTestCase

ENTERED_URI = "https://example.test/entered"
OTHER_URI = "https://example.test/other"
GRAPH_SLUG = "test_filter_graph"
NODE_ALIAS = "test_status"


class CustomFiltersTests(ArchesTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.node_list = List.objects.create(name="Test statuses")
        cls.item = cls.add_item(cls.node_list, ENTERED_URI, "Entered")
        cls.other_list = List.objects.create(name="Other statuses")
        cls.add_item(cls.other_list, OTHER_URI, "Elsewhere")
        cls.graph = GraphModel.objects.create(
            name="Test filter graph", slug=GRAPH_SLUG, isresource=True
        )
        cls.node = Node.objects.create(
            graph=cls.graph,
            nodegroup=NodeGroup.objects.create(),
            alias=NODE_ALIAS,
            name="Status",
            datatype="reference",
            istopnode=False,
            config={"controlledList": str(cls.node_list.pk)},
        )

    @staticmethod
    def add_item(item_list, uri, label):
        item = ListItem.objects.create(list=item_list, uri=uri, sortorder=0)
        ListItemValue.objects.create(
            list_item=item,
            valuetype_id="prefLabel",
            language_id="en",
            value=label,
        )
        return item

    def rule(self, rule_id, values=("Entered",), graph=GRAPH_SLUG, node=NODE_ALIAS):
        return {
            "id": rule_id,
            "label": rule_id,
            "graph": graph,
            "node": node,
            "values": list(values),
        }

    def set_overrides(self, overrides):
        SearchComponent.objects.filter(componentname=COMPONENT_NAME).update(
            config=overrides
        )

    def filters(self, request_params):
        """The filter clauses append_dsl adds, or [] when it adds none."""
        request = RequestFactory().get("/search", request_params)
        query = Query(None)
        CustomFilters(request=request, componentname=COMPONENT_NAME).append_dsl(
            {"query": query}
        )
        return query.dsl["query"].get("bool", {}).get("filter", [])

    def test_key_absent_applies_default_rule(self):
        self.set_overrides(
            {
                "rules": [self.rule("r1")],
                "defaults": {COMPONENT_NAME: ["r1"]},
            }
        )
        (clause,) = self.filters({})
        should = clause["bool"]["should"]
        self.assertEqual(
            should[0]["bool"]["must_not"],
            [{"terms": {"graph_id": [str(self.graph.pk)]}}],
        )
        self.assertEqual(should[1]["nested"]["path"], "tiles")
        self.assertEqual(
            should[1]["nested"]["query"],
            {"terms": {f"tiles.data.{self.node.pk}.uri": [ENTERED_URI]}},
        )

    def rule_should(self, **extra):
        rule = {**self.rule("r1"), **extra}
        self.set_overrides({"rules": [rule]})
        (clause,) = self.filters({COMPONENT_NAME: json.dumps(["r1"])})
        return clause["bool"]["should"]

    def test_include_all_graphs_false_matches_only_rule_graph(self):
        (should,) = self.rule_should(include_all_graphs=False)
        self.assertEqual(
            should["nested"]["query"],
            {"terms": {f"tiles.data.{self.node.pk}.uri": [ENTERED_URI]}},
        )

    def test_include_all_graphs_true_or_missing_keeps_both_clauses(self):
        for extra in ({}, {"include_all_graphs": True}):
            should = self.rule_should(**extra)
            self.assertEqual(len(should), 2)
            self.assertIn("must_not", should[0]["bool"])
            self.assertIn("nested", should[1])

    def test_empty_list_adds_no_clause(self):
        self.set_overrides(
            {"rules": [self.rule("r1")], "defaults": {COMPONENT_NAME: ["r1"]}}
        )
        self.assertEqual(self.filters({COMPONENT_NAME: "[]"}), [])

    def test_malformed_param_adds_no_clause(self):
        self.set_overrides(
            {"rules": [self.rule("r1")], "defaults": {COMPONENT_NAME: ["r1"]}}
        )
        for value in ("notjson", "5", '"r1"', '{"a": 1}'):
            self.assertEqual(self.filters({COMPONENT_NAME: value}), [], value)

    def test_unknown_id_is_ignored(self):
        self.set_overrides({"rules": [self.rule("r1")]})
        self.assertEqual(self.filters({COMPONENT_NAME: json.dumps(["nope"])}), [])

    def test_two_rules_add_two_clauses(self):
        self.set_overrides({"rules": [self.rule("r1"), self.rule("r2")]})
        self.assertEqual(
            len(self.filters({COMPONENT_NAME: json.dumps(["r1", "r2"])})), 2
        )

    def assert_warns_with_empty_uris(self, rule, field_key):
        self.set_overrides({"rules": [rule]})
        with self.assertLogs("quartz.search_components.custom_filters", "WARNING"):
            (clause,) = self.filters({COMPONENT_NAME: json.dumps([rule["id"]])})
        nested = clause["bool"]["should"][1]["nested"]["query"]
        self.assertEqual(nested, {"terms": {f"tiles.data.{field_key}.uri": []}})

    def test_unknown_slug_warns_and_matches_nothing(self):
        self.assert_warns_with_empty_uris(self.rule("r1", graph="nope"), NODE_ALIAS)

    def test_unknown_alias_warns_and_matches_nothing(self):
        self.assert_warns_with_empty_uris(self.rule("r1", node="nope"), "nope")

    def test_unknown_label_warns_and_matches_nothing(self):
        self.assert_warns_with_empty_uris(
            self.rule("r1", values=["Nope"]), self.node.pk
        )

    def test_label_in_another_list_is_not_matched(self):
        self.assert_warns_with_empty_uris(
            self.rule("r1", values=["Elsewhere"]), self.node.pk
        )

    def test_row_at_empty_config_equals_file(self):
        config = effective_config()
        self.assertEqual(
            [rule["id"] for rule in config["rules"]], ["entered-heritage-items"]
        )
        self.assertEqual(config["defaults"][COMPONENT_NAME], ["entered-heritage-items"])
        self.assertIn("lifecycle-state-filter", config["defaults"])

    def test_override_replaces_defaults_but_keeps_file_rules(self):
        self.set_overrides({"defaults": {COMPONENT_NAME: []}})
        config = effective_config()
        self.assertEqual(config["defaults"], {COMPONENT_NAME: []})
        self.assertEqual(config["rules"][0]["id"], "entered-heritage-items")
        self.assertEqual(self.filters({}), [])

    def test_null_row_config_equals_file(self):
        row = SearchComponent(config=None)
        with mock.patch.object(SearchComponent.objects, "get", return_value=row):
            config = effective_config()
        self.assertEqual(config["rules"][0]["id"], "entered-heritage-items")
        self.assertIn("lifecycle-state-filter", config["defaults"])

    def test_null_override_keys_become_empty(self):
        self.set_overrides({"rules": None, "defaults": None})
        config = effective_config()
        self.assertEqual(config["rules"], [])
        self.assertEqual(config["defaults"], {})
        self.assertEqual(self.filters({}), [])
