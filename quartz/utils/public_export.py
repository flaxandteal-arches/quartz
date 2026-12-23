import json
import logging
import os
from uuid import UUID

from django.db.models import Q

from arches.app.models.models import Node, ResourceXResource, TileModel
from arches.app.utils.betterJSONSerializer import JSONSerializer
from arches.app.utils.data_management.resource_graphs.exporter import (
    get_graphs_for_export,
)
from arches.app.utils.data_management.resources.formats.archesfile import (
    ArchesFileWriter,
)
from arches_controlled_lists.models import List, ListItem
from arches_controlled_lists.utils.skos import SKOSWriter
from arches_resource_version_manager.models import VersionedResource

logger = logging.getLogger(__name__)

HERITAGE_ITEM_GRAPH_ID = "076f9381-7b00-11e9-8d6b-80000b44d1d9"
PERSON_GRAPH_ID = "22477f01-1a44-11e9-b0a9-000d3ab1e588"
PERIOD_GRAPH_ID = "f9045867-8861-11ea-b06f-f875a44e0e11"
REGISTRY_GRAPH_NAME = "Registry"
VERSIONING_NODEGROUP_ID = "03d5eb66-d748-57cc-8390-5788078696d7"
VISIBILITY_LIST_ID = "63244526-1690-5cfb-af89-49bfe6667b23"
IMAGE_VISIBILITY_LIST_ID = "a0cf8836-fad3-52a5-ac18-1ef6d8982fb1"
ASSOCIATED_ACTORS_NODEGROUP_ID = "9682621d-0262-11eb-ab33-f875a44e0e11"
ACTOR_NODE_ID = "96826221-0262-11eb-8bc5-f875a44e0e11"

# Graphs that are always included as related resources without requiring a
# visibility node.  Resources in these graphs are exported whenever a primary
# resource has an outbound relation to them.
ALWAYS_VISIBLE_GRAPH_IDS = {
    PERIOD_GRAPH_ID,
}


def get_visibility_nodes():
    """Discover all nodes that use the visibility controlled list.

    Returns a list of dicts keyed by graph_id, each with node_id,
    nodegroup_id, graph_name, and alias. Node IDs and aliases vary
    per graph — the controlled list UUID is the only stable identifier.
    """
    nodes = Node.objects.filter(
        config__controlledList=VISIBILITY_LIST_ID,
    ).select_related("graph", "nodegroup")

    results = []
    for node in nodes:
        results.append(
            {
                "node_id": str(node.nodeid),
                "nodegroup_id": str(node.nodegroup_id),
                "graph_id": str(node.graph_id),
                "graph_name": str(node.graph.name),
                "alias": node.alias,
            }
        )
    return results


def get_visibility_node_for_graph(visibility_nodes, graph_id):
    """Get the visibility node info for a specific graph, or None."""
    for node in visibility_nodes:
        if node["graph_id"] == str(graph_id):
            return node
    return None


def get_visibility_uris(target_labels):
    """Look up controlled list item URIs for the given visibility labels."""
    items = ListItem.objects.filter(
        list_id=VISIBILITY_LIST_ID,
        list_item_values__value__in=target_labels,
    ).distinct()

    uris = [item.uri for item in items]
    if not uris:
        logger.warning(
            "No ListItems found for labels %s in list %s",
            target_labels,
            VISIBILITY_LIST_ID,
        )
    return uris


def get_image_visibility_uris(target_labels):
    """Look up Image Visibility controlled list item URIs for the given labels."""
    items = ListItem.objects.filter(
        list_id=IMAGE_VISIBILITY_LIST_ID,
        list_item_values__value__in=target_labels,
    ).distinct()

    uris = [item.uri for item in items]
    if not uris:
        logger.warning(
            "No ListItems found for labels %s in Image Visibility list %s",
            target_labels,
            IMAGE_VISIBILITY_LIST_ID,
        )
    return uris


def get_image_visibility_nodes():
    """Discover nodes that use the Image Visibility controlled list.

    Returns a list of dicts with node_id, nodegroup_id, graph_id, graph_name,
    alias — same shape as get_visibility_nodes() but for the image-level
    visibility (e.g. Available, Public, Main Image for Public Website).
    """
    nodes = Node.objects.filter(
        config__controlledList=IMAGE_VISIBILITY_LIST_ID,
    ).select_related("graph", "nodegroup")

    results = []
    for node in nodes:
        results.append(
            {
                "node_id": str(node.nodeid),
                "nodegroup_id": str(node.nodegroup_id),
                "graph_id": str(node.graph_id),
                "graph_name": str(node.graph.name),
                "alias": node.alias,
            }
        )
    return results


def get_visibility_uri_to_label_map():
    """Build a map of URI → lowercase label for all visibility list items."""
    uri_map = {}
    for item in ListItem.objects.filter(
        list_id=VISIBILITY_LIST_ID,
    ).prefetch_related("list_item_values"):
        for val in item.list_item_values.all():
            if val.value:
                uri_map[item.uri] = val.value.lower()
                break
    return uri_map


def build_visibility_uri_query(node_id, visibility_uris):
    """Build a Q filter matching any of the visibility URIs for a given node."""
    q = Q()
    for uri in visibility_uris:
        q |= Q(data__contains={node_id: [{"uri": uri}]})
    return q


def get_visible_draft_resource_ids(visibility_node, visibility_uris):
    """Find Draft Heritage Item resource IDs with matching visibility URIs.

    Args:
        visibility_node: dict from get_visibility_nodes() for Heritage Item graph
        visibility_uris: list of URIs to match against
    """
    uri_q = build_visibility_uri_query(visibility_node["node_id"], visibility_uris)

    return list(
        TileModel.objects.filter(
            uri_q,
            nodegroup_id=visibility_node["nodegroup_id"],
            resourceinstance__graph_id=HERITAGE_ITEM_GRAPH_ID,
            resourceinstance__resource_instance_lifecycle_state__name="Draft",
        ).values_list("resourceinstance_id", flat=True)
    )


