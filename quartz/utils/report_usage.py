from django.core.cache import caches
from django.db import connection

from arches.app.models.models import Node

# A node is used when some committed tile holds a number, a boolean or a non-blank string
# anywhere in its value. A localised string (members carrying "direction") counts only
# its "value"s, so blank language keys are not mistaken for data.
USED_NODES_SQL = r"""
    SELECT DISTINCT kv.key
    FROM tiles t JOIN resource_instances ri USING (resourceinstanceid)
    CROSS JOIN LATERAL jsonb_each(t.tiledata) kv
    WHERE {where}
      AND CASE WHEN kv.value @? 'lax $.*.direction'
          THEN kv.value @? 'lax $.*.value ? (@.type() == "string" && !(@ like_regex "^\\s*$"))'
          ELSE kv.value @? 'lax $.** ? (@.type() == "number" || @.type() == "boolean"
              || (@.type() == "string" && !(@ like_regex "^\\s*$")))'
      END
"""


def _used(where, param):
    with connection.cursor() as cursor:
        cursor.execute(USED_NODES_SQL.format(where=where), [param])
        node_ids = [row[0] for row in cursor.fetchall()]
    nodes = Node.objects.filter(nodeid__in=node_ids)
    return {
        "nodegroups": sorted({str(node.nodegroup_id) for node in nodes if node.nodegroup_id}),
        "nodes": sorted(str(node.nodeid) for node in nodes),
    }


def graph_usage(graphid):
    """Node and nodegroup ids holding a non-empty committed value on any resource of the graph."""
    return _used("ri.graphid = %s", str(graphid))


def resource_usage(resourceid):
    """Same as graph_usage, for one resource."""
    return _used("ri.resourceinstanceid = %s", str(resourceid))


def cached_graph_usage(graphid):
    cache = caches["report_usage"]
    usage = cache.get(str(graphid))
    if usage is None:
        usage = graph_usage(graphid)
        cache.set(str(graphid), usage)
    return usage
