import logging
import uuid

from arches.app.models import models
from arches.app.models.resource import Resource
from arches.app.models.tile import Tile

from arches_resource_version_manager.lifecycle import (
    archive_copy_of_current_draft,
    finalize_draft,
    register_new_draft,
)
from arches_resource_version_manager.models import VersionedResource

from .payload_utils import (
    extract_gps_features,
    i18n_string,
    make_tile,
    update_tiles,
    parse_date,
    parse_reference_node,
    parse_resource_instance_id,
    has_value,
)
from .versioned_resource_utils import calculate_next_version

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Heritage Item graph and node constants
# ---------------------------------------------------------------------------

HERITAGE_ITEM_GRAPH_ID = "076f9381-7b00-11e9-8d6b-80000b44d1d9"

# Names nodegroup  (repeatable — one tile per name entry)
NAMES_NODEGROUP = "676d47f9-9c1c-11ea-9aa0-f875a44e0e11"
NODE_NAME = "676d47ff-9c1c-11ea-b07f-f875a44e0e11"  # string
NODE_NAME_TYPE = "676d47fe-9c1c-11ea-aa28-f875a44e0e11"  # reference
NODE_NAME_USE_TYPE = "676d47fc-9c1c-11ea-b5b0-f875a44e0e11"  # reference
PRIMARY_NAME_USE_TYPE = {
    "labels": [
        {
            "id": "d49999ca-d28c-412b-8ece-35984980b836",
            "language_id": "en",
            "list_item_id": "d4e3d550-6e2d-4734-88d4-3e781118048d",
            "value": "Primary",
            "valuetype_id": "prefLabel",
        }
    ],
    "list_id": "1e4df896-992b-475e-bb5a-78817d3066d7",
    "uri": "d4e3d550-6e2d-4734-88d4-3e781118048d",
}
ALTERNATIVE_NAME_USE_TYPE = {
    "labels": [
        {
            "id": "7d308b8d-a1b7-433c-a172-d044796fd585",
            "language_id": "en",
            "list_item_id": "f2a2710a-5a81-435a-9f2f-4eeddcdcd4af",
            "value": "Alternative",
            "valuetype_id": "prefLabel",
        }
    ],
    "list_id": "1e4df896-992b-475e-bb5a-78817d3066d7",
    "uri": "f2a2710a-5a81-435a-9f2f-4eeddcdcd4af",
}

# Designation and Protection Assignment nodegroup  (repeatable — one tile per designation/protection entry)
DESIGNATION_NODEGROUP = "6af2a0cb-efc5-11eb-8436-a87eeabdefba"
DESIGNATION_OR_PROTECTION_TYPE = "6af2a0ce-efc5-11eb-88d1-a87eeabdefba"
PLACE_STATUS_ROLES_LIST_NAME = "Place Status Roles"
DESIGNATION_START_DATE = "6af2b69b-efc5-11eb-8d5a-a87eeabdefba"
DESIGNATION_END_DATE = "6af2b6a0-efc5-11eb-985a-a87eeabdefba"

# System Reference Numbers nodegroup  (repeatable)
SYSTEM_REF_NODEGROUP = "325a2f2f-efe4-11eb-9b0c-a87eeabdefba"
NODE_PRIMARY_REF_NUM = "325a2f33-efe4-11eb-b0bb-a87eeabdefba"  # number

# version information nodegroup (one tile — not repeatable)
VERSIONING_NODEGROUP = "03d5eb66-d748-57cc-8390-5788078696d7"
VERSION_NUMBER = "4b1880ea-33a8-50ea-aa1d-455c2ed95787"  # string
WORKING_COPY = "0f5a7e18-c9a0-52ea-81f1-9a493b4f1f23"  # reference to working draft
HERITAGE_ITEM_VISIBILITY = "917af291-cdf9-580e-8d44-291512060ed0"  # reference

# Location Data nodegroup  (container — not cleared on upsert; contains child nodegroups for different location types)
LOCATION_DATA_NODEGROUP = "87d39b2e-f44f-11eb-9a4a-a87eeabdefba"

