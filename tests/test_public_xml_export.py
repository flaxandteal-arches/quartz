"""Unit tests for the Heritage Item XML register export helpers.

Pure logic only (no database): value extraction, place collection and XML
building. The Public and Entered selection and the end-to-end command are
exercised against a seeded DB by hand.

Run:
    python manage.py test tests.test_public_xml_export --settings="tests.test_settings"
"""

import xml.etree.ElementTree as ET
from io import BytesIO
from types import SimpleNamespace
from unittest import mock
from uuid import uuid4

from django.http import HttpResponse, QueryDict
from django.test import SimpleTestCase

from quartz.views.search_export import (
    NO_PLACES,
    export_summary,
    get_search_resource_ids,
)
from quartz.utils.public_xml_export import (
    CRITERION_DETAILS,
    NAMESPACE,
    build_xml_tree,
    choose_names,
    clean_text,
    collect_place,
    criterion_type,
    pick_text,
    place_to_element,
    reference_labels,
    register_date,
    resolve_exportable_resource_ids,
    write_xml_tree,
)

NS = {"q": NAMESPACE}


def ref(*labels, language="en"):
    return [
        {
            "uri": "u",
            "list_id": "l",
            "labels": [
                {
                    "id": "i",
                    "value": v,
                    "language_id": language,
                    "valuetype_id": "prefLabel",
                    "list_item_id": "x",
                }
                for v in labels
            ],
        }
    ]


def text(value, language="en"):
    return {language: {"value": value, "direction": "ltr"}}


def node(nodeid, nodegroup_id):
    return SimpleNamespace(nodeid=nodeid, nodegroup_id=nodegroup_id)


def tile(nodegroup_id, data, tileid=None, parent=None):
    return SimpleNamespace(
        nodegroup_id=nodegroup_id, data=data, tileid=tileid, parenttile_id=parent
    )


NODES = {
    "primary_reference_number": node("n-reg", "g-reg"),
    "monument_name": node("n-name", "g-name"),
    "monument_name_use_type": node("n-name-use", "g-name"),
    "monument_name_currency": node("n-name-cur", "g-name"),
    "description": node("n-desc", "g-desc"),
    "description_type": node("n-desc-type", "g-desc"),
    "street_value": node("n-street", "g-addr"),
    "building_number_value": node("n-num", "g-addr"),
    "full_address": node("n-full", "g-addr"),
    "suburbs": node("n-suburb", "g-addr"),
    "locality_value": node("n-locality", "g-addr"),
    "lga": node("n-lga", "g-addr"),
    "monument_type": node("n-type", "g-type"),
    "functional_type": node("n-theme", "g-theme"),
    "designation_or_protection_type": node("n-status", "g-desig"),
    "designation_start_date": node("n-start", "g-desig"),
    "land_use_assessment_start_date": node("n-landuse", "g-landuse"),
    "local_heritage_list_criteria_type": node("n-crit", "g-desig"),
    "designation_description": node("n-sos", "g-sos"),
}


class ValueExtractionTests(SimpleTestCase):
    def test_pick_text_prefers_language_then_first(self):
        self.assertEqual(pick_text(text("Hi")), "Hi")
        self.assertEqual(pick_text({"fr": {"value": "Salut"}}), "Salut")
        self.assertEqual(
            pick_text({"en": {"value": "Hi"}, "fr": {"value": "Salut"}}, "fr"),
            "Salut",
        )

    def test_pick_text_handles_numbers_and_empty(self):
        self.assertEqual(pick_text(600001), "600001")
        self.assertEqual(pick_text(600001.0), "600001")
        self.assertIsNone(pick_text(None))
        self.assertIsNone(pick_text(text("   ")))

    def test_clean_text_strips_xml_illegal_characters(self):
        self.assertEqual(clean_text(" a\x00b\x0bc "), "abc")

    def test_reference_labels(self):
        self.assertEqual(reference_labels(ref("Hangar")), ["Hangar"])
        self.assertEqual(reference_labels(None), [])
        self.assertEqual(reference_labels("junk"), [])
        self.assertEqual(reference_labels(ref("Salut", language="fr")), ["Salut"])

    def test_register_date_uses_the_register_file_format(self):
        self.assertEqual(register_date("2010-10-08"), "2010-10-08 00:00:00")
        self.assertEqual(
            register_date("2010-10-08T00:00:00.000Z"), "2010-10-08 00:00:00"
        )
        self.assertIsNone(register_date(None))
        self.assertIsNone(register_date("not a date"))

    def test_criterion_type_and_wording_cover_a_to_h(self):
        self.assertEqual(criterion_type("A"), "Criterion A")
        self.assertEqual(criterion_type("Protected Area"), "Protected Area")
        self.assertEqual(
            sorted(CRITERION_DETAILS), [f"Criterion {c}" for c in "ABCDEFGH"]
        )