def get_draft_visibility_labels(visibility_node, visibility_uris):
    """Build a map of Draft resource ID → visibility label (e.g. 'public', 'staging').

    Queries Draft Heritage Items that match the given visibility URIs and
    returns a dict mapping each resource ID to its visibility label.
    """
    uri_to_label = get_visibility_uri_to_label_map()
    node_id = visibility_node["node_id"]

    tiles = TileModel.objects.filter(
        nodegroup_id=visibility_node["nodegroup_id"],
        resourceinstance__graph_id=HERITAGE_ITEM_GRAPH_ID,
        resourceinstance__resource_instance_lifecycle_state__name="Draft",
    )

    result = {}
    for tile in tiles:
        node_data = tile.data.get(node_id, [])
        if isinstance(node_data, list):
            for entry in node_data:
                uri = entry.get("uri") if isinstance(entry, dict) else None
                if uri and uri in uri_to_label:
                    result[tile.resourceinstance_id] = uri_to_label[uri]
                    break
    return result


def get_final_resource_ids(draft_resource_ids, draft_labels=None):
    """Map Draft resource IDs to their Active (Final) version resource IDs.

    Args:
        draft_resource_ids: list of Draft resource instance IDs
        draft_labels: optional dict of Draft resource ID → visibility label

    Returns:
        tuple: (list of Final resource IDs, list of missing resource_group_ids,
                dict of Final resource ID → visibility label if draft_labels provided)
    """
    # Draft resource IDs → (resource_instance_id, resource_group_id)
    draft_vrs = VersionedResource.objects.filter(
        resourceinstance_id__in=draft_resource_ids,
    )
    # Build draft_id → group_id mapping
    draft_to_group = {vr.resourceinstance_id: vr.resource_group_id for vr in draft_vrs}
    group_ids = list(set(draft_to_group.values()))

    # resource_group_ids → Active (Final) resource IDs
    finals = VersionedResource.objects.filter(
        resource_group_id__in=group_ids,
        resourceinstance__resource_instance_lifecycle_state__name="Active",
    )
    found_ids = [vr.pk for vr in finals]
    found_groups = set(finals.values_list("resource_group_id", flat=True))
    missing_groups = [g for g in group_ids if g not in found_groups]

    # Map Final IDs → visibility labels via group_id
    final_labels = {}
    if draft_labels:
        group_to_label = {}
        for draft_id, label in draft_labels.items():
            if draft_id in draft_to_group:
                group_to_label[draft_to_group[draft_id]] = label
        for vr in finals:
            if vr.resource_group_id in group_to_label:
                final_labels[str(vr.pk)] = group_to_label[vr.resource_group_id]

    return found_ids, missing_groups, final_labels


def get_latest_minor_resource_ids(draft_resource_ids, draft_labels=None):
    """Map Draft resource IDs to the highest-versioned frozen version per group.

    For each resource group, finds the VersionedResource with the highest
    (major, minor, patch) among non-Draft versions — Active or Retired
    archives created by "Make a New Version". The Draft itself is excluded
    because it may contain unfrozen in-progress edits.

    Returns the same shape as get_final_resource_ids.
    """
    draft_vrs = VersionedResource.objects.filter(
        resourceinstance_id__in=draft_resource_ids,
    )
    draft_to_group = {vr.resourceinstance_id: vr.resource_group_id for vr in draft_vrs}
    group_ids = list(set(draft_to_group.values()))

    candidates = VersionedResource.objects.filter(
        resource_group_id__in=group_ids,
    ).exclude(
        resourceinstance__resource_instance_lifecycle_state__name="Draft",
    )

    best_by_group = {}
    for vr in candidates:
        key = vr.resource_group_id
        vr_version = (
            vr.major_version,
            vr.minor_version,
            getattr(vr, "patch_version", 0),
        )
        if key not in best_by_group:
            best_by_group[key] = (vr, vr_version)
        elif vr_version > best_by_group[key][1]:
            best_by_group[key] = (vr, vr_version)

    found_ids = [vr.pk for vr, _ in best_by_group.values()]
    found_groups = set(best_by_group.keys())
    missing_groups = [g for g in group_ids if g not in found_groups]

    result_labels = {}
    if draft_labels:
        group_to_label = {}
        for draft_id, label in draft_labels.items():
            if draft_id in draft_to_group:
                group_to_label[draft_to_group[draft_id]] = label
        for group_id, (vr, _) in best_by_group.items():
            if group_id in group_to_label:
                result_labels[str(vr.pk)] = group_to_label[group_id]

    return found_ids, missing_groups, result_labels


def get_visible_resource_ids(visibility_nodes, visibility_uris):
    """Find resource IDs across all graphs that have matching visibility.

    Queries every graph that has a visibility node (using the shared controlled
    list) and returns the set of resource IDs whose visibility matches.

    Only Active-lifecycle resources are considered visible — Draft resources
    have their own visibility tiles but should not be pulled in as related
    resources (the export already resolves Draft → Active for primary exports).
    """
    visible_ids = set()
    for vnode in visibility_nodes:
        uri_q = build_visibility_uri_query(vnode["node_id"], visibility_uris)
        ids = TileModel.objects.filter(
            uri_q,
            nodegroup_id=vnode["nodegroup_id"],
            resourceinstance__graph_id=vnode["graph_id"],
            resourceinstance__resource_instance_lifecycle_state__name="Active",
        ).values_list("resourceinstance_id", flat=True)
        visible_ids.update(ids)
    return visible_ids