# Addresses nodegroup  (repeatable — one tile per address; part of Location Data in UI)
ADDRESSES_NODEGROUP = "87d39b25-f44f-11eb-95e5-a87eeabdefba"
NODE_FULL_ADDRESS = "87d39b36-f44f-11eb-a905-a87eeabdefba"  # string
NODE_POSTCODE = "87d3ff23-f44f-11eb-ad2f-a87eeabdefba"  # string
NODE_BUILDING_NUMBER = "87d39b49-f44f-11eb-a564-a87eeabdefba"
NODE_STREET_NAME = "87d39b4b-f44f-11eb-80ef-a87eeabdefba"
NODE_SUBURBS = "a396cb5e-5358-5db3-a933-3fd3f19dc246"
NODE_COUNTY = "87d3ff32-f44f-11eb-aa82-a87eeabdefba"
NODE_LGA = "425a33ad-3d3d-5db1-9c25-6e3a04c8405c"
LGA_LIST_NAME = "LGAs"
SUBURB_LIST_NAME = "Suburbs"

# Geometry nodegroup  (one tile — all GPS points merged into one FeatureCollection)
GEOMETRY_NODEGROUP = "87d3872b-f44f-11eb-bd0c-a87eeabdefba"
NODE_GEOSPATIAL_COORDS = (
    "87d3d7dc-f44f-11eb-bee9-a87eeabdefba"  # geojson-feature-collection
)

LOT_ON_PLAN_NODEGROUP = "6a19facf-8f47-54a2-84b8-d0173db7eaa3"
NODE_LOT = "5717a450-e62b-5dfa-857a-c42e7791a6e4"  # dpp_lot
NODE_PLAN = "a2040f08-746c-5405-aeae-3b439ee8d99c"  # dpp_plan

# Nodegroups whose tiles are fully replaced on each sync.
# Includes Location Data and all its UI child nodegroups (Addresses, Geometry, etc.).
_STATUTORY_NODEGROUPS = {
    NAMES_NODEGROUP,
    SYSTEM_REF_NODEGROUP,
    ADDRESSES_NODEGROUP,
    GEOMETRY_NODEGROUP,
    LOT_ON_PLAN_NODEGROUP,
}

_MANAGED_NODEGROUPS = _STATUTORY_NODEGROUPS | {VERSIONING_NODEGROUP}

FINAL_STATUSES = {"final"}


def process_heritage_item(payload: dict, user) -> tuple:
    """
    Implements the Payload API logical data flow:

    New item (6000 number not in VersionedResource):
        - Create a Draft Resource from the payload.
        - Add a Draft entry to VersionedResource.

    Existing item (6000 number found in VersionedResource):
        - Look up the latest Draft resource.
        - Clone the Draft for archival before mutating it.
        - Update the Draft resource with the incoming payload data.
        - If the payload is Final:
        - Archive the current Final resource, if any.
        - Clone the updated Draft as the new Final resource.
        - Add a Final entry to VersionedResource.

    Returns (resource, created_bool).
    """
    created = False
    heritage_id_number = payload.get("dpp_heritageidnumber")
    version_from_payload = payload.get("dpp_version")

    if not heritage_id_number:
        raise ValueError("Missing required field: dpp_heritageidnumber")

    is_final = _is_final_payload(payload)

    # ------------------------------------------------------------------
    # Is the 6000 number in the Resource Version table?
    # ------------------------------------------------------------------
    current_draft_version = VersionedResource.objects.get_current_draft(
        heritage_id_number
    )

    next_major, next_minor, next_patch = calculate_next_version(
        current_draft_version,
        is_final,
        version_from_payload,
    )
    transaction_id = uuid.uuid4()

    if not current_draft_version:
        # New item: create a Draft Resource and record it in the version table.
        # TODO - should we be checking if a resource instance already exists with the incoming 6000 number?
        resource = Resource()
        resource.graph_id = HERITAGE_ITEM_GRAPH_ID
        resource.tiles = _build_managed_tiles(payload, 0, 0, resource.pk)
        resource.save(user=user)

        current_draft_version = register_new_draft(
            resource, heritage_id_number, 0, 0, 0, metadata=payload
        )

        created = True

    # ------------------------------------------------------------------
    # Existing item: archive the current Draft and get back the resource.
    # ------------------------------------------------------------------
    archived_version = archive_copy_of_current_draft(
        heritage_id_number, user, transaction_id
    )
    archived_resource = models.Resource.objects.get(pk=archived_version.pk)

    current_draft_version.metadata = payload
    current_draft_version.major_version = next_major
    current_draft_version.minor_version = next_minor
    current_draft_version.patch_version = next_patch
    current_draft_version.save()

    current_draft_resource = models.Resource.objects.get(pk=current_draft_version.pk)
    current_draft_resource.save_edit(
        transaction_id=transaction_id,
        user=user,
        edit_type="copy",
        note="Archived to",
        newvalue={
            "resourceinstanceid": str(archived_resource.pk),
            "descriptors": archived_resource.descriptors,
        },
    )

    # Update the Draft resource with data from the incoming payload.
    models.TileModel.objects.filter(
        resourceinstance_id=current_draft_resource.pk,
        nodegroup_id__in=_MANAGED_NODEGROUPS,
    ).delete()

    current_draft_resource.tiles = _build_managed_tiles(
        payload,
        next_major,
        next_minor,
        current_draft_resource.pk,
        next_patch,
    )
    current_draft_resource.save()

    if is_final:
        finalize_draft(
            heritage_id_number,
            user,
            next_major,
            next_minor,
            next_patch,
            metadata=payload,
        )

    return current_draft_resource, created, f"{next_major}.{next_minor}.{next_patch}"


