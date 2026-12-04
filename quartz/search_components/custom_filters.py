import json
import logging
from pathlib import Path

from arches.app.models.models import GraphModel, Node, SearchComponent
from arches.app.search.components.base import BaseSearchFilter
from arches.app.search.elasticsearch_dsl_builder import Bool, Nested, Terms
from arches_controlled_lists.models import ListItem

logger = logging.getLogger(__name__)

COMPONENT_NAME = "custom-filters"

details = {
    "searchcomponentid": "5c7b1f0e-3a24-4d8e-9b6a-2f0d8e4a7c13",
    "name": "Custom Filters",
    "icon": "",
    "modulename": "custom_filters.py",
    "classname": "CustomFilters",
    "type": "custom-filters",
    "componentpath": "views/components/search/custom-filters",
    "componentname": COMPONENT_NAME,
    "config": {},
}


def effective_config():
    """The repo file overlaid per top-level key by the row's config; the row holds only
    overrides so the file's defaults cannot drift from the database.
    """
    file_config = json.loads(
        Path(__file__).with_name("custom_filters.json").read_text()
    )
    overrides = SearchComponent.objects.get(componentname=COMPONENT_NAME).config or {}
    config = {**file_config, **overrides}
    config["rules"] = config.get("rules") or []
    config["defaults"] = config.get("defaults") or {}
    return config


def _resolve(rule):
    """Resolves the rule's names to (graph id, node id, uris), warning for each name that fails.

    A name that fails keeps its raw name in the id slot, which matches nothing in ES.
    """
    graph = GraphModel.objects.filter(
        slug=rule["graph"], source_identifier__isnull=True
    ).first()
    if graph is None:
        logger.warning(
            "Custom filter %s: graph slug %s not found", rule["id"], rule["graph"]
        )
        return rule["graph"], rule["node"], []

    node = Node.objects.filter(graph_id=graph.pk, alias=rule["node"]).first()
    if node is None:
        logger.warning(
            "Custom filter %s: node alias %s not found in graph %s",
            rule["id"],
            rule["node"],
            rule["graph"],
        )
        return str(graph.pk), rule["node"], []

    uris = []
    for label in rule["values"]:
        item = ListItem.objects.filter(
            list_id=node.config.get("controlledList"),
            list_item_values__value=label,
        ).first()
        if item is None:
            logger.warning(
                "Custom filter %s: label %s not found in the list of node %s",
                rule["id"],
                label,
                rule["node"],
            )
        else:
            item.get_child_uris(uris=uris)
    return str(graph.pk), str(node.pk), uris


def _rule_clause(rule):
    """Matches the rule's graph holding one of its list items; with include_all_graphs, other graphs pass too."""
    graph_id, node_id, uris = _resolve(rule)
    clause = Bool()
    if rule.get("include_all_graphs", True):
        clause.should(Bool().must_not(Terms(field="graph_id", terms=[graph_id])))
    clause.should(
        Nested(
            path="tiles",
            query=Terms(field=f"tiles.data.{node_id}.uri", terms=uris),
        )
    )
    return clause


class CustomFilters(BaseSearchFilter):
    def view_data(self):
        return effective_config()

    def append_dsl(self, search_query_object, **kwargs):
        config = effective_config()
        if COMPONENT_NAME in self.request.GET:
            try:
                active_ids = json.loads(self.request.GET[COMPONENT_NAME])
            except ValueError:
                active_ids = []
            if not isinstance(active_ids, list):
                active_ids = []
        else:
            active_ids = config["defaults"].get(COMPONENT_NAME, [])

        clauses = Bool()
        for rule in config["rules"]:
            if rule["id"] in active_ids:
                clauses.filter(_rule_clause(rule))
        if not clauses.empty:
            search_query_object["query"].add_query(clauses)