def get_user_filtered_nodegroups(resource_ids, user):
    """Nodegroups present in the given resources' tiles that ``user`` cannot
    read — i.e. those the export writer dropped due to nodegroup permissions.

    The writer (Writer.get_tiles) keeps only tiles whose nodegroup is in
    ``get_nodegroups_by_perm(user, "models.read_nodegroup")``. This reports the
    complement for the resources being exported, so the effect of an --as-user
    whitelist is visible at a glance.

    Returns a list of {"nodegroup_id", "alias", "graph_name"} dicts, sorted by
    graph then alias. Empty when nothing was filtered (or user is None).
    """
    if user is None:
        return []

    from arches.app.utils.permission_backend import get_nodegroups_by_perm

    permitted = {
        str(ng) for ng in get_nodegroups_by_perm(user, "models.read_nodegroup")
    }
    present = {
        str(ng)
        for ng in TileModel.objects.filter(resourceinstance_id__in=resource_ids)
        .values_list("nodegroup_id", flat=True)
        .distinct()
        if ng is not None
    }
    filtered_ids = present - permitted
    if not filtered_ids:
        return []

    # Label via the grouping node (nodeid == nodegroup_id).
    labels = {
        str(nodegroup_id): {"alias": alias, "graph_name": str(graph_name)}
        for nodegroup_id, alias, graph_name in Node.objects.filter(
            nodeid__in=filtered_ids,
            source_identifier__isnull=True,
        ).values_list("nodegroup_id", "alias", "graph__name")
    }
    return sorted(
        (
            {
                "nodegroup_id": ng_id,
                "alias": labels.get(ng_id, {}).get("alias"),
                "graph_name": labels.get(ng_id, {}).get("graph_name"),
            }
            for ng_id in filtered_ids
        ),
        key=lambda d: (d["graph_name"] or "", d["alias"] or "", d["nodegroup_id"]),
    )


def get_visibility_labels_for_resources(visibility_nodes, resource_ids):
    """Map resource IDs (in any graph with a visibility node) → visibility label.

    Used to scope related resources (e.g. Digital Objects) correctly: a target
    that is only Staging-visible must not be exported with a public scope. Works
    across every graph that has a visibility node, so it is not Heritage-Item or
    lifecycle specific (unlike get_draft_visibility_labels).
    """
    uri_to_label = get_visibility_uri_to_label_map()
    result = {}
    for vnode in visibility_nodes:
        node_id = vnode["node_id"]
        tiles = TileModel.objects.filter(
            nodegroup_id=vnode["nodegroup_id"],
            resourceinstance__graph_id=vnode["graph_id"],
            resourceinstance_id__in=resource_ids,
        )
        for tile in tiles:
            node_data = tile.data.get(node_id, [])
            if isinstance(node_data, list):
                for entry in node_data:
                    uri = entry.get("uri") if isinstance(entry, dict) else None
                    if uri and uri in uri_to_label:
                        result[str(tile.resourceinstance_id)] = uri_to_label[uri]
                        break
    return result


def get_referenced_person_ids(heritage_item_ids=None):
    """Find Person resource IDs to include in the public export.

    As a temporary measure, pending reconciliation of relationships,
    this exports any Person whose resource name ends with (Architect)
    or (Builder) rather than relying on ResourceXResource lookups
    which may be incomplete.

    Returns a set of Person resource instance IDs.
    """
    from arches.app.models.models import ResourceInstance

    # The name field is an I18n_String stored as JSON (e.g. {"en": "..."}),
    # so we filter on the English value within the JSON object.
    person_ids = set(
        ResourceInstance.objects.filter(
            graph_id=PERSON_GRAPH_ID,
        )
        .filter(Q(name__en__endswith="(Architect)") | Q(name__en__endswith="(Builder)"))
        .values_list("resourceinstanceid", flat=True)
    )
    return person_ids


def get_all_period_ids():
    """Return all Period resource instance IDs."""
    from arches.app.models.models import ResourceInstance

    return set(
        ResourceInstance.objects.filter(
            graph_id=PERIOD_GRAPH_ID,
        ).values_list("resourceinstanceid", flat=True)
    )


def get_outbound_relations(
    resource_ids,
    visibility_nodes,
    visibility_uris,
    permitted_nodegroups=None,
):
    """Get outbound relations filtered to targets with matching visibility.

    Only includes tile-backed relations where the target resource belongs to a
    graph that has a visibility node AND that target's visibility matches the
    same filter used for Heritage Items.

    Relations to graphs in ALWAYS_VISIBLE_GRAPH_IDS are included without
    requiring a visibility check.  Relations to other graphs without a
    visibility node are excluded entirely.

    Args:
        resource_ids: list of source resource instance IDs
        visibility_nodes: list of visibility node dicts (from get_visibility_nodes)
        visibility_uris: list of URIs representing the chosen visibility filter
        permitted_nodegroups: optional set of nodegroup UUIDs to filter source tiles

    Returns:
        tuple: (relations list, diagnostics dict, set of visible target
                resource IDs — the related resources that passed the visibility
                filter, e.g. Public Digital Objects, suitable for exporting as
                full resources)
    """
    # Graphs that have a visibility node
    graphs_with_visibility = {n["graph_id"] for n in visibility_nodes}
    # Graphs eligible as relation targets (visibility-checked + always-visible)
    eligible_graphs = graphs_with_visibility | ALWAYS_VISIBLE_GRAPH_IDS

    filters = {
        "from_resource_id__in": resource_ids,
        "tile__isnull": False,
        "to_resource_graph_id__in": eligible_graphs,
    }
    if permitted_nodegroups is not None:
        filters["tile__nodegroup_id__in"] = permitted_nodegroups

    candidate_relations = ResourceXResource.objects.filter(**filters).only(
        "resourcexid",
        "from_resource_id",
        "from_resource_graph_id",
        "to_resource_id",
        "to_resource_graph_id",
        "relationshiptype",
        "inverserelationshiptype",
        "node_id",
        "tile_id",
        "notes",
    )

    # Find which target resources pass the visibility filter.
    # Single pass: collect target IDs and build relation dicts together to
    # avoid caching the full queryset twice.
    target_ids = set()
    raw_relations = []
    for rel in candidate_relations.iterator():
        target_ids.add(rel.to_resource_id)
        raw_relations.append(
            {
                "resourcexid": str(rel.resourcexid),
                "from_resource": str(rel.from_resource_id),
                "from_resource_graph": str(rel.from_resource_graph_id),
                "to_resource": str(rel.to_resource_id),
                "to_resource_graph": str(rel.to_resource_graph_id),
                "relationshiptype": rel.relationshiptype,
                "inverserelationshiptype": rel.inverserelationshiptype,
                "nodeid": str(rel.node_id) if rel.node_id else None,
                "tileid": str(rel.tile_id) if rel.tile_id else None,
                "notes": rel.notes or "",
            }
        )

    visible_target_ids = get_visible_resource_ids(visibility_nodes, visibility_uris)
    # Always-visible graph targets bypass the visibility check
    always_visible_target_ids = {
        UUID(rel["to_resource"])
        for rel in raw_relations
        if rel["to_resource_graph"] in ALWAYS_VISIBLE_GRAPH_IDS
    }
    allowed_target_ids = (target_ids & visible_target_ids) | always_visible_target_ids

    # Build diagnostics
    diagnostics = {
        "candidate_relations": len(raw_relations),
        "target_resources_total": len(target_ids),
        "target_resources_visible": len(allowed_target_ids),
        "target_resources_always_visible": len(always_visible_target_ids),
        "target_resources_filtered_out": len(target_ids - allowed_target_ids),
        "graphs_with_visibility_node": {
            n["graph_name"]: n["node_id"] for n in visibility_nodes
        },
        "always_visible_graph_ids": list(ALWAYS_VISIBLE_GRAPH_IDS),
    }

    # Filter to only relations targeting visible resources
    relations = [
        rel for rel in raw_relations if UUID(rel["to_resource"]) in allowed_target_ids
    ]
    del raw_relations

    return relations, diagnostics, allowed_target_ids


