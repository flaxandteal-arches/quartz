"""Tests for renaming a gallery image's stored file.

Run:
    python manage.py test tests.test_file_rename_view --settings="tests.test_settings"
"""

import copy
import json
import os
import tempfile
import uuid
from http import HTTPStatus
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.test import override_settings
from django.test.utils import captured_stdout
from django.urls import reverse

from arches.app.models import models
from arches.app.models.resource import Resource
from arches.app.utils.betterJSONSerializer import JSONDeserializer
from arches.app.utils.data_management.resource_graphs.importer import (
    import_graph as ResourceGraphImporter,
)

from quartz.views.file_rename import is_shared
from quartz.views.image_metadata import read_metadata
from tests.base_test import ArchesTestCase
from tests.test_image_metadata_view import make_image

DO_GRAPH_ID = "a535a235-8481-11ea-a6b9-f875a44e0e11"
FILE_NODE = "file-list-node"


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class FileRenameTests(ArchesTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        with captured_stdout():
            with open("tests/fixtures/resource_graphs/Digital_Object.json") as f:
                ResourceGraphImporter(
                    JSONDeserializer().deserialize(f)["graph"], overwrite_graphs=True
                )
        models.Node.objects.filter(graph_id=DO_GRAPH_ID).update(
            sourcebranchpublication=None
        )
        cls.nodegroup = models.NodeGroup.objects.filter(
            node__graph_id=DO_GRAPH_ID
        ).first()
        cls.superuser = User.objects.create_superuser(
            "fr_super", email="", password="x"
        )

    def setUp(self):
        read_metadata.cache_clear()
        self.client.force_login(self.superuser)
        for target, kwargs in [
            (mock.patch.object(Resource, "index"), {}),
            (mock.patch.object(Resource, "save_descriptors"), {}),
            (
                mock.patch(
                    "quartz.views.file_rename.user_is_resource_reviewer",
                    return_value=True,
                ),
                {},
            ),
        ]:
            target.start()
            self.addCleanup(target.stop)

    def unique(self, stem):
        return f"{stem}_{uuid.uuid4().hex[:8]}.jpg"

    def make_tile(self, name=None, with_entry=True, resource=None, **tile_kwargs):
        name = name or self.unique("photo")
        resource = resource or models.ResourceInstance.objects.create(
            graph_id=DO_GRAPH_ID
        )
        tile = models.TileModel.objects.create(
            resourceinstance=resource, nodegroup=self.nodegroup, data={}, **tile_kwargs
        )
        file = models.File.objects.create(
            path=ContentFile(make_image(), name=name), tile=tile
        )
        tile.data = {
            FILE_NODE: [
                {
                    "file_id": str(file.pk) if with_entry else None,
                    "path": file.path.name,
                    "name": name,
                    "url": f"/files/{file.pk}",
                    "status": "uploaded",
                }
            ]
        }
        tile.save()
        return tile, file

    def rename(self, file, name):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(
                reverse("file_rename", args=[file.pk]),
                json.dumps({"name": name}),
                content_type="application/json",
            )

    def assert_unchanged(self, tile, file, old_path):
        file.refresh_from_db()
        tile.refresh_from_db()
        self.assertEqual(file.path.name, old_path)
        self.assertEqual(tile.data[FILE_NODE][0]["path"], old_path)
        self.assertTrue(file.path.storage.exists(old_path))

    def test_unshared_file_is_renamed_in_place(self):
        tile, file = self.make_tile()
        storage, old_path = file.path.storage, file.path.name
        self.assertEqual(
            read_metadata(str(file.pk))["name"], os.path.basename(old_path)
        )
        new = self.unique("hall")
        new_path = os.path.join(settings.UPLOADED_FILES_DIR, new)

        response = self.rename(file, new)

        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(response.json()["file_id"], str(file.pk))
        tile.refresh_from_db()
        entry = tile.data[FILE_NODE][0]
        self.assertEqual(entry["file_id"], str(file.pk))
        self.assertEqual(entry["path"], new_path)
        self.assertEqual(entry["name"], new)
        self.assertEqual(models.File.objects.get(pk=file.pk).path.name, new_path)
        self.assertTrue(storage.exists(new_path))
        self.assertFalse(storage.exists(old_path))
        self.assertEqual(read_metadata(str(file.pk))["name"], new)

    def make_shared_tile(self, tile):
        return models.TileModel.objects.create(
            resourceinstance=models.ResourceInstance.objects.create(
                graph_id=DO_GRAPH_ID
            ),
            nodegroup=self.nodegroup,
            data=copy.deepcopy(tile.data),
        )

    def test_shared_lookup_matches_only_tiles_holding_the_file(self):
        tile, file = self.make_tile()
        self.assertFalse(is_shared(tile, FILE_NODE, file.pk))
        self.make_tile()
        self.assertFalse(is_shared(tile, FILE_NODE, file.pk))
        self.make_shared_tile(tile)
        self.assertTrue(is_shared(tile, FILE_NODE, file.pk))

    def test_shared_lookup_sees_pending_edits(self):
        tile, file = self.make_tile()
        other, _ = self.make_tile()
        other.provisionaledits = {
            "1": {"value": {FILE_NODE: [{"file_id": str(file.pk)}]}}
        }
        other.save()
        self.assertTrue(is_shared(tile, FILE_NODE, file.pk))

    def test_new_file_row_copies_the_thumbnail(self):
        tile, file = self.make_tile()
        self.make_shared_tile(tile)
        file.thumbnail_data = b"thumb"
        file.save()
        response = self.rename(file, self.unique("hall"))
        new = models.File.objects.get(pk=response.json()["file_id"])
        self.assertEqual(bytes(new.thumbnail_data), b"thumb")

    def test_missing_extension_keeps_the_old_one(self):
        _, file = self.make_tile()
        stem = self.unique("hall")[:-4]
        self.assertEqual(self.rename(file, stem).json()["name"], stem + ".jpg")

    def test_clash_with_file_on_disk_is_refused(self):
        tile, file = self.make_tile()
        old_path = file.path.name
        taken = self.unique("taken")
        file.path.storage.save(
            os.path.join(settings.UPLOADED_FILES_DIR, taken), ContentFile(b"x")
        )
        response = self.rename(file, taken)
        self.assertEqual(response.status_code, HTTPStatus.CONFLICT)
        self.assertIn(taken, response.json()["message"])
        self.assert_unchanged(tile, file, old_path)

    def test_clash_with_another_file_row_is_refused(self):
        tile, file = self.make_tile()
        old_path = file.path.name
        ghost = self.unique("ghost")
        models.File.objects.create(
            path=os.path.join(settings.UPLOADED_FILES_DIR, ghost)
        )
        response = self.rename(file, ghost)
        self.assertEqual(response.status_code, HTTPStatus.CONFLICT)
        self.assertIn(ghost, response.json()["message"])
        self.assert_unchanged(tile, file, old_path)

    def test_bad_names_are_refused(self):
        tile, file = self.make_tile()
        old_path = file.path.name
        for name in ["hall.png", "dir/hall.jpg", "ha$ll.jpg"]:
            with self.subTest(name=name):
                self.assertEqual(
                    self.rename(file, name).status_code, HTTPStatus.BAD_REQUEST
                )
        self.assert_unchanged(tile, file, old_path)

    def assert_name_refused(self, name, message):
        tile, file = self.make_tile()
        old_path = file.path.name
        response = self.rename(file, name)
        self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)
        self.assertEqual(response.json()["message"], message)
        self.assert_unchanged(tile, file, old_path)

    def test_spaces_become_underscores(self):
        _, file = self.make_tile()
        stem = self.unique("hall")[:-4]
        response = self.rename(file, f"my {stem}.jpg")
        self.assertEqual(response.json()["name"], f"my_{stem}.jpg")

    def test_leading_dot_says_so(self):
        self.assert_name_refused(".x.jpg", "A file name can't start with a dot")

    def test_refused_characters_are_named(self):
        self.assert_name_refused(
            "hall (1).jpg", "These characters can't be used in a file name: ( )"
        )

    def test_empty_name_says_so(self):
        self.assert_name_refused("", "Enter a file name")

    def test_legacy_entry_without_file_id_is_refused(self):
        tile, file = self.make_tile(with_entry=False)
        response = self.rename(file, "hall.jpg")
        self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)
        self.assert_unchanged(tile, file, file.path.name)

    def test_without_write_nodegroup_is_forbidden(self):
        tile, file = self.make_tile()
        with mock.patch.object(User, "has_perm", return_value=False):
            response = self.rename(file, "hall.jpg")
        self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)
        self.assert_unchanged(tile, file, file.path.name)

    def test_non_reviewer_is_forbidden(self):
        tile, file = self.make_tile()
        with mock.patch(
            "quartz.views.file_rename.user_is_resource_reviewer", return_value=False
        ):
            response = self.rename(file, "hall.jpg")
        self.assertEqual(response.status_code, HTTPStatus.FORBIDDEN)
        self.assert_unchanged(tile, file, file.path.name)

    def test_pending_provisional_edits_are_refused(self):
        tile, file = self.make_tile(provisionaledits={"1": {"value": {}}})
        response = self.rename(file, "hall.jpg")
        self.assertEqual(response.status_code, HTTPStatus.CONFLICT)
        self.assert_unchanged(tile, file, file.path.name)

    def test_shared_file_is_duplicated_and_the_other_tile_keeps_the_old_one(self):
        tile, file = self.make_tile()
        storage, old_path = file.path.storage, file.path.name
        other = self.make_shared_tile(tile)
        new = self.unique("hall")
        new_path = os.path.join(settings.UPLOADED_FILES_DIR, new)

        response = self.rename(file, new)

        self.assertEqual(response.status_code, HTTPStatus.OK)
        new_id = response.json()["file_id"]
        self.assertNotEqual(new_id, str(file.pk))
        tile.refresh_from_db()
        other.refresh_from_db()
        entry = tile.data[FILE_NODE][0]
        self.assertEqual(entry["file_id"], new_id)
        self.assertEqual(entry["path"], new_path)
        self.assertEqual(entry["name"], new)
        self.assertEqual(entry["url"], settings.MEDIA_URL + new_id)
        self.assertEqual(models.File.objects.get(pk=new_id).path.name, new_path)
        self.assertTrue(storage.exists(new_path))
        self.assertTrue(models.File.objects.filter(pk=file.pk).exists())
        self.assertTrue(storage.exists(old_path))
        self.assertEqual(other.data[FILE_NODE][0]["file_id"], str(file.pk))
        self.assertEqual(other.data[FILE_NODE][0]["path"], old_path)

    def test_same_name_is_a_no_op(self):
        tile, file = self.make_tile()
        old_path = file.path.name
        response = self.rename(file, os.path.basename(old_path))
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assert_unchanged(tile, file, old_path)

    def test_unknown_file_is_404(self):
        url = reverse("file_rename", args=[uuid.uuid4()])
        response = self.client.post(url, "{}", content_type="application/json")
        self.assertEqual(response.status_code, HTTPStatus.NOT_FOUND)

    def test_db_failure_removes_the_new_blob(self):
        tile, file = self.make_tile()
        old_path = file.path.name
        new = self.unique("hall")
        with mock.patch.object(models.TileModel, "save", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.rename(file, new)
        self.assertFalse(
            file.path.storage.exists(os.path.join(settings.UPLOADED_FILES_DIR, new))
        )
        self.assert_unchanged(tile, file, old_path)

    def test_failed_copy_is_500_and_leaves_the_clashing_file_alone(self):
        tile, file = self.make_tile()
        old_path = file.path.name
        new = self.unique("hall")
        new_path = os.path.join(settings.UPLOADED_FILES_DIR, new)
        storage = file.path.storage

        storage_class = type(storage._wrapped)
        real_exists = storage_class.exists

        hidden = [new_path]

        def exists(self_, name):
            if hidden and name == hidden[0]:
                hidden.pop()
                return False
            return real_exists(self_, name)

        winner = storage.save(new_path, ContentFile(b"winner"))
        with mock.patch.object(storage_class, "exists", exists):
            response = self.rename(file, new)
        self.assertEqual(response.status_code, HTTPStatus.INTERNAL_SERVER_ERROR)
        self.assertEqual(winner, new_path)
        with storage.open(new_path) as f:
            self.assertEqual(f.read(), b"winner")
        stem = new[:-4]
        leftovers = [
            n
            for n in storage.listdir(settings.UPLOADED_FILES_DIR)[1]
            if n.startswith(stem)
        ]
        self.assertEqual(leftovers, [new])
        self.assert_unchanged(tile, file, old_path)

    def test_source_gone_is_409_and_changes_nothing(self):
        tile, file = self.make_tile()
        old_path = file.path.name
        file.path.storage.delete(old_path)
        response = self.rename(file, self.unique("hall"))
        self.assertEqual(response.status_code, HTTPStatus.CONFLICT)
        self.assertEqual(
            response.json()["message"],
            "This file was changed by someone else; reload the page and try again",
        )
        file.refresh_from_db()
        tile.refresh_from_db()
        self.assertEqual(file.path.name, old_path)
        self.assertEqual(tile.data[FILE_NODE][0]["path"], old_path)

    def test_second_rename_reads_the_path_afresh(self):
        tile, file = self.make_tile()
        storage, old_path = file.path.storage, file.path.name
        a, b = self.unique("a"), self.unique("b")
        path_a = os.path.join(settings.UPLOADED_FILES_DIR, a)
        path_b = os.path.join(settings.UPLOADED_FILES_DIR, b)

        self.assertEqual(self.rename(file, a).status_code, HTTPStatus.OK)
        self.assertEqual(self.rename(file, a).status_code, HTTPStatus.OK)
        self.assertEqual(self.rename(file, b).status_code, HTTPStatus.OK)

        self.assertEqual(models.File.objects.get(pk=file.pk).path.name, path_b)
        self.assertTrue(storage.exists(path_b))
        self.assertFalse(storage.exists(path_a))
        self.assertFalse(storage.exists(old_path))

    def test_old_blob_survives_a_failed_save(self):
        tile, file = self.make_tile()
        old_path = file.path.name
        with mock.patch.object(models.TileModel, "save", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.rename(file, self.unique("hall"))
        self.assert_unchanged(tile, file, old_path)

    def test_the_file_row_is_locked(self):
        tile, file = self.make_tile()
        select_for_update = models.File.objects.select_for_update
        with mock.patch.object(
            models.File.objects, "select_for_update", side_effect=select_for_update
        ) as locked:
            self.rename(file, self.unique("hall"))
        locked.assert_called_once_with(of=("self",))