def increment_current_working_draft_version(
    resourceid: str, major_version: int, minor_version: int, patch_version: int = 0
):
    """Update or create the version information tile for the given resource instance."""
    current_draft_resource = Resource.objects.get(pk=resourceid)
    existing_tile = models.TileModel.objects.filter(
        resourceinstance_id=current_draft_resource.pk,
        nodegroup_id=VERSIONING_NODEGROUP,
    ).first()
    visibility = None
    if existing_tile and existing_tile.data:
        visibility = existing_tile.data.get(HERITAGE_ITEM_VISIBILITY)
    if existing_tile:
        existing_tile.delete()
    current_draft_resource.tiles = _build_version_tile(
        major_version,
        minor_version,
        resourceid,
        visibility=visibility,
        patch_version=patch_version,
    )
    return current_draft_resource


def _is_final_payload(payload: dict) -> bool:
    return (payload.get("status") or "").lower() in FINAL_STATUSES


def _build_managed_tiles(
    payload: dict,
    major_version: str | int,
    minor_version: str | int,
    resource_instance_ref: str,
    patch_version: str | int = 0,
) -> list:
    return (
        _build_system_ref_tiles(payload)
        + _build_designation_tiles(payload, resource_instance_ref)
        + _build_name_tiles(payload)
        + _build_location_tiles(payload, resource_instance_ref)
        + _build_version_tile(
            major_version,
            minor_version,
            resource_instance_ref,
            patch_version=patch_version,
        )
    )


def _build_version_tile(
    major_version: str | int,
    minor_version: str | int,
    resource_instance_ref: str,
    visibility=None,
    patch_version: str | int = 0,
) -> list:
    data = {
        VERSION_NUMBER: i18n_string(f"{major_version}.{minor_version}.{patch_version}"),
        WORKING_COPY: parse_resource_instance_id(resource_instance_ref),
    }
    if visibility is not None:
        data[HERITAGE_ITEM_VISIBILITY] = visibility
    return [make_tile(VERSIONING_NODEGROUP, data)]


def _build_system_ref_tiles(payload: dict) -> list:
    heritage_id = payload.get("dpp_heritageidnumber")
    if not heritage_id:
        return []
    return [make_tile(SYSTEM_REF_NODEGROUP, {NODE_PRIMARY_REF_NUM: int(heritage_id)})]


def _build_designation_tiles(payload: dict, resource_instance_ref: str) -> list:
    designation = payload.get("dpp_heritageitemstatus")
    designation_start_date = payload.get("dpp_dateenteredregister")
    designation_end_date = payload.get("dpp_dateremovedfromregister")
    if not (designation or designation_start_date or designation_end_date):
        return []

    tiles = Tile.objects.filter(
        resourceinstance_id=resource_instance_ref,
        nodegroup_id=DESIGNATION_NODEGROUP,
    )
    if tiles.exists():
        return list(
            update_tiles(
                tiles,
                {
                    DESIGNATION_OR_PROTECTION_TYPE: parse_reference_node(
                        designation, PLACE_STATUS_ROLES_LIST_NAME
                    ),
                    DESIGNATION_START_DATE: parse_date(designation_start_date),
                    DESIGNATION_END_DATE: parse_date(designation_end_date),
                },
            )
        )
    else:
        return [
            make_tile(
                DESIGNATION_NODEGROUP,
                {
                    DESIGNATION_OR_PROTECTION_TYPE: parse_reference_node(
                        designation, PLACE_STATUS_ROLES_LIST_NAME
                    ),
                    DESIGNATION_START_DATE: parse_date(designation_start_date),
                    DESIGNATION_END_DATE: parse_date(designation_end_date),
                },
            )
        ]