def get_controlled_list_ids_for_graphs(graph_ids):
    """Find all controlled list IDs referenced by reference-type nodes in the given graphs."""
    nodes = Node.objects.filter(
        graph_id__in=graph_ids,
        datatype="reference",
        config__controlledList__isnull=False,
    )
    list_ids = set()
    for node in nodes:
        cl_id = node.config.get("controlledList")
        if cl_id:
            list_ids.add(cl_id)
    return list_ids


def filter_tiles_by_visibility(resource_data, visibility_nodes, required_uris):
    """Remove tiles from image/file nodegroups that don't match the visibility filter.

    The resource-level visibility check determines which Heritage Items to
    export, but each item may have many image tiles with different visibility
    tags (e.g. "Available", "Public", "Main Image for Public Website").  This
    function strips individual tiles whose visibility references don't include
    ALL of the required URIs.  For example, an image must be tagged both
    "Available" AND "Public" to be kept.

    Mutates resource_data["tiles"] in place.  Returns the count of tiles removed.
    """
    graph_id = resource_data.get("resourceinstance", {}).get("graph_id")
    if not graph_id:
        return 0

    # Find visibility node for this resource's graph
    vnode = None
    for n in visibility_nodes:
        if n["graph_id"] == str(graph_id):
            vnode = n
            break
    if not vnode:
        return 0

    node_id = vnode["node_id"]
    nodegroup_id = vnode["nodegroup_id"]

    # Normalize URIs: strip urn:uuid: prefix for comparison since tile data
    # may use either bare UUIDs or urn:uuid:-prefixed URIs inconsistently.
    def _bare(uri):
        return uri.replace("urn:uuid:", "") if uri else uri

    required_set = {_bare(u) for u in required_uris}

    tiles = resource_data.get("tiles", [])
    kept = []
    removed = 0
    for tile in tiles:
        if tile.get("nodegroup_id") != nodegroup_id:
            kept.append(tile)
            continue

        # Check the visibility references on this tile
        vis_data = (tile.get("data") or {}).get(node_id, [])
        if not isinstance(vis_data, list):
            vis_data = [vis_data] if vis_data else []

        tile_uris = {
            _bare(entry.get("uri"))
            for entry in vis_data
            if isinstance(entry, dict) and entry.get("uri")
        }

        # Tile must have ALL required URIs (e.g. both Available AND Public)
        if required_set <= tile_uris:
            kept.append(tile)
        else:
            removed += 1

    resource_data["tiles"] = kept
    return removed


def strip_unresolvable_actor_tiles(resource_data, exported_person_ids):
    """Remove associated_actor tiles that reference Persons not in the export.

    As a temporary measure, pending reconciliation of relationships,
    this ensures Heritage Items don't reference Person resources that
    weren't included in the Person export (which is filtered by name
    suffix). Tiles in the Associated Actors nodegroup whose Actor
    resource-instance-list entries all point to non-exported Persons
    are removed entirely.

    Mutates resource_data["tiles"] in place. Returns the count of tiles removed.
    """
    exported_set = {str(pid) for pid in exported_person_ids}
    tiles = resource_data.get("tiles", [])
    kept = []
    removed = 0
    for tile in tiles:
        if str(tile.get("nodegroup_id")) != ASSOCIATED_ACTORS_NODEGROUP_ID:
            kept.append(tile)
            continue

        print("Found tile", len(exported_person_ids))
        actor_data = (tile.get("data") or {}).get(ACTOR_NODE_ID, [])
        if not isinstance(actor_data, list):
            actor_data = [actor_data] if actor_data else []

        # Keep tile only if at least one referenced Person is in the export
        has_exported_person = any(
            isinstance(entry, dict) and str(entry.get("resourceId", "")) in exported_set
            for entry in actor_data
        )
        if has_exported_person:
            kept.append(tile)
            print("Found person")
        else:
            removed += 1

    resource_data["tiles"] = kept
    return removed


def get_file_node_ids(graph_ids=None):
    """Node IDs of file-list datatype nodes (image / document uploads).

    These are the nodes that carry actual file attachments — Heritage Item
    ``images``, Digital Object ``file_content``, etc. Restrict to ``graph_ids``
    when given, otherwise return them across all graphs.
    """
    qs = Node.objects.filter(datatype="file-list", source_identifier__isnull=True)
    if graph_ids is not None:
        qs = qs.filter(graph_id__in=[str(g) for g in graph_ids])
    return {str(nid) for nid in qs.values_list("nodeid", flat=True)}


