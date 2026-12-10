import json
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from . import recut_jobs


class RecutJobTests(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.manufacturing = self.root / "manufacturing"
        self.manufacturing.mkdir()
        self.jobs = self.root / "jobs"

    def test_one_material_can_supply_multiple_needs_and_one_need_multiple_materials(self):
        first, second = self.make_needs()
        a, b = {"id": "a" * 32, "quantity": 1}, {"id": "b" * 32, "quantity": 1}
        with self.live_stock():
            output = self.save(first, 2, [{**a, "part_number": "A_800x505"}, {**b, "part_number": "B_900x550"}])
        self.assertEqual(len(output["materials"]), 2)
        output = self.save(second, 4, [{**a, "quantity": 3}])
        self.assertEqual(sorted(row["quantity"] for row in output["assignments"]), [1, 1, 3])
        self.assertEqual(len([row for row in output["assignments"] if row["material"] == a["id"]]), 2)
        with self.assertRaisesRegex(ValueError, "több"):
            self.save(first, 1, [a, b], version=1)
        with self.assertRaisesRegex(ValueError, "közben módosították"):
            self.save(first, 1, [a])
        output = self.save(first, 0, [], version=1)
        self.assertEqual([row["requested"] for row in output["needs"]], [0, 4])
        self.assertEqual(output["assignments"], [{"need": second, "material": a["id"], "quantity": 3}])

    def make_needs(self):
        row = {"name": "Oldallap", "color": "Canyon tölgy", "size": "724 x 505 x 18", "quantity": 12}
        index = {"productions": {"123": {"categories": {"test": {"rows": {"row-a": row, "row-b": row}}}}}}
        (self.manufacturing / "korpusz-missing.json").write_text(json.dumps(index), encoding="utf-8")
        return [item["id"] for item in recut_jobs.queue(self.jobs, self.manufacturing)["needs"]]

    def catalogues(self):
        rows = [("A_800x505", "Canyon tölgy"), ("B_900x550", "Canyon tölgy"), ("C_720x330", "Canyon tölgy"),
                ("D_800x505", "Fehér"), ("E_800x505", "Canyon tölgy"), ("F_505x900", "Canyon tölgy"),
                ("G_900x500", "Canyon tölgy")]
        return [{"rows": [{"part_number": code, "description": f"{code[2:]}x18", "icg_code": colour, "book_qty": 100}
                          for code, colour in rows]}]

    @contextmanager
    def live_stock(self):
        with (
            patch.object(recut_jobs.recut, "_client"),
            patch.object(recut_jobs.recut, "_lookup_item", side_effect=lambda _, part, mode: (part, "DB")),
            patch.object(recut_jobs.recut, "_stock_quantity", side_effect=lambda _, part, mode: {
                "A_800x505": 9, "B_900x550": 1, "E_800x505": -3,
            }[part]) as stock,
        ):
            yield stock

    def save(self, need, count, assignments, version=0):
        return recut_jobs.save_request(self.jobs, self.manufacturing, {
            "need": need, "requested": count, "version": version, "assignments": assignments,
        }, self.catalogues())

    def test_partial_request_and_live_material_search(self):
        first, _ = self.make_needs()
        output = self.save(first, 2, [])
        self.assertEqual((output["needs"][0]["quantity"], output["needs"][0]["requested"]), (12, 2))
        self.assertEqual(output["assignments"], [])
        with self.live_stock() as stock:
            results = recut_jobs.search_materials(self.jobs, self.manufacturing, first, "720", "330", self.catalogues())
            self.assertEqual([(row["part_number"], row["available"]) for row in results["stock"]],
                             [("A_800x505", 9), ("E_800x505", -3), ("B_900x550", 1)])
            self.assertEqual({call.args[1] for call in stock.call_args_list}, {"A_800x505", "B_900x550", "E_800x505"})
            larger = recut_jobs.search_materials(self.jobs, self.manufacturing, first, "850", "505", self.catalogues())
            self.assertEqual([row["part_number"] for row in larger["stock"]], ["B_900x550"])
            saved = self.save(first, 2, [{"id": "a" * 32, "quantity": 1, "part_number": "E_800x505"}], version=1)
            self.assertEqual(saved["materials"][0]["part_number"], "E_800x505")
        with self.assertRaisesRegex(ValueError, "anyaga vagy vastagsága"):
            self.save(first, 2, [{"id": "b" * 32, "quantity": 1, "part_number": "C_720x330"}], version=2)

    def test_material_search_and_pairing_require_same_family_and_exact_thickness(self):
        row = {"name": "Oldallap", "color": "Fehér", "size": "724 x 505 x 18", "quantity": 2}
        rows = {"board": row, "hdf": {**row, "name": "Hátfal", "size": "724 x 505 x 3", "material_thickness": "2,5"}}
        index = {"productions": {"123": {"categories": {"test": {"rows": rows}}}}}
        (self.manufacturing / "korpusz-missing.json").write_text(json.dumps(index), encoding="utf-8")
        ids = {item["key"]: item["id"] for item in recut_jobs.queue(self.jobs, self.manufacturing)["needs"]}
        catalogues = [{"rows": [
            {"part_number": code, "description": description, "icg_code": "Fehér"}
            for code, description in (
                ("BOARD_800x505", "Bútorlap 800x505x18"), ("BOARD_16_800x505", "Bútorlap 800x505x16"),
                ("HFA_800x505", "Hf. színes 800x505x2.5"), ("HDF_3_800x505", "HDF 800×505×3"),
                ("HDF_18_800x505", "HDF 800x505x18"), ("THIN_BOARD_800x505", "Bútorlap 800x505x2,5"),
                ("MDF_800x505", "MDF 800x505x18"), ("UNKNOWN_800x505", "800x505"),
            )
        ]}]
        with patch.object(recut_jobs, "_available", side_effect=list):
            for key, code in (("board", "BOARD_800x505"), ("hdf", "HFA_800x505")):
                result = recut_jobs.search_materials(self.jobs, self.manufacturing, ids[key], 724, 505, catalogues)
                self.assertEqual([source["part_number"] for source in result["stock"]], [code])
            material = "a" * 32
            data = {"need": ids["hdf"], "requested": 1, "version": 0,
                    "assignments": [{"id": material, "part_number": "HFA_800x505", "quantity": 1}]}
            recut_jobs.save_request(self.jobs, self.manufacturing, data, catalogues)
            board = recut_jobs.search_materials(self.jobs, self.manufacturing, ids["board"], 724, 505, catalogues)
            self.assertEqual(board["shared"], [])
            with self.assertRaisesRegex(ValueError, "anyaga vagy vastagsága"):
                recut_jobs.save_request(self.jobs, self.manufacturing, {**data, "need": ids["board"]}, catalogues)

    def test_existing_manual_materials_remain_editable(self):
        first, _ = self.make_needs()
        material = "a" * 32
        with closing(sqlite3.connect(self.jobs / "recut-jobs-production.sqlite3")) as conn, conn:
            conn.execute("INSERT INTO materials VALUES (?,?)", (material, "900 × 550 Canyon tölgy"))
            conn.executemany("INSERT INTO assignments VALUES (?,?,?)", [(first, material, 3), (first, "own", 9)])
        before = recut_jobs.queue(self.jobs, self.manufacturing)
        self.assertEqual(before["materials"][0]["label"], "900 × 550 Canyon tölgy")
        self.assertIsNone(before["materials"][0]["source_quantity"])
        self.assertEqual(before["assignments"], [{"need": first, "material": material, "quantity": 3}])
        after = self.save(first, 2, [{"id": material, "quantity": 2}])
        self.assertEqual(after["assignments"], [{"need": first, "material": material, "quantity": 2}])

    def test_picked_quantity_is_independent_of_cut_quantity_and_shared(self):
        first, second = self.make_needs()
        material = "a" * 32
        pairing = {"id": material, "quantity": 4, "source_quantity": 2, "part_number": "A_800x505"}
        with self.live_stock():
            saved = self.save(first, 4, [pairing])
        self.assertEqual(saved["materials"][0]["source_quantity"], 2)
        self.assertEqual(saved["assignments"][0]["quantity"], 4)
        shared = self.save(second, 1, [{"id": material, "quantity": 1}])
        self.assertEqual(len(shared["materials"]), 1)
        self.assertEqual(shared["materials"][0]["source_quantity"], 2)
        self.assertEqual(sorted(row["quantity"] for row in shared["assignments"]), [1, 4])
        update = {"id": material, "quantity": 1, "source_quantity": 3, "previous_source_quantity": 2}
        changed = self.save(second, 1, [update], version=1)
        self.assertEqual(changed["materials"][0]["source_quantity"], 3)
        with self.assertRaisesRegex(ValueError, "közben módosították"):
            self.save(first, 4, [{**update, "quantity": 4, "source_quantity": 1}], version=1)

    def test_part_identity_combines_source_rows_but_preserves_distinct_parts(self):
        part = {"name": "Alsó oldal", "color": "Canyon tölgy", "size": "824 x 505 x 18", "edge": "1H"}
        specs = {
            "a": {**part, "code": "CON1"}, "b": {**part, "size": "824×505×18", "code": "CON2"},
            "c": {**part, "color": "Fehér"}, "d": {**part, "edge": "2H"},
            "e": {**part, "part_number": "AOL_S_824x505_KTL"},
            "f": {**part, "name": "Oldallap", "itmItemNumber": "aol_s_824x505_ktl"},
            "g": {**part, "part_number": "OTHER_824x505_KTL"},
        }
        index = {"productions": {"123": {"categories": {"test": {"rows": specs}}}}}
        (self.manufacturing / "korpusz-missing.json").write_text(json.dumps(index), encoding="utf-8")
        needs = {row["key"]: row for row in recut_jobs.queue(self.jobs, self.manufacturing)["needs"]}
        self.assertEqual(needs["a"]["part_key"], needs["b"]["part_key"])
        self.assertNotEqual(needs["a"]["id"], needs["b"]["id"])
        self.assertEqual(needs["e"]["part_key"], needs["f"]["part_key"])
        self.assertEqual(len({needs[key]["part_key"] for key in "acdeg"}), 5)

    def test_group_request_saves_total_and_material_across_source_rows(self):
        part = {"name": "Alsó oldal", "color": "Canyon tölgy", "size": "724 x 505 x 18", "edge": "1H"}
        path = self.manufacturing / "korpusz-missing.json"
        source = {key: {**part, "quantity": qty} for key, qty in (("a", 4), ("b", 25), ("c", 49))}
        index = {"productions": {"123": {"categories": {"test": {"rows": source}}}}}
        path.write_text(json.dumps(index), encoding="utf-8")
        rows = recut_jobs.queue(self.jobs, self.manufacturing)["needs"]
        payload = {"need": rows[0]["id"], "versions": {row["id"]: 0 for row in rows},
                   "requested": 10, "assignments": []}
        saved = recut_jobs.save_request(self.jobs, self.manufacturing, payload, self.catalogues())
        self.assertEqual(sum(row["quantity"] for row in saved["needs"]), 78)
        self.assertEqual(sum(row["requested"] for row in saved["needs"]), 10)
        self.assertEqual(saved["assignments"], [])
        with self.assertRaisesRegex(ValueError, "közben módosították"):
            recut_jobs.save_request(self.jobs, self.manufacturing, payload, self.catalogues())
        payload["versions"] = {row["id"]: row["version"] for row in saved["needs"]}
        payload["assignments"] = [{"id": "a" * 32, "quantity": 8, "source_quantity": 2, "part_number": "A_800x505"}]
        with self.live_stock():
            saved = recut_jobs.save_request(self.jobs, self.manufacturing, payload, self.catalogues())
        self.assertEqual(sum(row["requested"] for row in saved["needs"]), 10)
        self.assertEqual([row["quantity"] for row in saved["assignments"]], [4, 4])
        self.assertEqual(saved["materials"][0]["source_quantity"], 2)
        source["d"] = {**part, "quantity": 1}
        path.write_text(json.dumps(index), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "összevont tétel közben"):
            recut_jobs.save_request(self.jobs, self.manufacturing, payload, self.catalogues())

    def test_cnc_red_changes_add_and_remove_work(self):
        row = {"row_id": "row-a", "name": "CNC oldallap", "size": "300 x 200 x 3", "quantity": 3,
               "material_thickness": "mixed", "material_thickness_by_source": {"row-a": "2.5"}}
        with (
            patch("manufacturing.base.workflow._load_manufacturing_bundle_cached", return_value={}),
            patch("manufacturing.cnc.sections._manufacturing_cnc_sections",
                  return_value=([{"rows": [row]}], 1, [], "", "")),
        ):
            recut_jobs.sync_cnc(self.manufacturing, "123", ["row-a"], "red")
            first = recut_jobs.queue(self.jobs, self.manufacturing)["needs"][0]
            self.assertEqual((first["department"], first["quantity"]), ("CNC fúró", 3))
            self.assertEqual(first["material_thickness"], "2.5")
            self.save(first["id"], 2, [])
            recut_jobs.sync_cnc(self.manufacturing, "123", ["row-a"], "green")
            self.assertEqual(recut_jobs.queue(self.jobs, self.manufacturing)["needs"], [])
            recut_jobs.sync_cnc(self.manufacturing, "123", ["row-a"], "red")
            reopened = recut_jobs.queue(self.jobs, self.manufacturing)
            self.assertEqual(reopened["needs"][0]["requested"], 3)
            self.assertEqual(reopened["assignments"], [])
