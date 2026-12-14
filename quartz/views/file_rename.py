import os
import time

from azure.core.exceptions import ResourceNotFoundError
from django.conf import settings
from django.db import transaction
from django.db.models import TextField
from django.db.models.functions import Cast
from django.http import Http404
from django.utils.translation import gettext as _
from django.views.generic import View

from arches.app.models import models
from arches.app.models.resource import Resource
from arches.app.utils.betterJSONSerializer import JSONDeserializer
from arches.app.utils.permission_backend import user_is_resource_reviewer
from arches.app.utils.response import JSONResponse

from quartz.views.image_metadata import read_metadata

AZURE_COPY_TIMEOUT_SECONDS = 60


def error(message, status):
    return JSONResponse({"message": str(message)}, status=status)


def find_entry(tile, fileid):
    for node_id, value in tile.data.items():
        if isinstance(value, list):
            for entry in value:
                if isinstance(entry, dict) and entry.get("file_id") == str(fileid):
                    return node_id, entry
    return None, None


def is_shared(tile, node_id, fileid):
    """True if another tile in the nodegroup, or a pending edit on one, references the file."""
    others = models.TileModel.objects.filter(nodegroup_id=tile.nodegroup_id).exclude(
        pk=tile.pk
    )
    if others.filter(
        **{f"data__{node_id}__contains": [{"file_id": str(fileid)}]}
    ).exists():
        return True
    # Pending edits are a small set, so a text match is cheap enough.
    pending = others.exclude(provisionaledits__isnull=True).annotate(
        p=Cast("provisionaledits", TextField())
    )
    return pending.filter(p__contains=str(fileid)).exists()


def name_error(storage, name):
    """Why a name is refused, or None if it is fine."""
    if not name:
        return _("Enter a file name")
    if " " in name:
        return _("Spaces can't be used in a file name, use - or _ instead")
    if name.startswith("."):
        return _("A file name can't start with a dot")
    if "/" in name or storage.get_valid_name(name) != name:
        return _("A file name may only use letters, digits, - _ and .")
    return None


def copy_blob(storage, old_path, new_path):
    """Copies a stored file to a new name; on failure removes only what it wrote and returns False."""
    if not hasattr(storage, "client"):
        with storage.open(old_path) as source:
            saved = storage.save(new_path, source)
        if saved != new_path:
            storage.delete(saved)
        return saved == new_path
    source = storage.client.get_blob_client(storage._get_valid_path(old_path))
    target = storage.client.get_blob_client(storage._get_valid_path(new_path))
    target.start_copy_from_url(source.url)
    deadline = time.time() + AZURE_COPY_TIMEOUT_SECONDS
    # Same-account copies usually finish at once, so check before the first sleep.
    while target.get_blob_properties().copy.status == "pending":
        if time.time() > deadline:
            target.delete_blob()
            return False
        time.sleep(0.2)
    if target.get_blob_properties().copy.status != "success":
        target.delete_blob()
        return False
    return True


class FileRenameView(View):
    def post(self, request, fileid):
        with transaction.atomic():
            return self.rename(request, fileid)

    def rename(self, request, fileid):
        try:
            file = (
                models.File.objects.select_for_update(of=("self",))
                .select_related("tile__nodegroup")
                .get(pk=fileid)
            )
        except models.File.DoesNotExist:
            raise Http404
        tile = file.tile
        if tile is None:
            return error(_("This file does not belong to a tile"), 400)

        if not user_is_resource_reviewer(request.user) or not request.user.has_perm(
            "write_nodegroup", tile.nodegroup
        ):
            return error(_("You do not have permission to rename this file"), 403)
        if tile.provisionaledits:
            return error(_("This photo has edits awaiting review"), 409)

        node_id, entry = find_entry(tile, fileid)
        if entry is None:
            return error(_("This image has no file in storage to rename"), 400)

        storage = file.path.storage
        old_path = file.path.name
        requested = JSONDeserializer().deserialize(request.body).get("name", "").strip()
        old_ext = os.path.splitext(old_path)[1]
        if not requested:
            return error(name_error(storage, requested), 400)
        if not os.path.splitext(requested)[1]:
            requested += old_ext
        if os.path.splitext(requested)[1].lower() != old_ext.lower():
            return error(_("The file extension must stay %s") % old_ext, 400)
        new_name = requested
        message = name_error(storage, new_name)
        if message:
            return error(message, 400)

        new_path = os.path.join(settings.UPLOADED_FILES_DIR, new_name)
        if new_path == old_path:
            return JSONResponse(
                {"file_id": str(fileid), "name": new_name, "path": new_path}
            )

        if storage.exists(new_path) or (
            models.File.objects.filter(path=new_path).exclude(pk=file.pk).exists()
        ):
            return error(_("A file named %s already exists") % new_name, 409)

        shared = is_shared(tile, node_id, fileid)

        try:
            copied = copy_blob(storage, old_path, new_path)
        except (FileNotFoundError, ResourceNotFoundError):
            return error(
                _(
                    "This file was changed by someone else; reload the page and try again"
                ),
                409,
            )
        if not copied:
            return error(_("The file could not be copied"), 500)

        resource = Resource.objects.get(pk=tile.resourceinstance_id)
        # Written straight to TileModel: a request-driven Tile.save would run the file-list
        # post_tile_save, which deletes the old File (and its blob) that other versions still use.
        try:
            with transaction.atomic():
                if shared:
                    # thumbnail_data is copied so File.save() need not download the blob to rebuild it.
                    target = models.File.objects.create(
                        path=new_path, tile=tile, thumbnail_data=file.thumbnail_data
                    )
                    entry["file_id"] = str(target.pk)
                    entry["url"] = settings.MEDIA_URL + str(target.pk)
                else:
                    target = file
                    file.path.name = new_path
                    file.save(update_fields=["path"])
                entry["path"] = new_path
                entry["name"] = new_name
                tile.save(update_fields=["data"])
                resource.save_descriptors()
        except Exception:
            # Core deletes the old file from local disk when File.path changes, and the rollback does not bring it back.
            if not shared and not storage.exists(old_path):
                copy_blob(storage, new_path, old_path)
            storage.delete(new_path)
            raise

        def finish():
            if not shared:
                storage.delete(old_path)
            read_metadata.cache_clear()
            resource.index()

        transaction.on_commit(finish)
        return JSONResponse(
            {
                "file_id": str(target.pk),
                "name": new_name,
                "path": new_path,
                "url": settings.MEDIA_URL + str(target.pk),
            }
        )
