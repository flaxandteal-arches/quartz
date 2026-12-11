"""Search export with an added XML format.

Large exports (above SEARCH_EXPORT_IMMEDIATE_DOWNLOAD_THRESHOLD) run as a
Celery task, like the other formats.

Replaces the Arches ``search/export_results`` route. Every format except
``xml`` is handed straight to the Arches view, unchanged. ``xml`` exports the
Heritage Items in the current search that have Public visibility and whose
designation and protection status is Entered (the records on the public
website), written from the database with the logged-in user's nodegroup read
permissions applied. Anything else in the search results is skipped.
"""

import datetime
import logging
from io import BytesIO
from urllib.parse import quote
from uuid import UUID

from django.http import HttpResponse
from django.urls import get_script_prefix, resolve, reverse
from django.utils.translation import gettext as _, ngettext

from arches.app.models.system_settings import settings
from arches.app.utils.betterJSONSerializer import JSONDeserializer
from arches.app.utils.decorators import group_required
from arches.app.utils.permission_backend import get_nodegroups_by_perm
from arches.app.utils.response import JSONErrorResponse, JSONResponse
from arches.app.views import search as arches_search

logger = logging.getLogger(__name__)

XML_FORMAT = "xml"

# Result of an export that never got as far as writing places.
NO_PLACES = {
    "count": 0,
    "skipped_other_graph": 0,
    "skipped_not_public": 0,
    "skipped_not_entered": 0,
}


class SearchFailed(Exception):
    pass


def get_search_resource_ids(request):
    """Resource ids matching the current search, as the Arches export does.

    Runs the same search as the results pane with ``export`` set so every page
    is returned (up to SEARCH_EXPORT_LIMIT), but without loading tiles.
    """
    request.GET = request.GET.copy()
    request.GET["export"] = True
    # The panel always sends tiles=true; loading every hit's tiles ran
    # Elasticsearch out of heap on staging, and only the ids are used.
    request.GET.pop("tiles", None)

    path = reverse("search_results")
    prefix = get_script_prefix()
    if path.startswith(prefix):
        path = path.replace(prefix, "/", 1)
    func, args, kwargs = resolve(path)
    kwargs["request"] = request
    response = func(*args, **kwargs)
    if response.status_code != 200:
        raise SearchFailed(f"search returned {response.status_code}")

    hits = JSONDeserializer().deserialize(response.content)["results"]["hits"]["hits"]
    return [UUID(hit["_id"]) for hit in hits]


def export_summary(searched, result):
    """One line saying what was exported and why the rest was not.

    Args:
        searched: number of resources in the search results.
        result: the dict returned by ``export_register_xml``.
    """
    count = result["count"]
    resolved = (
        count
        + result["skipped_other_graph"]
        + result["skipped_not_public"]
        + result["skipped_not_entered"]
    )
    parts = [
        ngettext("%(n)d place exported", "%(n)d places exported", count) % {"n": count}
    ]
    for key, label in (
        ("skipped_not_public", _("%(n)d not Public")),
        ("skipped_not_entered", _("%(n)d not Entered")),
    ):
        if result[key]:
            parts.append(label % {"n": result[key]})
    # Dropped before export: other resource types, resources whose Draft is
    # not Public, and groups with no Final version.
    unavailable = max(searched - resolved, 0)
    if unavailable:
        parts.append(
            _(
                "%(n)d not exportable (not a Heritage Item, Draft not Public or no Final version)"
            )
            % {"n": unavailable}
        )
    return ", ".join(parts)


def _nothing_to_export(searched=0, result=None):
    message = _(
        "None of the results are Public Heritage Items with status "
        "Entered, so there is nothing to export."
    )
    if result is not None:
        message = f"{message} ({export_summary(searched, result)})"
    return JSONResponse({"success": False, "message": message})


def _submit_background_export(request, total, limit):
    """Queue a large XML export on Celery, as Arches does for other formats."""
    from arches.app.utils import task_management
    from arches.app import tasks as arches_tasks

    from quartz.tasks import export_register_xml_task

    if (
        settings.RESTRICT_CELERY_EXPORT_FOR_ANONYMOUS_USER is True
        and request.user.username == "anonymous"
    ):
        return JSONResponse(
            {
                "success": False,
                "message": _(
                    "Your search exceeds the {limit} instance download limit. "
                    "Anonymous users cannot run an export exceeding this limit. "
                    "Please sign in or refine your search"
                ).format(limit=limit),
            }
        )
    if task_management.check_if_celery_available() is not True:
        return JSONResponse(
            {
                "success": False,
                "message": _(
                    "Your search exceeds the {limit} instance download limit. "
                    "Please refine your search"
                ).format(limit=limit),
            }
        )

    request_values = dict(request.GET)
    request_values["path"] = request.get_full_path()
    export_register_xml_task.apply_async(
        (request.user.id, request_values),
        link=arches_tasks.update_user_task_record.s(),
        link_error=arches_tasks.log_error.s(),
    )
    return JSONResponse(
        {
            "success": True,
            "message": _(
                "{total} instances have been submitted for export. Click the "
                "Bell icon to check for a link to download your data"
            ).format(total=total),
        }
    )


@group_required("Resource Exporter")
def export_results(request):
    if request.GET.get("format") != XML_FORMAT:
        return arches_search.export_results(request)

    from quartz.utils.public_xml_export import (
        export_register_xml,
        resolve_exportable_resource_ids,
    )

    total = int(request.GET.get("total", 0))
    limit = settings.SEARCH_EXPORT_IMMEDIATE_DOWNLOAD_THRESHOLD
    if total > limit:
        return _submit_background_export(request, total, limit)

    try:
        ids = get_search_resource_ids(request)
    except SearchFailed:
        logger.exception("XML export: search failed")
        return JSONErrorResponse(
            _("Export Failed"),
            _("There was an error retrieving the search results"),
            status=500,
        )
    if not ids:
        return JSONResponse({"success": False, "message": _("No resources to export.")})

    # Export the Final version of each public resource, never a Draft.
    searched = len(ids)
    ids, missing_groups = resolve_exportable_resource_ids(ids)
    for group_id in missing_groups:
        logger.warning("XML export: resource group %s has no Final version", group_id)
    if not ids:
        return _nothing_to_export(searched, NO_PLACES)

    permitted = get_nodegroups_by_perm(request.user, "models.read_nodegroup")

    buffer = BytesIO()
    result = export_register_xml(ids, buffer, permitted_nodegroups=permitted)
    logger.info(
        "XML export by %s: %s places written, %s skipped (not a Heritage Item), "
        "%s skipped (not Public), %s skipped (not Entered)",
        request.user.username,
        result["count"],
        result["skipped_other_graph"],
        result["skipped_not_public"],
        result["skipped_not_entered"],
    )
    if result["count"] == 0:
        return _nothing_to_export(searched, result)

    response = HttpResponse(
        buffer.getvalue(), content_type="application/xml; charset=utf-8"
    )
    response["Content-Disposition"] = (
        f'attachment; filename="heritage-register-{datetime.date.today().isoformat()}.xml"'
    )
    # Read by the search panel, which downloads the file itself so it can show
    # this message. Percent-encoded because headers must be ASCII.
    response["X-Export-Summary"] = quote(export_summary(searched, result))
    return response