def extract_file_references(resources, file_node_ids=None):
    """Collect file references from exported resource tiles.

    Scans the already-exported business_data resources for file-list datatype
    nodes and returns the de-duplicated set of files they reference, so a
    downstream job can copy/publish exactly the media that ships with the
    package. Because it reads the exported tiles (not the DB directly), it
    honours the same permission- and visibility-filtering the export applied —
    only files on tiles that actually made it into the package are listed.

    Args:
        resources: list of resource dicts (export["business_data"]["resources"])
        file_node_ids: optional set of file-list nodeids; queried if omitted

    Returns:
        list of {"file_id", "name", "url", "resourceinstanceid", "nodeid"} dicts,
        de-duplicated by file_id (falling back to name), sorted by name.
    """
    if file_node_ids is None:
        file_node_ids = get_file_node_ids()

    seen = set()
    files = []
    for resource_data in resources:
        rid = resource_data.get("resourceinstance", {}).get("resourceinstanceid", "")
        for tile in resource_data.get("tiles", []):
            data = tile.get("data") or {}
            for node_id, value in data.items():
                if node_id not in file_node_ids or not isinstance(value, list):
                    continue
                for entry in value:
                    if not isinstance(entry, dict):
                        continue
                    file_id = entry.get("file_id")
                    name = entry.get("name")
                    key = file_id or name
                    if not key or key in seen:
                        continue
                    seen.add(key)
                    files.append(
                        {
                            "file_id": file_id,
                            "name": name,
                            "url": entry.get("url"),
                            "resourceinstanceid": rid,
                            "nodeid": node_id,
                        }
                    )
    return sorted(files, key=lambda f: (f["name"] or "", f["file_id"] or ""))


def _resolve_i18n_name(name):
    """Extract a plain string from an i18n name (dict or string)."""
    if isinstance(name, dict):
        return name.get("en", next(iter(name.values()), "Unknown"))
    return str(name)


def export_graphs_to_dir(graph_ids, dest_dir, indent=2):
    """Export graph JSON files to dest_dir/graphs/resource_models/ and write graphs.json manifest.

    Returns list of exported graph names.
    """
    graphs_dir = os.path.join(dest_dir, "graphs", "resource_models")
    os.makedirs(graphs_dir, exist_ok=True)

    graphs_data = get_graphs_for_export(graphids=[str(gid) for gid in graph_ids])
    exported = []
    manifest = {}
    for graph in graphs_data.get("graph", []):
        graph_id = str(graph.get("graphid", ""))
        graph_name = _resolve_i18n_name(graph.get("name", "Unknown"))
        safe_name = graph_name.replace("/", "-")
        filepath = os.path.join(graphs_dir, f"{safe_name}.json")
        with open(filepath, "wb") as f:
            f.write(
                JSONSerializer()
                .serialize({"graph": [graph]}, indent=indent)
                .encode("utf-8")
            )
        exported.append(graph_name)
        manifest[graph_id] = {"name": graph_name}

    # Write graphs.json manifest at the prebuild root
    manifest_path = os.path.join(dest_dir, "graphs.json")
    with open(manifest_path, "w") as f:
        json.dump({"models": manifest}, f, indent=indent)

    return exported


def export_controlled_lists_to_dir(list_ids, dest_dir):
    """Export controlled lists as SKOS-RDF XML to dest_dir/reference_data/controlled_lists/.

    Returns list of exported list names.
    """
    cl_dir = os.path.join(dest_dir, "reference_data", "controlled_lists")
    os.makedirs(cl_dir, exist_ok=True)

    exported = []
    for list_id in list_ids:
        try:
            controlled_list = List.objects.get(pk=list_id)
        except List.DoesNotExist:
            logger.warning("Controlled list %s not found, skipping", list_id)
            continue

        list_items = ListItem.objects.filter(
            list=controlled_list,
        ).prefetch_related("list_item_values", "parent", "children")

        skos = SKOSWriter()
        skos_data = skos.write_controlled_lists(
            [controlled_list], list_items, format="pretty-xml"
        )

        slug = controlled_list.name.lower().replace(" ", "_").replace("/", "_")
        filepath = os.path.join(cl_dir, f"{slug}.xml")
        with open(filepath, "w") as f:
            f.write(
                skos_data if isinstance(skos_data, str) else skos_data.decode("utf-8")
            )
        exported.append(controlled_list.name)

    return exported


EXPORT_BATCH_SIZE = int(os.environ.get("QUARTZ_EXPORT_BATCH_SIZE", 200))


def _write_resources_batched(resource_ids, user=None, indent=None, label="Resources"):
    """Export resources in batches, yielding parsed resource dicts progressively.

    Avoids holding the entire serialized JSON for all resources in memory at
    once. Each batch is serialized, parsed, and its resource dicts yielded
    before the next batch starts. Prints a progress indicator to stderr.
    """
    import sys
    import time

    total = len(resource_ids)
    yielded = 0
    t0 = time.monotonic()

    for i in range(0, total, EXPORT_BATCH_SIZE):
        batch = resource_ids[i : i + EXPORT_BATCH_SIZE]
        end = min(i + EXPORT_BATCH_SIZE, total)

        elapsed = time.monotonic() - t0
        if yielded > 0:
            eta = elapsed / yielded * (total - yielded)
            eta_str = f" ETA {int(eta)}s"
        else:
            eta_str = ""

        sys.stderr.write(
            f"\r  {label}: {end}/{total} " f"({end * 100 // total}%){eta_str}   "
        )
        sys.stderr.flush()

        # Fresh writer per batch: ArchesFileWriter accumulates tiles in
        # self.resourceinstances across calls to write_resources(), so
        # reusing one writer leaks every previous batch's tile data.
        writer = ArchesFileWriter()
        results = writer.write_resources(
            resourceinstanceids=[str(rid) for rid in batch],
            user=user,
            indent=indent,
        )
        del writer
        if not results:
            yielded += len(batch)
            continue
        raw_json = results[0]["outputfile"].getvalue()
        del results
        batch_export = json.loads(raw_json)
        del raw_json
        for resource_data in batch_export.get("business_data", {}).get("resources", []):
            yield resource_data
            yielded += 1

    elapsed = time.monotonic() - t0
    sys.stderr.write(f"\r  {label}: {total}/{total} (100%) done in {int(elapsed)}s\n")
    sys.stderr.flush()


def _write_reference_resources(
    resource_ids, output_path, user=None, indent=2, label="Resources"
):
    """Export resources to a standalone business_data JSON file.

    Used for reference resource types (Person, Period) that are exported as
    separate files for use as referenceSources in starches-builder.
    """
    resources = []
    for resource_data in _write_resources_batched(
        resource_ids,
        user=user,
        indent=indent,
        label=label,
    ):
        resources.append(resource_data)

    output = {"business_data": {"resources": resources}}
    with open(output_path, "w") as f:
        json.dump(output, f, indent=indent)
    logger.info("Wrote %d %s resources to %s", len(resources), label, output_path)