class NameTests(SimpleTestCase):
    def test_register_name_prefers_use_type_then_current(self):
        names = [
            ("Old Name", "Former", "Former"),
            ("Registered Name", "Registered", "Current"),
            ("Primary Name", "Primary", "Current"),
        ]
        primary, alternates = choose_names(names)
        self.assertEqual(primary, "Registered Name")
        self.assertEqual(alternates, ["Old Name", "Primary Name"])

    def test_unmarked_names_fall_back_to_current_then_alphabetical(self):
        primary, alternates = choose_names(
            [("B", None, "Former"), ("C", None, "Current"), ("A", None, "Current")]
        )
        self.assertEqual((primary, alternates), ("A", ["B", "C"]))

    def test_no_names_and_duplicate_alternates(self):
        self.assertEqual(choose_names([]), (None, []))
        self.assertEqual(
            choose_names([("X", "Primary", None), ("X", "Alternative", None)]),
            ("X", []),
        )


class CollectAndBuildTests(SimpleTestCase):
    def tiles(self):
        return [
            tile("g-reg", {"n-reg": 602764}),
            tile(
                "g-name",
                {
                    "n-name": text("Kingaroy Peanut Silos"),
                    "n-name-use": ref("Registered"),
                    "n-name-cur": ref("Current"),
                },
            ),
            tile(
                "g-name",
                {"n-name": text("Peanut Silos"), "n-name-use": ref("Alternative")},
            ),
            tile(
                "g-desc",
                {"n-desc": text("<p>Desc</p>"), "n-desc-type": ref("Description")},
            ),
            tile(
                "g-desc", {"n-desc": text("<p>Hist</p>"), "n-desc-type": ref("History")}
            ),
            tile(
                "g-desc",
                {"n-desc": text("<p>Skipped</p>"), "n-desc-type": ref("Abstract")},
            ),
            tile(
                "g-addr",
                {
                    "n-num": text("117-131"),
                    "n-street": text("Haly Street"),
                    "n-suburb": ref("KINGAROY"),
                    "n-lga": ref("SOUTH BURNETT REGIONAL COUNCIL"),
                },
            ),
            tile("g-type", {"n-type": ref("Silo")}),
            tile("g-type", {"n-type": ref("Silo")}),
            tile("g-theme", {"n-theme": ref("05 Developing economies")}),
            # As in the register data: the status on one tile, each criterion
            # on its own tile with no status.
            tile(
                "g-desig",
                {"n-status": ref("Entered"), "n-start": "2010-10-08"},
                tileid="t-entered",
            ),
            tile("g-desig", {"n-crit": ref("D")}, tileid="t-d"),
            tile("g-desig", {"n-crit": ref("A")}, tileid="t-a"),
            tile("g-sos", {"n-sos": text("<p>A statement</p>")}, parent="t-a"),
            tile("g-sos", {"n-sos": text("<p>D statement</p>")}, parent="t-d"),
            tile("g-other", {"n-x": "ignored"}),
        ]

    def test_collect_place(self):
        place = collect_place(self.tiles(), NODES)
        self.assertEqual(place["register_id"], "602764")
        self.assertEqual(place["name"], "Kingaroy Peanut Silos")
        self.assertEqual(place["alternate_names"], ["Peanut Silos"])
        self.assertEqual(place["description"], "<p>Desc</p>")
        self.assertEqual(place["history"], "<p>Hist</p>")
        self.assertEqual(place["street_address"], "117-131 Haly Street")
        self.assertEqual(place["suburb"], "KINGAROY")
        self.assertEqual(place["lga"], "SOUTH BURNETT REGIONAL COUNCIL")
        self.assertEqual(place["register_entry_date"], "2010-10-08 00:00:00")
        self.assertEqual(place["place_types"], ["Silo"])  # de-duplicated
        self.assertEqual(place["themes"], ["05 Developing economies"])

    def test_each_criterion_gets_its_own_statement_via_the_parent_tile(self):
        place = collect_place(self.tiles(), NODES)
        self.assertEqual(
            place["criteria"],
            [("A", "<p>A statement</p>"), ("D", "<p>D statement</p>")],
        )

    def test_statement_without_a_parent_criterion_is_not_attached(self):
        tiles = self.tiles() + [tile("g-sos", {"n-sos": text("orphan")}, parent="nope")]
        statements = [s for _, s in collect_place(tiles, NODES)["criteria"]]
        self.assertNotIn("orphan", statements)

    def test_only_the_entered_date_is_the_register_entry_date(self):
        tiles = [
            tile(
                "g-desig",
                {"n-status": ref("Removed"), "n-start": "2020-01-01"},
                tileid="t1",
            ),
            tile(
                "g-desig",
                {"n-status": ref("Entered"), "n-start": "2010-10-08"},
                tileid="t2",
            ),
        ]
        self.assertEqual(
            collect_place(tiles, NODES)["register_entry_date"], "2010-10-08 00:00:00"
        )

    def test_criteria_of_non_entered_designations_are_not_exported(self):
        tiles = [
            tile(
                "g-desig",
                {"n-status": ref("Entered"), "n-crit": ref("A")},
                tileid="t-entered",
            ),
            tile(
                "g-desig",
                {"n-status": ref("Removed"), "n-crit": ref("C")},
                tileid="t-removed",
            ),
            tile("g-sos", {"n-sos": text("<p>A</p>")}, parent="t-entered"),
            tile("g-sos", {"n-sos": text("<p>C</p>")}, parent="t-removed"),
        ]
        self.assertEqual(collect_place(tiles, NODES)["criteria"], [("A", "<p>A</p>")])

    def test_a_piped_main_name_is_kept_whole(self):
        tiles = [
            tile(
                "g-name",
                {
                    "n-name": text("Morayfield Plantation | 700014"),
                    "n-name-use": ref("Primary"),
                },
            )
        ]
        place = collect_place(tiles, NODES)
        self.assertEqual(place["name"], "Morayfield Plantation | 700014")
        self.assertEqual(place["alternate_names"], [])

    def test_a_criterion_loaded_twice_is_exported_once(self):
        tiles = [
            tile("g-desig", {"n-crit": ref("A")}, tileid="t1"),
            tile("g-desig", {"n-crit": ref("A")}, tileid="t2"),
            tile("g-sos", {"n-sos": text("Same.")}, parent="t1"),
            tile("g-sos", {"n-sos": text("Same.")}, parent="t2"),
        ]
        self.assertEqual(collect_place(tiles, NODES)["criteria"], [("A", "Same.")])

    def test_multiple_descriptions_are_joined_with_a_space(self):
        tiles = [
            tile(
                "g-desc", {"n-desc": text("First."), "n-desc-type": ref("Description")}
            ),
            tile(
                "g-desc", {"n-desc": text("Second."), "n-desc-type": ref("Description")}
            ),
            tile("g-desc", {"n-desc": text("Old."), "n-desc-type": ref("History")}),
            tile("g-desc", {"n-desc": text("Older."), "n-desc-type": ref("History")}),
        ]
        place = collect_place(tiles, NODES)
        self.assertEqual(place["description"], "First. Second.")
        self.assertEqual(place["history"], "Old. Older.")

    def test_multiple_statements_for_one_criterion_are_joined_with_a_space(self):
        tiles = [
            tile(
                "g-desig", {"n-status": ref("Entered"), "n-crit": ref("A")}, tileid="t"
            ),
            tile("g-sos", {"n-sos": text("One.")}, parent="t"),
            tile("g-sos", {"n-sos": text("Two.")}, parent="t"),
        ]
        self.assertEqual(collect_place(tiles, NODES)["criteria"], [("A", "One. Two.")])

    def test_address_falls_back_to_full_address_and_locality(self):
        tiles = [
            tile("g-addr", {"n-full": text("1 Main St"), "n-locality": text("TOWN")})
        ]
        place = collect_place(tiles, NODES)
        self.assertEqual(place["street_address"], "1 Main St")
        self.assertEqual(place["suburb"], "TOWN")

    def test_one_suburb_and_lga_with_the_label_before_locality_text(self):
        tiles = [
            tile("g-addr", {"n-locality": text("Between the hotel and the river")}),
            tile("g-addr", {"n-suburb": ref("TOWN"), "n-lga": ref("ONE COUNCIL")}),
            tile("g-addr", {"n-suburb": ref("OTHER"), "n-lga": ref("TWO COUNCIL")}),
        ]
        place = collect_place(tiles, NODES)
        self.assertEqual((place["suburb"], place["lga"]), ("TOWN", "ONE COUNCIL"))

    def test_land_use_date_is_the_register_entry_date(self):
        tiles = self.tiles() + [tile("g-landuse", {"n-landuse": "1992-08-21"})]
        self.assertEqual(
            collect_place(tiles, NODES)["register_entry_date"], "1992-08-21 00:00:00"
        )

    def test_names_held_in_one_value_become_separate_alternates(self):
        tiles = self.tiles() + [
            tile(
                "g-name",
                {
                    "n-name": text(
                        "Edge Hill Nursery | Cairns Botanic Gardens ||Kuranda |"
                    ),
                    "n-name-use": ref("Alternative"),
                },
            )
        ]
        self.assertEqual(
            collect_place(tiles, NODES)["alternate_names"],
            ["Cairns Botanic Gardens", "Edge Hill Nursery", "Kuranda", "Peanut Silos"],
        )

    def test_missing_node_leaves_field_empty(self):
        nodes = {k: v for k, v in NODES.items() if k != "lga"}
        self.assertIsNone(collect_place(self.tiles(), nodes)["lga"])

    def test_element_order_matches_the_register_file(self):
        el = place_to_element(collect_place(self.tiles(), NODES))
        tags = [c.tag.replace("{%s}" % NAMESPACE, "") for c in el]
        self.assertEqual(
            tags,
            [
                "place_ref",
                "name",
                "description",
                "history",
                "street_address",
                "suburb",
                "lga",
                "register_entry_date",
                "alternate_name",
                "criterion",
                "criterion",
                "place_type",
                "thematic_framework",
            ],
        )
        self.assertEqual(el.get("type"), "State Heritage")

    def test_criterion_element_has_type_detail_and_statement(self):
        el = place_to_element(collect_place(self.tiles(), NODES))
        criterion = el.findall("q:criterion", NS)[0]
        self.assertEqual(criterion.get("type"), "Criterion A")
        self.assertEqual(criterion.get("detail"), CRITERION_DETAILS["Criterion A"])
        self.assertEqual(criterion.text, "<p>A statement</p>")

    def test_empty_optional_elements_are_omitted(self):
        el = place_to_element(collect_place([tile("g-reg", {"n-reg": 5})], NODES))
        self.assertEqual([c.tag.split("}")[1] for c in el], ["place_ref"])

    def test_tree_is_namespaced_sorted_numerically_and_round_trips(self):
        def place(ref_id):
            return place_to_element(
                collect_place([tile("g-reg", {"n-reg": ref_id})], NODES)
            )

        tree = build_xml_tree(
            [(place(10), "10", "c"), (place(9), "9", "a"), (place(None), None, "b")]
        )
        buffer = BytesIO()
        write_xml_tree(tree, buffer)
        data = buffer.getvalue()
        self.assertTrue(
            data.startswith(
                b'\xef\xbb\xbf<?xml version="1.0" encoding="utf-8" standalone="yes"?>\r\n'
            )
        )
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""))
        raw = data.decode("utf-8-sig")
        self.assertIn(f'<heritage_places xmlns="{NAMESPACE}">', raw)
        root = ET.fromstring(data)
        self.assertEqual(root.tag, "{%s}heritage_places" % NAMESPACE)
        refs = [p.findtext("q:place_ref", namespaces=NS) for p in root]
        self.assertEqual(refs, ["9", "10", None])
        # Text is escaped HTML, as in the register file.
        el = place_to_element(collect_place(self.tiles(), NODES))
        buffer = BytesIO()
        write_xml_tree(build_xml_tree([(el, "602764", "x")]), buffer)
        self.assertIn("&lt;p&gt;Desc&lt;/p&gt;", buffer.getvalue().decode("utf-8"))


