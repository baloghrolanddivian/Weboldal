import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from uuid import uuid4

from manufacturing.common import load_selection_state, save_selection_state, sync_front_missing_state, sync_korpusz_missing_state

from . import recut


PART = "AFE_563x505_AGS"
SESSION = {"rows": [
    {"part_number": PART, "description": "A.fen. 563x505x18", "icg_code": "Agyag szürke"},
    {"part_number": "FOL_505x563_AGS", "description": "Felső oldal", "icg_code": "Agyag szürke"},
    {"part_number": "AFE_563x505_BI", "description": "Bianco", "icg_code": "Bianco"},
]}


class RecutTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.client.run_procedure.side_effect = self.procedure
        self.client.get_json.side_effect = self.locations
        self.payload = dict(colour="Agyag szurke", width=505, height=563, part_number=PART,
                            quantity=1, request_id=str(uuid4()))

    @staticmethod
    def procedure(checkpoint, tab, procedure, payload):
        assert (checkpoint, tab) == (135, 221)
        if procedure == 1:
            item = 11 if payload["scan"] == PART else 12
            return 200, json.dumps({"returnValue": 0, "array": {"data": [
                {"itmId": item, "lotId": None, "transUomCode": "DB   ", "glcId": 1},
            ]}})
        if procedure == 3:
            return 200, json.dumps({"returnValue": 0, "array": {"data": [{"glcId": 1, "glcCode": "UNDEFINED"}]}})
        return 200, json.dumps({"returnValue": 0})

    @staticmethod
    def locations(path, query, **_):
        rows = [{"lcId": 99, "quantity": 100}]
        if path.endswith("/11/stockinglocations"):
            rows.append({"lcId": 5, "quantity": 2})
        return 200, json.dumps({"data": rows})

    def test_find_only_matching_parts_with_stock_in_felkesz(self):
        matches = recut.search_parts(SESSION, "Agyag szurke", "505", "563", client=self.client)
        self.assertEqual([(row["part_number"], row["available"]) for row in matches], [(PART, 2)])
        self.assertEqual({call.args[2] for call in self.client.run_procedure.call_args_list}, {1})

    def test_negative_stock_allows_a_negative_receipt(self):
        self.assertEqual(recut.list_colours(SESSION), ["Agyag szürke", "Bianco"])
        self.client.get_json.side_effect = None
        self.client.get_json.return_value = (200, json.dumps({"data": [{"lcId": 5, "quantity": -160}]}))
        matches = recut.search_parts(SESSION, "Agyag szürke", 505, 563, client=self.client)
        self.assertEqual(next(row["available"] for row in matches if row["part_number"] == PART), -160)
        with TemporaryDirectory() as folder:
            payload = {**self.payload, "mode": "receipt", "quantity": -3}
            booked = recut.book(Path(folder), SESSION, payload, "worker", client=self.client)
        self.assertEqual(booked["quantity"], -3)
        self.assertEqual(self.client.run_procedure.call_args.args[3]["invtTransUomQty"], -3)

    def test_marked_parts_follow_only_the_two_picking_views(self):
        corp = {"name": "Oldallap", "color": "Fehér", "size": "724 x 505 x 18", "edge": "1H", "quantity": 2,
                "doc_key": "osszekeszito"}
        front = {"name": "Ajtó", "color": "Kasmír", "size": "720 x 398 x 18", "quantity": 1,
                 "xmlSourceFile": "Front_osszekeszito.xml"}
        other = dict(corp, name="Kész alkatrész", doc_key="alkatresz_kesz")
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for production, state_key, row in (("100", "row-a", corp), ("101", "row-b", corp), ("101", "row-c", other)):
                with patch("manufacturing.common._korpusz_missing_row_snapshot", return_value=({"key": "group"}, row)):
                    sync_korpusz_missing_state(root, production, [state_key], "red")
            with patch("manufacturing.common._front_missing_row_snapshot", return_value=({"key": "group"}, front)):
                sync_front_missing_state(root, "100", ["row-d"], "red")
            public_rows = {group: [{key: value for key, value in part.items() if key != "id"} for part in rows]
                           for group, rows in recut.marked_parts(root).items()}
            self.assertEqual(public_rows, {
                "korpusz": [{"name": "Oldallap", "colour": "Fehér", "size": "724 x 505 x 18", "edge": "1H", "quantity": 4}],
                "front": [{"name": "Ajtó", "colour": "Kasmír", "size": "720 x 398 x 18", "edge": "", "quantity": 1}],
            })
            sync_korpusz_missing_state(root, "101", ["row-b"], "green")
            sync_front_missing_state(root, "100", ["row-d"], "clear")
            self.assertEqual(recut.marked_parts(root)["korpusz"][0]["quantity"], 2)
            self.assertEqual(recut.marked_parts(root)["front"], [])

    def test_linked_partial_receipts_make_the_picking_row_green_once(self):
        for group, operation, document, sync in (
            ("korpusz", "korpusz_osszekeszites", "osszekeszito", sync_korpusz_missing_state),
            ("front", "front_osszekeszites", "front_osszekeszito", sync_front_missing_state),
        ):
            with self.subTest(group=group), TemporaryDirectory() as folder:
                root = Path(folder)
                manufacturing = root / "manufacturing"
                state_root = manufacturing / operation
                row = {"name": "Oldallap", "color": "Agyag szürke", "size": "563 x 505 x 18", "quantity": 2, "doc_key": document}

                def flag_red():
                    save_selection_state(state_root, "100", "row-a", "red")
                    with patch(f"manufacturing.common._{group}_missing_row_snapshot", return_value=({"key": "group"}, row)):
                        sync(manufacturing, "100", ["row-a"], "red")
                    return recut.marked_parts(manufacturing)[group][0]["id"]

                mark_id = flag_red()
                payload = {**self.payload, "mode": "receipt", "group": group, "marked_id": mark_id, "request_id": str(uuid4())}

                def book(data):
                    return recut.book(root, SESSION, data, "worker", client=self.client, manufacturing_root=manufacturing)

                self.assertEqual(book(payload)["marked_remaining"], 1)
                self.assertEqual(book(payload)["marked_remaining"], 1)
                book({**payload, "mode": "issue", "request_id": str(uuid4())})
                self.assertEqual(load_selection_state(state_root, "100")["row-a"], "red")
                last_receipt = {**payload, "request_id": str(uuid4())}
                with patch.object(recut, "save_selection_state", side_effect=OSError), self.assertRaises(recut.RecutError):
                    book(last_receipt)
                self.assertEqual(load_selection_state(state_root, "100")["row-a"], "red")
                procedure_calls = self.client.run_procedure.call_count
                final = book(last_receipt)
                self.assertEqual(self.client.run_procedure.call_count, procedure_calls)
                self.assertEqual(final["marked_remaining"], 0)
                self.assertTrue(final["production_changed"])
                self.assertEqual(load_selection_state(state_root, "100")["row-a"], "green")
                self.assertEqual(recut.marked_parts(manufacturing)[group], [])
                self.assertEqual(flag_red(), mark_id)
                self.assertEqual(book({**payload, "request_id": str(uuid4())})["marked_remaining"], 1)
                self.assertEqual(load_selection_state(state_root, "100")["row-a"], "red")

    def test_booking_uses_production_server_felkesz_and_is_not_repeated(self):
        with TemporaryDirectory() as folder, patch.object(recut.ShopfloorApiClient, "for_endpoint", return_value=self.client) as connect:
            root = Path(folder)
            self.assertEqual(recut.book(root, SESSION, self.payload, "worker"), {"part_number": PART, "quantity": 1})
            signed = {**self.payload, "mode": "receipt", "quantity": -1}
            self.assertEqual(recut.book(root, SESSION, signed, "worker"), {"part_number": PART, "quantity": -1})
            connect.assert_called_once_with("recut", base_url="https://app01.internal.divian.hu:9000")
            issues = [call.args[3] for call in self.client.run_procedure.call_args_list if call.args[2] == 2]
            self.assertEqual(len(issues), 1)
            self.assertEqual({key: issues[0][key] for key in ("itmId","lcIdFrom","lcIdTo","invtTypeId","invtTransUomQty","transUomCode")},
                             {"itmId":11,"lcIdFrom":5,"lcIdTo":None,"invtTypeId":1,"invtTransUomQty":-1,"transUomCode":"DB   "})

    def test_receipt_uses_positive_adjustment_on_135_221_without_stock_limit(self):
        self.client.get_json.side_effect = None
        self.client.get_json.return_value = (200, json.dumps({"data": [{"lcId": 5, "quantity": -160}]}))
        matches = recut.search_parts(SESSION, "Agyag szürke", 505, 563, mode="receipt", client=self.client)
        self.assertEqual(next(row["available"] for row in matches if row["part_number"] == PART), -160)
        with TemporaryDirectory() as folder:
            root = Path(folder)
            payload = {**self.payload, "mode": "receipt"}
            self.assertEqual(recut.book(root, SESSION, payload, "worker", client=self.client)["quantity"], 1)
            with self.assertRaisesRegex(recut.RecutError, "másik könyveléshez"):
                recut.book(root, SESSION, self.payload, "worker", client=self.client)
        calls = [call.args for call in self.client.run_procedure.call_args_list]
        self.assertTrue(all(call[:2] == (135, 221) for call in calls))
        self.assertEqual([call[2] for call in calls][-3:], [1, 3, 2])
        receipt = calls[-1][3]
        self.assertEqual({key: receipt[key] for key in ("invtTypeId", "invtTransDate", "invtTransUomQty",
                                                       "lcIdFrom", "lcIdTo", "isLocQty", "glcCode")},
                         {"invtTypeId": 1, "invtTransDate": None, "invtTransUomQty": 1,
                          "lcIdFrom": 5, "lcIdTo": None, "isLocQty": False, "glcCode": "UNDEFINED"})

    def test_zero_quantity_and_mismatch_never_send_a_book_request(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            with self.assertRaisesRegex(ValueError, "nullától eltérő"):
                recut.book(root, SESSION, {**self.payload, "quantity": 0}, "worker", client=self.client)
            with self.assertRaisesRegex(recut.RecutError, "nem szerepel"):
                recut.book(root, SESSION, {**self.payload, "request_id": str(uuid4()), "part_number": "AFE_563x505_BI"},
                           "worker", client=self.client)
            self.client.run_procedure.assert_not_called()

    def test_unknown_result_is_not_retried(self):
        def disconnected(checkpoint, tab, procedure, payload):
            if procedure == 2:
                raise TimeoutError
            return self.procedure(checkpoint, tab, procedure, payload)

        self.client.run_procedure.side_effect = disconnected
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for _ in range(2):
                with self.assertRaises(recut.RecutError) as error:
                    recut.book(root, SESSION, self.payload, "worker", client=self.client)
                self.assertTrue(error.exception.uncertain)
            self.assertEqual([call.args[2] for call in self.client.run_procedure.call_args_list], [1, 3, 2])
