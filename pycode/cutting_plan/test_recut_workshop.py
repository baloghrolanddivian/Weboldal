import json
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from manufacturing.common import load_selection_state, save_selection_state
from manufacturing.base.common import load_admin_change
from . import recut, recut_jobs, recut_workshop


class WorkshopTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "jobs"
        self.mfg = Path(folder.name) / "mfg"
        self.mfg.mkdir()
        self.operation = self.mfg / "korpusz_osszekeszites"
        self.skus = {"A_724x505": 11, "B_824x505": 12, "D_2017x550": 13}
        self.catalogues = ({"rows": [{"part_number": part, "description": f"{part[2:]}x18", "icg_code": "Canyon tölgy"}
                                     for part in self.skus]}, None)
        self.moves = []
        self.receipt_error = None
        self.client = Mock()
        self.client.run_procedure.side_effect = self.procedure
        self.client.get_json.return_value = (200, json.dumps({"data": [{"lcId": 5, "quantity": 9}]}))

    def procedure(self, checkpoint, tab, procedure, payload):
        if procedure == 1:
            data = [{"itmId": self.skus[payload["scan"]], "lotId": None, "transUomCode": "DB", "glcId": 1}]
            return 200, json.dumps({"returnValue": 0, "array": {"data": data}})
        if procedure == 3:
            return 200, json.dumps({"returnValue": 0, "array": {"data": [{"glcId": 1, "glcCode": "UNDEFINED"}]}})
        self.moves.append((checkpoint, tab, payload["itmId"], payload["invtTransUomQty"], payload["lcIdFrom"]))
        if payload["invtTransUomQty"] > 0 and self.receipt_error == "failed":
            return 400, json.dumps({"returnValue": 1})
        if payload["invtTransUomQty"] > 0 and self.receipt_error == "unknown":
            raise TimeoutError
        return 200, json.dumps({"returnValue": 0})

    def mark(self, specs):
        rows = {key: {"name": "Alsó oldal", "part_number": sku, "size": size, "quantity": count,
                      "color": "Canyon tölgy", "doc_key": "osszekeszito"}
                for key, sku, size, count in specs}
        (self.mfg / "korpusz-missing.json").write_text(json.dumps({
            "productions": {"123": {"categories": {"test": {"rows": rows}}}},
        }), encoding="utf-8")
        for key in rows:
            save_selection_state(self.operation, "123", key, "red")
        return {part["key"]: part for part in recut_jobs.queue(self.root, self.mfg)["needs"]}

    def payload(self, rows, requested=None, assignments=()):
        data = {"need": rows[0]["id"], "versions": {row["id"]: row["version"] for row in rows}}
        if requested is not None:
            data.update(requested=requested, assignments=list(assignments))
            with patch.object(recut, "_client", return_value=self.client):
                result = recut_jobs.save_request(self.root, self.mfg, data, self.catalogues)
            data["versions"] = {row["id"]: row["version"] for row in result["needs"] if row["id"] in data["versions"]}
        return data

    def complete(self, data, actor="worker"):
        return recut_workshop.complete(self.root, self.mfg, data, actor, self.catalogues, client=self.client)

    def test_partial_group_receives_requested_amount_and_greens_original_rows(self):
        self.client.get_json.return_value = (200, json.dumps({"data": [{"lcId": 5, "quantity": -4}]}))
        rows = self.mark([("a", "A_724x505", "724 x 505 x 18", 4), ("b", "A_724x505", "724 x 505 x 18", 74)])
        payload = self.payload(list(rows.values()), 10, [{"id": "a" * 32, "part_number": "D_2017x550",
                                                        "source_quantity": 2, "quantity": 8}])
        result = self.complete(payload)
        self.assertEqual(result["needs"], [])
        self.assertEqual(result["pending"], [])
        saved, = result["completed"]
        self.assertEqual((saved["colour"], saved["size"], saved["quantity"]), ("Canyon tölgy", "724 x 505 x 18", 10))
        self.assertEqual([(source["source_quantity"], source["quantity"]) for source in saved["sources"]], [(2, 8)])
        self.assertTrue(saved["completed_at"])
        change = load_admin_change(self.mfg)
        self.assertEqual(change["kind"], "recut")
        self.assertTrue(change["revision"])
        with closing(recut_jobs._connect(self.root)) as conn, conn:
            row = conn.execute("SELECT id,plan FROM workshop_jobs").fetchone()
            legacy = json.loads(row["plan"])
            del legacy["cuts"]
            conn.execute("UPDATE workshop_jobs SET plan=? WHERE id=?", (json.dumps(legacy), row["id"]))
        self.assertEqual(recut_jobs.queue(self.root, self.mfg)["completed"], [saved])
        self.assertEqual(self.complete(payload, actor="other")["needs"], [])
        self.assertEqual(load_admin_change(self.mfg), change)
        self.assertEqual(self.moves, [(135, 221, 13, -2, 5), (135, 221, 11, 10, 5)])
        self.assertEqual(load_selection_state(self.operation, "123"), {"a": "green", "b": "green"})

    def test_shared_donor_and_definite_receipt_failure_retry(self):
        specs = [("a", "A_724x505", "724 x 505", 4), ("b", "B_824x505", "824 x 505", 3)]
        rows = self.mark(specs)
        material = "b" * 32
        first = self.payload([rows["a"]], 4, [{"id": material, "part_number": "D_2017x550",
                                               "source_quantity": 2, "quantity": 4}])
        second = self.payload([rows["b"]], 3, [{"id": material, "quantity": 3}])
        self.receipt_error = "failed"
        with self.assertRaisesRegex(recut.RecutError, "elutasította"):
            self.complete(first)
        self.assertEqual(load_admin_change(self.mfg), {})
        self.assertEqual(load_selection_state(self.operation, "123"), {"a": "red", "b": "red"})
        pending = recut_jobs.queue(self.root, self.mfg)["pending"][0]
        self.assertEqual((pending["size"], pending["sources"][0]["quantity"]), ("724 x 505", 4))
        self.assertEqual(pending["operations"], ["korpusz_osszekeszites"])
        self.receipt_error = None
        self.complete({"completion": pending["id"]}, actor="other")
        self.complete(second)
        self.assertEqual(self.moves, [(135, 221, 13, -2, 5), (135, 221, 11, 4, 5), (135, 221, 11, 4, 5), (135, 221, 12, 3, 5)])
        self.assertEqual(load_selection_state(self.operation, "123"), {"a": "green", "b": "green"})

    def test_unknown_receipt_is_not_sent_twice_or_greened(self):
        rows = self.mark([("a", "A_724x505", "724 x 505", 2)])
        payload = self.payload([rows["a"]])
        self.receipt_error = "unknown"
        with self.assertRaises(recut.RecutError) as first:
            self.complete(payload)
        with self.assertRaises(recut.RecutError) as second:
            self.complete(payload)
        self.assertTrue(first.exception.uncertain and second.exception.uncertain)
        self.assertEqual(self.moves, [(135, 221, 11, 2, 5)])
        self.assertEqual(load_selection_state(self.operation, "123"), {"a": "red"})

    def test_completion_updates_front_and_cnc_marks_in_same_group(self):
        row = {"name": "Oldallap", "part_number": "A_724x505", "size": "724 x 505", "quantity": 1,
               "color": "Canyon tölgy", "doc_key": "front_osszekeszito"}
        (self.mfg / "front-missing.json").write_text(json.dumps({
            "productions": {"123": {"categories": {"test": {"rows": {"front": row}}}}},
        }), encoding="utf-8")
        (self.mfg / "recut-cnc.json").write_text(json.dumps({"123": {"cnc": row}}), encoding="utf-8")
        save_selection_state(self.mfg / "front_osszekeszites", "123", "front", "red")
        save_selection_state(self.mfg / "cnc_furas", "123", "cnc", "red")
        rows = recut_jobs.queue(self.root, self.mfg)["needs"]
        result = self.complete(self.payload(rows))
        self.assertEqual(result["needs"], [])
        self.assertEqual(result["completed"][0]["operations"], ["cnc_furas", "front_osszekeszites"])
        self.assertEqual(load_selection_state(self.mfg / "front_osszekeszites", "123"), {"front": "green"})
        self.assertEqual(load_selection_state(self.mfg / "cnc_furas", "123"), {"cnc": "green"})
        self.assertEqual(self.moves, [(135, 221, 11, 2, 5)])