MODULE = "quartz.utils.public_xml_export"


class ResolveExportableTests(SimpleTestCase):
    """Draft/Final resolution, with the database lookups patched out."""

    def setUp(self):
        self.draft, self.final, self.old = uuid4(), uuid4(), uuid4()
        self.group = uuid4()
        self.loose = uuid4()  # a Heritage Item with no version history
        self.public = set()
        self.heritage = set()
        self.versioned = set()
        self.has_final = True

        def final_ids(draft_ids):
            groups = {self.group} if draft_ids else set()
            if self.has_final:
                return [self.final] * len(groups), [], {}
            return [], list(groups), {}

        patches = {
            "_heritage_item_ids": lambda ids: [i for i in ids if i in self.heritage],
            "_version_membership": lambda ids: (
                {i for i in ids if i in self.versioned},
                {self.group} if any(i in self.versioned for i in ids) else set(),
            ),
            "_draft_ids_in_groups": lambda groups: [self.draft] if groups else [],
            "_active_ids": lambda ids: list(ids),
            "public_resource_ids": lambda ids: {i for i in ids if i in self.public},
            "get_final_resource_ids": final_ids,
        }
        for name, fn in patches.items():
            p = mock.patch(f"{MODULE}.{name}", side_effect=fn)
            p.start()
            self.addCleanup(p.stop)

        self.heritage |= {self.draft, self.final, self.old, self.loose}
        self.versioned |= {self.draft, self.final, self.old}

    def test_draft_in_results_exports_the_final_not_the_draft(self):
        self.public.add(self.draft)
        ids, missing = resolve_exportable_resource_ids([self.draft])
        self.assertEqual(ids, [self.final])
        self.assertEqual(missing, [])

    def test_every_version_of_a_group_gives_one_place(self):
        self.public.add(self.draft)
        ids, _ = resolve_exportable_resource_ids([self.draft, self.final, self.old])
        self.assertEqual(ids, [self.final])

    def test_private_draft_blocks_a_public_final(self):
        self.public.add(self.final)  # Final says public, Draft does not
        ids, _ = resolve_exportable_resource_ids([self.final, self.draft])
        self.assertEqual(ids, [])

    def test_group_without_a_final_is_reported_and_skipped(self):
        self.public.add(self.draft)
        self.has_final = False
        ids, missing = resolve_exportable_resource_ids([self.draft])
        self.assertEqual(ids, [])
        self.assertEqual(missing, [self.group])

    def test_unversioned_item_needs_to_be_public(self):
        self.assertEqual(resolve_exportable_resource_ids([self.loose]), ([], []))
        self.public.add(self.loose)
        self.assertEqual(
            resolve_exportable_resource_ids([self.loose]), ([self.loose], [])
        )

    def test_other_graphs_and_empty_input_are_ignored(self):
        self.assertEqual(resolve_exportable_resource_ids([uuid4()]), ([], []))
        self.assertEqual(resolve_exportable_resource_ids([]), ([], []))

    def test_accepts_string_ids(self):
        self.public.add(self.draft)
        ids, _ = resolve_exportable_resource_ids([str(self.draft)])
        self.assertEqual(ids, [self.final])