def export_resources(
    resource_ids,
    output_dir,
    visibility_nodes,
    visibility_uris,
    resource_labels=None,
    user=None,
    indent=2,
    image_required_labels=None,
):
    """Export resources as a pkg-style directory with business_data, graphs, and reference_data.

    Creates:
        output_dir/
            business_data/
                Heritage_Item.json  (resources + relations)
                Person.json         (Persons referenced by Heritage Items)
                Period.json         (all Period resources)
            graphs/
                resource_models/
                    <GraphName>.json  (for each graph referenced by exported resources)
            reference_data/
                controlled_lists/
                    <list_name>.xml  (SKOS-RDF for each controlled list used)

    Args:
        resource_ids: list of resource instance IDs to export
        output_dir: directory path to write the package to
        visibility_nodes: list of visibility node dicts (from get_visibility_nodes)
        visibility_uris: list of URIs representing the chosen visibility filter
        user: optional User for permission-based nodegroup filtering
        indent: JSON indentation level (None for compact)
        image_required_labels: list of visibility labels that an image tile must
            ALL have to be included (e.g. ["Available", "Public"]).  When set,
            tiles in nodegroups with a visibility node are stripped unless they
            carry every required label.  None disables tile-level filtering.

    Returns:
        tuple: (output_dir, diagnostics dict) or (None, None)
    """
    # Assign scopes based on each resource's visibility label and collect
    # in-scope nodegroups from the tiles that were actually exported.
    exported_nodegroups = set()

    def _scope_resource(resource_data, label_map):
        rid = resource_data.get("resourceinstance", {}).get("resourceinstanceid", "")
        label = (label_map or {}).get(rid, "public")
        scopes = ["public"]
        if label == "staging":
            scopes.append("staging")
        resource_data["__scopes"] = scopes
        for tile in resource_data.get("tiles", []):
            if ng := tile.get("nodegroup_id"):
                exported_nodegroups.add(ng)

    # Export resources in batches, streaming to disk to avoid holding all
    # resource dicts in memory at once.
    bd_dir = os.path.join(output_dir, "business_data")
    os.makedirs(bd_dir, exist_ok=True)
    bd_path = os.path.join(bd_dir, "Heritage_Item.json")

    resource_count = 0
    graph_ids = set()
    file_refs = []
    file_node_ids = get_file_node_ids()
    sep = "\n" if indent else ""
    item_indent = (" " * indent) if indent else ""
    # Double indent for resource objects inside the array
    res_indent = (" " * indent * 3) if indent else ""

    with open(bd_path, "w") as f:
        # Write opening structure
        if indent:
            f.write(
                "{\n"
                f'{item_indent}"business_data": {{\n'
                f'{item_indent}{item_indent}"resources": [\n'
            )
        else:
            f.write('{"business_data": {"resources": [')

        first_resource = True

        tiles_filtered_count = 0
        actor_tiles_filtered_count = 0
        image_required_uris = (
            get_image_visibility_uris(image_required_labels)
            if image_required_labels
            else None
        )
        image_vis_nodes = get_image_visibility_nodes() if image_required_uris else []

        # Pre-compute exported Person IDs so we can strip associated_actor
        # tiles that reference Persons not in the export.
        person_ids = get_referenced_person_ids()

        def _write_resource(resource_data, label_map):
            nonlocal first_resource, resource_count, tiles_filtered_count, actor_tiles_filtered_count
            # Filter out image tiles that don't have ALL required visibility tags
            if image_required_uris:
                tiles_filtered_count += filter_tiles_by_visibility(
                    resource_data,
                    image_vis_nodes,
                    image_required_uris,
                )
            # Strip associated_actor tiles referencing non-exported Persons
            actor_tiles_filtered_count += strip_unresolvable_actor_tiles(
                resource_data,
                person_ids,
            )
            _scope_resource(resource_data, label_map)

            # Collect graph IDs
            ri = resource_data.get("resourceinstance", {})
            if gid := ri.get("graph_id"):
                graph_ids.add(gid)

            # Collect file references inline
            for tile in resource_data.get("tiles", []):
                data = tile.get("data") or {}
                for node_id, value in data.items():
                    if node_id not in file_node_ids or not isinstance(value, list):
                        continue
                    for entry in value:
                        if not isinstance(entry, dict) or "file_id" not in entry:
                            continue
                        file_refs.append(
                            {
                                "file_id": entry.get("file_id"),
                                "name": entry.get("path") or entry.get("name"),
                                "url": entry.get("url"),
                                "resourceinstanceid": ri.get("resourceinstanceid", ""),
                                "nodeid": node_id,
                            }
                        )

            # Write to file
            if not first_resource:
                f.write(",")
                f.write(sep)
            else:
                first_resource = False

            json.dump(resource_data, f, indent=indent)
            resource_count += 1

        # Primary resources
        for resource_data in _write_resources_batched(
            [str(rid) for rid in resource_ids],
            user=user,
            indent=indent,
            label="Heritage Items",
        ):
            _write_resource(resource_data, resource_labels)

        if resource_count == 0:
            logger.warning("Export produced no output")
            # Close the file cleanly
            f.write(
                "]}}\n"
                if not indent
                else f"\n{item_indent}{item_indent}]\n{item_indent}}}\n}}\n"
            )
            return None, None

        # Get outbound relations filtered by target visibility
        relations, diagnostics, target_ids = get_outbound_relations(
            resource_ids,
            visibility_nodes=visibility_nodes,
            visibility_uris=visibility_uris,
            permitted_nodegroups=exported_nodegroups or None,
        )

        # Second pass: related resources (Digital Objects etc.)
        target_ids = {str(t) for t in target_ids} - {str(r) for r in resource_ids}
        diagnostics["included_target_resources"] = 0
        if target_ids:
            target_labels = get_visibility_labels_for_resources(
                visibility_nodes, target_ids
            )
            target_count = 0
            for resource_data in _write_resources_batched(
                sorted(target_ids),
                user=user,
                indent=indent,
                label="Related resources",
            ):
                _write_resource(resource_data, target_labels)
                target_count += 1
            diagnostics["included_target_resources"] = target_count

        # Close resources array, write relations, close structure
        if indent:
            f.write(f"\n{item_indent}{item_indent}],\n")
            f.write(f'{item_indent}{item_indent}"relations": ')
            json.dump(relations, f, indent=indent)
            f.write(f"\n{item_indent}}}\n}}\n")
        else:
            f.write('], "relations": ')
            json.dump(relations, f)
            f.write("}}")

    # De-duplicate file refs
    seen = set()
    unique_file_refs = []
    for ref in file_refs:
        key = ref.get("file_id") or ref.get("name")
        if key and key not in seen:
            seen.add(key)
            unique_file_refs.append(ref)
    file_refs = sorted(
        unique_file_refs, key=lambda r: (r["name"] or "", r["file_id"] or "")
    )
    diagnostics["referenced_files"] = file_refs
    diagnostics["image_tiles_filtered_by_visibility"] = tiles_filtered_count
    diagnostics["actor_tiles_filtered"] = actor_tiles_filtered_count

    # Export Person resources (already computed above for tile filtering)
    diagnostics["person_resources"] = len(person_ids)
    if person_ids:
        _write_reference_resources(
            sorted(str(pid) for pid in person_ids),
            os.path.join(bd_dir, "Person.json"),
            user=user,
            indent=indent,
            label="Person",
        )
        graph_ids.add(PERSON_GRAPH_ID)

    # Export all Period resources
    period_ids = get_all_period_ids()
    diagnostics["period_resources"] = len(period_ids)
    if period_ids:
        _write_reference_resources(
            sorted(str(pid) for pid in period_ids),
            os.path.join(bd_dir, "Period.json"),
            user=user,
            indent=indent,
            label="Period",
        )
        graph_ids.add(PERIOD_GRAPH_ID)

    # Include all resource model graphs with visibility nodes
    from arches.app.models.models import GraphModel

    resource_model_ids = set(
        GraphModel.objects.filter(
            graphid__in=[n["graph_id"] for n in visibility_nodes],
            isresource=True,
        ).values_list("graphid", flat=True)
    )
    graph_ids.update(str(gid) for gid in resource_model_ids)
    for rel in relations:
        if gid := rel.get("to_resource_graph"):
            graph_ids.add(gid)

    # Always include Registry graph if it exists
    registry = GraphModel.objects.filter(
        name__contains=REGISTRY_GRAPH_NAME,
        isresource=True,
    ).first()
    if registry:
        graph_ids.add(str(registry.graphid))

    # 1b. Write the referenced-file manifest at the package root.
    files_path = os.path.join(output_dir, "files.json")
    with open(files_path, "w") as f:
        json.dump({"files": file_refs}, f, indent=indent)

    # 2. Export graphs
    exported_graphs = export_graphs_to_dir(graph_ids, output_dir, indent=indent)
    diagnostics["exported_graphs"] = exported_graphs

    # 3. Export controlled lists referenced by those graphs
    list_ids = get_controlled_list_ids_for_graphs(graph_ids)
    exported_lists = export_controlled_lists_to_dir(list_ids, output_dir)
    diagnostics["exported_controlled_lists"] = exported_lists

    return output_dir, diagnostics