def _build_name_tiles(payload: dict) -> list:
    tiles = []

    primary_name = payload.get("dpp_name")
    if primary_name:
        tiles.append(
            make_tile(
                NAMES_NODEGROUP,
                {
                    NODE_NAME: i18n_string(primary_name),
                    NODE_NAME_USE_TYPE: [PRIMARY_NAME_USE_TYPE],
                },
                sortorder=0,
            )
        )

    # The alternative names field sometimes concatenates multiple names with " | ".
    for alt in payload.get("alternative_names", []):
        alt_name = alt.get("dpp_name")
        if alt_name:
            for index, part in enumerate(alt_name.split("|")):
                part = part.strip()
                if part:
                    tiles.append(
                        make_tile(
                            NAMES_NODEGROUP,
                            {
                                NODE_NAME: i18n_string(part),
                                NODE_NAME_USE_TYPE: [ALTERNATIVE_NAME_USE_TYPE],
                            },
                            sortorder=index + 1,
                        )
                    )

    return tiles


def _build_location_tiles(payload: dict, resource_instance_ref: str) -> list:

    try:
        location_data_tile = Tile.objects.get(
            resourceinstance_id=resource_instance_ref,
            nodegroup_id=LOCATION_DATA_NODEGROUP,
        )
    except Tile.DoesNotExist:
        location_data_tile = make_tile(LOCATION_DATA_NODEGROUP, {})

    tiles = []
    tiles.append(location_data_tile)

    for loc in payload.get("locations", []):
        if loc.get("location_type") == "Address":
            address = loc.get("cdm_name")
            street_number = loc.get("dpp_numberfirst")
            street_name = loc.get("dpp_roadname")
            street_type = loc.get("dpp_roadtypecode")
            suburb = loc.get("dpp_localitynametext")
            state = loc.get("dpp_state")
            postcode = loc.get("dpp_postcode")
            lga = loc.get("dpp_localgovernmentareaname")

            street_name_full = (
                street_name + (" " + street_type if has_value(street_type) else "")
                if has_value(street_name)
                else None
            )

            data = {
                node: fn(val)
                for node, val, fn in [
                    (NODE_FULL_ADDRESS, address, i18n_string),
                    (NODE_LGA, lga, lambda v: parse_reference_node(v, LGA_LIST_NAME)),
                    (NODE_POSTCODE, postcode, i18n_string),
                    (NODE_BUILDING_NUMBER, street_number, i18n_string),
                    (NODE_STREET_NAME, street_name_full, i18n_string),
                    (
                        NODE_SUBURBS,
                        suburb,
                        lambda v: parse_reference_node(v, SUBURB_LIST_NAME),
                    ),
                    (NODE_COUNTY, state, i18n_string),
                ]
                if has_value(val)
            }

            if data:
                tiles.append(
                    make_tile(
                        ADDRESSES_NODEGROUP,
                        data,
                        parent_tile_id=location_data_tile.tileid,
                    )
                )

        if loc.get("location_type") == "Lot Plan":
            lot = loc.get("dpp_lot")
            plan = loc.get("dpp_plan")
            if lot or plan:
                tiles.append(
                    make_tile(
                        LOT_ON_PLAN_NODEGROUP,
                        {
                            NODE_LOT: i18n_string(lot),
                            NODE_PLAN: i18n_string(plan),
                        },
                        parent_tile_id=location_data_tile.tileid,
                    )
                )

    gps_features = extract_gps_features(
        payload.get("locations", []), lat_key="dpp_latitude", lon_key="dpp_longitude"
    )
    if gps_features:
        tiles.append(
            make_tile(
                GEOMETRY_NODEGROUP,
                {
                    NODE_GEOSPATIAL_COORDS: {
                        "type": "FeatureCollection",
                        "features": gps_features,
                    }
                },
                parent_tile_id=location_data_tile.tileid,
            )
        )

    return tiles