class ExportSummaryTests(SimpleTestCase):
    def result(self, **overrides):
        return {**NO_PLACES, **overrides}

    def test_reports_exported_and_each_kind_of_skip(self):
        summary = export_summary(
            10,
            self.result(count=6, skipped_not_public=2, skipped_not_entered=2),
        )
        self.assertEqual(summary, "6 places exported, 2 not Public, 2 not Entered")

    def test_results_dropped_before_export_are_counted(self):
        summary = export_summary(10, self.result(count=6))
        self.assertIn("6 places exported", summary)
        self.assertIn("4 not exportable", summary)

    def test_singular_and_nothing_skipped(self):
        self.assertEqual(export_summary(1, self.result(count=1)), "1 place exported")

    def test_nothing_resolved(self):
        self.assertIn("3 not exportable", export_summary(3, NO_PLACES))


class SearchResourceIdsTests(SimpleTestCase):
    def test_search_runs_for_export_without_tiles(self):
        seen = {}
        rid = uuid4()

        def search(request):
            seen.update(request.GET.dict())
            return HttpResponse(
                f'{{"results": {{"hits": {{"hits": [{{"_id": "{rid}"}}]}}}}}}'
            )

        request = SimpleNamespace(GET=QueryDict("tiles=true&format=xml"))
        with (
            mock.patch(
                "quartz.views.search_export.reverse", return_value="/search/resources"
            ),
            mock.patch(
                "quartz.views.search_export.resolve", return_value=(search, (), {})
            ),
        ):
            self.assertEqual(get_search_resource_ids(request), [rid])
        self.assertFalse(seen["tiles"])
        self.assertTrue(seen["export"])