def package_export(output_dir, archive_name="prebuild.tgz"):
    """Tar+gzip an exported package directory into a single artefact.

    The directory contents are placed at the archive root (arcname=".") so
    that unpacking yields business_data/, graphs/, reference_data/ directly.

    Returns the path to the created archive (in a temp directory).
    """
    import tarfile
    import tempfile

    # basename only: archive_name may be a slash-prefixed blob name and the
    # local temp file must not point at a non-existent subdirectory.
    archive_path = os.path.join(tempfile.gettempdir(), os.path.basename(archive_name))
    with tarfile.open(archive_path, "w:gz") as tar:
        tar.add(output_dir, arcname=".")
    logger.info("Packaged export %s -> %s", output_dir, archive_path)
    return archive_path


def upload_artifact(archive_path, container=None, blob_name="prebuild.tgz"):
    """Upload an artefact to an Azure blob container.

    Uses the storage account named by AZURE_ACCOUNT_NAME but targets a
    separate container (default: STARCHES_VALIDATION_CONTAINER). Returns the
    blob URL on success.

    Authentication prefers an explicit AZURE_ACCOUNT_KEY when one is set (local
    and dev runs), and otherwise falls back to DefaultAzureCredential, which in
    cluster resolves the workload-identity federated token. That lets prod grant
    Storage Blob Data Contributor on just this container instead of relying on a
    non-expiring account key scoped to the whole account.

    Raises RuntimeError if no storage account is configured.
    """
    from django.conf import settings
    from azure.identity import DefaultAzureCredential
    from azure.storage.blob import BlobServiceClient

    account_name = getattr(settings, "AZURE_ACCOUNT_NAME", None) or os.environ.get(
        "AZURE_ACCOUNT_NAME"
    )
    account_key = getattr(settings, "AZURE_ACCOUNT_KEY", None) or os.environ.get(
        "AZURE_ACCOUNT_KEY"
    )
    if not account_name:
        raise RuntimeError(
            "Azure storage account not configured (AZURE_ACCOUNT_NAME)."
        )

    container = (
        container
        or getattr(settings, "STARCHES_VALIDATION_CONTAINER", None)
        or os.environ.get("STARCHES_VALIDATION_CONTAINER")
        or "starches-validation"
    )

    credential = account_key or DefaultAzureCredential()

    service = BlobServiceClient(
        f"https://{account_name}.blob.core.windows.net",
        credential=credential,
    )
    blob = service.get_blob_client(container=container, blob=blob_name)
    with open(archive_path, "rb") as fh:
        blob.upload_blob(fh, overwrite=True)
    logger.info(
        "Uploaded %s to container '%s' as '%s'", archive_path, container, blob_name
    )
    return blob.url


