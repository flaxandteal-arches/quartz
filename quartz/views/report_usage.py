from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.views.generic import View

from arches.app.models.models import Card, Node, NodeGroup, ResourceInstance
from arches.app.utils.permission_backend import (
    get_nodegroups_by_perm,
    user_can_read_resource,
)
from arches.app.utils.response import JSONResponse
from quartz.utils.report_usage import resource_usage, stored_graph_usage


class ReportUsageView(View):
    def get(self, request, resourceid):
        if not user_can_read_resource(request.user, resourceid):
            raise PermissionDenied
        try:
            resource = ResourceInstance.objects.get(pk=resourceid)
        except ResourceInstance.DoesNotExist:
            raise Http404

        graph_node_ids, generated_at = stored_graph_usage(resource.graph_id)
        own_used = resource_usage(resourceid)
        node_ids = graph_node_ids | set(own_used["nodes"])
        nodegroup_ids = set(own_used["nodegroups"])
        nodegroup_ids |= {
            str(node.nodegroup_id)
            for node in Node.objects.filter(nodeid__in=graph_node_ids)
            if node.nodegroup_id
        }

        parents = NodeGroup.objects.in_bulk(nodegroup_ids)
        while True:
            parent_ids = {
                str(group.parentnodegroup_id)
                for group in parents.values()
                if group.parentnodegroup_id
            } - nodegroup_ids
            if not parent_ids:
                break
            nodegroup_ids |= parent_ids
            parents = NodeGroup.objects.in_bulk(parent_ids)

        readable = {
            str(pk)
            for pk in get_nodegroups_by_perm(request.user, "models.read_nodegroup")
        }
        nodegroup_ids &= readable
        nodes = Node.objects.filter(nodeid__in=node_ids, nodegroup_id__in=nodegroup_ids)
        cards = Card.objects.filter(nodegroup_id__in=nodegroup_ids)

        return JSONResponse(
            {
                "graphid": str(resource.graph_id),
                "generated_at": generated_at.isoformat() if generated_at else None,
                "nodegroups": sorted(nodegroup_ids),
                "cards": sorted({str(card.name) for card in cards}),
                "nodes": [
                    {"alias": node.alias, "name": str(node.name)} for node in nodes
                ],
            }
        )
