from django.db import connection
from django.utils import timezone

from arches.app.models.models import Node
from quartz.models import ReportNodeUsage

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
        "nodegroups": sorted(
            {str(node.nodegroup_id) for node in nodes if node.nodegroup_id}
        ),
        "nodes": sorted(str(node.nodeid) for node in nodes),
    }


def graph_usage(graphid):
    """Node and nodegroup ids holding a non-empty committed value on any resource of the graph."""
    return _used("ri.graphid = %s", str(graphid))


def resource_usage(resourceid):
    """Same as graph_usage, for one resource."""
    return _used("ri.resourceinstanceid = %s", str(resourceid))


def store_graph_usage(graphid):
    """Scan the graph's tiles and save its used node ids; returns the saved row."""
    node_ids = graph_usage(graphid)["nodes"]
    row, _ = ReportNodeUsage.objects.update_or_create(
        graphid=graphid, defaults={"nodeids": node_ids, "generated_at": timezone.now()}
    )
    return row


def stored_graph_usage(graphid):
    """(node ids, generated_at) saved by setup_report_usage, or (set(), None) if never run."""
    row = ReportNodeUsage.objects.filter(pk=graphid).first()
    if row is None:
        return set(), None
    return set(row.nodeids), row.generated_at