def trigger_validation_build(event_type="prebuild", payload=None):
    """Trigger a GitHub Action via the repository_dispatch event.

    POSTs to /repos/{owner}/{repo}/dispatches using GITHUB_DISPATCH_REPO and
    GITHUB_DISPATCH_TOKEN. Returns the HTTP status code on success.

    Raises RuntimeError if the repo or token are not configured.
    """
    from django.conf import settings
    import requests

    repo = getattr(settings, "GITHUB_DISPATCH_REPO", None) or os.environ.get(
        "GITHUB_DISPATCH_REPO"
    )
    token = getattr(settings, "GITHUB_DISPATCH_TOKEN", None) or os.environ.get(
        "GITHUB_DISPATCH_TOKEN"
    )
    if not (repo and token):
        raise RuntimeError(
            "GitHub dispatch not configured "
            "(GITHUB_DISPATCH_REPO / GITHUB_DISPATCH_TOKEN)."
        )

    response = requests.post(
        f"https://api.github.com/repos/{repo}/dispatches",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        json={"event_type": event_type, "client_payload": payload or {}},
        timeout=30,
    )
    response.raise_for_status()
    logger.info(
        "Triggered repository_dispatch '%s' on %s (HTTP %s)",
        event_type,
        repo,
        response.status_code,
    )
    return response.status_code


def resolve_export_user(username=None, expected_group="Public Export"):
    """Resolve the user whose nodegroup read-permissions the export applies.

    Mirrors the management command's --as-user handling so the Celery task and
    the command behave identically:
      * falsy username -> the 'anonymous' user (public-visitor view); if there
        is no 'anonymous' user, returns None (no nodegroup filtering).
      * a superuser raises ValueError (superusers bypass nodegroup permissions,
        which would silently export everything).

    Returns (user_or_None, messages) where messages is a list of
    (level, text) tuples for the caller to log.
    """
    from django.contrib.auth import get_user_model

    User = get_user_model()
    messages = []

    if not username:
        try:
            user = User.objects.get(username="anonymous")
        except User.DoesNotExist:
            messages.append(
                (
                    "warning",
                    "No export user and no 'anonymous' user found: NO nodegroup "
                    "filtering applied (every nodegroup will be exported).",
                )
            )
            return None, messages
        messages.append(
            (
                "info",
                "Applying the 'anonymous' user's nodegroup permissions "
                "(public-visitor view).",
            )
        )
        return user, messages

    try:
        user = User.objects.get(username=username)
    except User.DoesNotExist:
        raise ValueError(f"export user '{username}' does not exist")
    if user.is_superuser:
        raise ValueError(
            f"export user '{username}' is a superuser; superusers bypass "
            f"nodegroup permissions so the whitelist would not apply."
        )

    group_names = set(user.groups.values_list("name", flat=True))
    if expected_group not in group_names:
        messages.append(
            (
                "warning",
                f"'{username}' is not in the '{expected_group}' group, so the "
                f"public-export whitelist will not be applied.",
            )
        )
    extra = group_names - {expected_group}
    if extra:
        messages.append(
            (
                "warning",
                f"'{username}' also belongs to {sorted(extra)}; read_nodegroup "
                f"grants from those groups can re-expose denied nodegroups.",
            )
        )
    return user, messages


def run_export_pipeline(
    target_labels,
    output_dir="public_export",
    use_drafts=False,
    use_latest_minor=False,
    indent=2,
    user=None,
    image_required_labels=None,
):
    """Run the full public-export selection+write pipeline (no console IO).

    Discovers visibility nodes, selects the matching Heritage Items (Final
    versions, or the Drafts themselves when ``use_drafts``), and writes the
    pkg-style export to ``output_dir`` via export_resources (honouring ``user``
    nodegroup permissions and pulling in visible related Digital Objects).

    Returns a dict:
        {
          "result": <output_dir> or None,
          "diagnostics": {...} or None,
          "export_ids": [str, ...],
          "missing_final_groups": [str, ...],
          "messages": [(level, text), ...],
        }
    """
    out = {
        "result": None,
        "diagnostics": None,
        "export_ids": [],
        "missing_final_groups": [],
        "messages": [],
    }
    msg = out["messages"]

    visibility_nodes = get_visibility_nodes()
    if not visibility_nodes:
        msg.append(("error", "No visibility nodes found in any graph."))
        return out

    hi_visibility = get_visibility_node_for_graph(
        visibility_nodes, HERITAGE_ITEM_GRAPH_ID
    )
    if not hi_visibility:
        msg.append(("error", "Heritage Item graph has no visibility node."))
        return out

    uris = get_visibility_uris(target_labels)
    if not uris:
        msg.append(
            ("error", f"No controlled list items found for labels: {target_labels}")
        )
        return out

    draft_ids = get_visible_draft_resource_ids(hi_visibility, uris)
    if not draft_ids:
        msg.append(("warning", "No matching Heritage Items found."))
        return out
    draft_labels = get_draft_visibility_labels(hi_visibility, uris)

    if use_drafts:
        export_ids = list(draft_ids)
        export_labels = {str(k): v for k, v in draft_labels.items()}
        msg.append(
            (
                "warning",
                f"Exporting {len(export_ids)} Draft versions directly (use_drafts).",
            )
        )
    elif use_latest_minor:
        export_ids, missing_groups, export_labels = get_latest_minor_resource_ids(
            draft_ids,
            draft_labels=draft_labels,
        )
        out["missing_final_groups"] = [str(g) for g in missing_groups]
        msg.append(
            (
                "info",
                f"Resolved {len(export_ids)} latest frozen versions (use_latest_minor).",
            )
        )
        for g in missing_groups:
            msg.append(("warning", f"resource group {g} has no frozen version"))
    else:
        export_ids, missing_groups, export_labels = get_final_resource_ids(
            draft_ids,
            draft_labels=draft_labels,
        )
        out["missing_final_groups"] = [str(g) for g in missing_groups]
        for g in missing_groups:
            msg.append(("warning", f"resource group {g} has no Final version"))

    if not export_ids:
        msg.append(("warning", "No versions to export."))
        return out
    out["export_ids"] = [str(r) for r in export_ids]

    result, diagnostics = export_resources(
        export_ids,
        output_dir=output_dir,
        visibility_nodes=visibility_nodes,
        visibility_uris=uris,
        resource_labels=export_labels,
        user=user,
        indent=indent,
        image_required_labels=image_required_labels,
    )
    if not result:
        msg.append(("error", "Export produced no output."))
        return out

    out["result"] = result
    out["diagnostics"] = diagnostics
    return out
