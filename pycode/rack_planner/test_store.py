"""Tests for the rack planner's persistent domain model."""

from __future__ import annotations

import tempfile
import subprocess
import unittest
from io import BytesIO
from pathlib import Path

from openpyxl import Workbook

from rack_planner.catalog import configure_rack_catalog, import_rack_catalog, load_rack_catalog
from rack_planner.page import render_rack_planner
from rack_planner.store import apply_rack_action, color_hex_for_name, configure_rack_planner, front_family_for, load_rack_state, sync_rack_front_colors


class RackPlannerStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        configure_rack_planner(Path(self.temporary.name))
        configure_rack_catalog(Path(self.temporary.name))

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_complete_rack_shelf_front_flow_persists_and_clamps_position(self) -> None:
        state = apply_rack_action({"action": "create_rack", "name": "A állvány"})
        rack_id = state["racks"][0]["id"]
        state = apply_rack_action({"action": "create_shelf", "rack_id": rack_id, "name": "A/01 polc"})
        shelf_id = state["racks"][0]["shelves"][0]["id"]
        state = apply_rack_action({
            "action": "create_front",
            "shelf_id": shelf_id,
            "name": "Antónia",
            "width_mm": 293,
            "height_mm": 597,
            "color": "Matt fehér",
            "safety_stock": 5,
            "storage_capacity": 20,
        })
        front = state["racks"][0]["shelves"][0]["fronts"][0]
        apply_rack_action({
            "action": "move_front",
            "shelf_id": shelf_id,
            "front_id": front["id"],
            "x_mm": 2700,
            "y_mm": 1050,
        })
        apply_rack_action({
            "action": "rotate_front",
            "shelf_id": shelf_id,
            "front_id": front["id"],
        })
        saved = load_rack_state()["racks"][0]["shelves"][0]["fronts"][0]
        self.assertEqual(saved["x_mm"], 2103)
        self.assertEqual(saved["y_mm"], 453)
        self.assertEqual(saved["rotation"], 90)
        self.assertEqual(saved["color_hex"], "#ecebe6")

    def test_safety_stock_cannot_exceed_nonzero_capacity(self) -> None:
        state = apply_rack_action({"action": "create_rack", "name": "A"})
        state = apply_rack_action({"action": "create_shelf", "rack_id": state["racks"][0]["id"], "name": "1"})
        shelf_id = state["racks"][0]["shelves"][0]["id"]
        with self.assertRaisesRegex(ValueError, "biztonsági készlet"):
            apply_rack_action({
                "action": "create_front", "shelf_id": shelf_id, "width_mm": 293, "height_mm": 597,
                "color": "Matt grafit", "safety_stock": 11, "storage_capacity": 10,
            })

    def test_racks_can_be_reordered_above_or_below_each_other(self) -> None:
        for name in ("A", "B", "C"):
            state = apply_rack_action({"action": "create_rack", "name": name})
        ids = {rack["name"]: rack["id"] for rack in state["racks"]}
        state = apply_rack_action({"action": "reorder_rack", "rack_id": ids["A"], "target_rack_id": ids["C"], "placement": "after"})
        self.assertEqual([rack["name"] for rack in state["racks"]], ["B", "C", "A"])
        state = apply_rack_action({"action": "reorder_rack", "rack_id": ids["A"], "target_rack_id": ids["B"], "placement": "before"})
        self.assertEqual([rack["name"] for rack in state["racks"]], ["A", "B", "C"])

    def test_new_front_is_placed_after_rightmost_with_gap_or_returns_to_start(self) -> None:
        state = apply_rack_action({"action": "create_rack", "name": "A"})
        state = apply_rack_action({"action": "create_shelf", "rack_id": state["racks"][0]["id"], "name": "1"})
        shelf_id = state["racks"][0]["shelves"][0]["id"]
        common = {
            "action": "create_front", "shelf_id": shelf_id, "width_mm": 293, "height_mm": 397,
            "color": "Mf. fehér", "safety_stock": 0, "storage_capacity": 10, "auto_place": True, "snap_gap_mm": 30,
        }
        apply_rack_action({**common, "sku": "NFA_ANT_FFMM_293x397_1"})
        state = apply_rack_action({**common, "sku": "NFA_ANT_FFMM_293x397_2"})
        second = state["racks"][0]["shelves"][0]["fronts"][1]
        self.assertEqual((second["x_mm"], second["y_mm"]), (323, 0))
        state = apply_rack_action({**common, "sku": "NFA_ANT_FFMM_WIDE", "width_mm": 2400})
        third = state["racks"][0]["shelves"][0]["fronts"][2]
        self.assertEqual((third["x_mm"], third["y_mm"]), (0, 0))

    def test_color_range_is_placed_in_one_horizontal_row_atomically(self) -> None:
        state = apply_rack_action({"action": "create_rack", "name": "A"})
        state = apply_rack_action({"action": "create_shelf", "rack_id": state["racks"][0]["id"], "name": "1"})
        shelf_id = state["racks"][0]["shelves"][0]["id"]
        item = {
            "width_mm": 357, "height_mm": 497, "color": "Mf. Antracit",
            "safety_stock": 5, "storage_capacity": 20, "rotation": 0, "x_mm": 0, "y_mm": 0,
        }
        fronts = [{**item, "sku": f"NFA_TEST_{index}", "name": f"Teszt {index}"} for index in range(7)]
        state = apply_rack_action({
            "action": "create_front_range", "shelf_id": shelf_id, "snap_gap_mm": 20, "fronts": fronts,
        })
        placed = state["racks"][0]["shelves"][0]["fronts"]
        self.assertEqual([front["x_mm"] for front in placed], [0, 377, 754, 1131, 1508, 1885, 2262])
        self.assertTrue(all(front["y_mm"] == 0 for front in placed))
        self.assertEqual(state["racks"][0]["shelves"][0]["snap_gap_mm"], 20)

        with self.assertRaisesRegex(ValueError, "nem fér el"):
            apply_rack_action({
                "action": "create_front_range", "shelf_id": shelf_id, "snap_gap_mm": 20,
                "fronts": [{**item, "sku": "NFA_TOO_MUCH", "name": "Nem fér el"}],
            })
        self.assertEqual(len(load_rack_state()["racks"][0]["shelves"][0]["fronts"]), 7)

    def test_snap_gap_is_stored_per_shelf(self) -> None:
        state = apply_rack_action({"action": "create_rack", "name": "A"})
        state = apply_rack_action({
            "action": "create_shelf", "rack_id": state["racks"][0]["id"],
            "name": "1", "snap_gap_mm": 33,
        })
        shelf_id = state["racks"][0]["shelves"][0]["id"]
        self.assertEqual(state["racks"][0]["shelves"][0]["snap_gap_mm"], 33)
        state = apply_rack_action({
            "action": "update_shelf_snap_gap", "shelf_id": shelf_id, "snap_gap_mm": 46,
        })
        self.assertEqual(state["racks"][0]["shelves"][0]["snap_gap_mm"], 46)

    def test_front_color_visually_matches_its_name(self) -> None:
        self.assertEqual(color_hex_for_name("Artizán tölgy"), "#a77843")
        self.assertEqual(color_hex_for_name("Cedar Green"), "#708678")
        self.assertEqual(color_hex_for_name("egyedi tölgy dekor", "#111111"), "#a17243")
        self.assertEqual(color_hex_for_name("egyedi dekor", "#123456"), "#123456")

    def test_front_family_is_recognized_from_sku_or_name(self) -> None:
        self.assertEqual(front_family_for("NFA_ANT_ARF_293x397_KA_NO_F"), "Antónia")
        self.assertEqual(front_family_for("NFA_LU_FEAS_293x397_KA_KO"), "Laura")
        self.assertEqual(front_family_for("NFA_ZI_WTF_293x397_KA_NO_F"), "Zille")
        self.assertEqual(front_family_for("EGYEDI", "Fóliás front Laura"), "Laura")

    def test_catalog_refresh_updates_color_of_placed_front(self) -> None:
        state = apply_rack_action({"action": "create_rack", "name": "A"})
        state = apply_rack_action({"action": "create_shelf", "rack_id": state["racks"][0]["id"], "name": "1"})
        shelf_id = state["racks"][0]["shelves"][0]["id"]
        apply_rack_action({
            "action": "create_front", "shelf_id": shelf_id, "catalog_item_id": "NFA_TEST", "sku": "NFA_TEST",
            "width_mm": 293, "height_mm": 397, "color": "Pure White", "safety_stock": 0, "storage_capacity": 10,
        })
        state = sync_rack_front_colors({"items": [{"id": "NFA_TEST", "color": "SM.fehér fóliás"}]})
        front = state["racks"][0]["shelves"][0]["fronts"][0]
        self.assertEqual(front["color"], "SM.fehér fóliás")
        self.assertEqual(front["color_hex"], "#eeede7")

    def test_page_contains_three_panes_and_physical_dimensions(self) -> None:
        page = render_rack_planner().decode("utf-8")
        self.assertIn('<aside class="rp-pane">', page)
        self.assertEqual(page.count('<section class="rp-pane'), 2)
        self.assertIn("1050 × 2700 mm · fektetve", page)
        self.assertIn("pointerdown", page)
        self.assertIn('id="catalogSize"', page)
        self.assertIn('id="catalogItem"', page)
        self.assertIn('id="frontSku"', page)
        self.assertIn('id="snapToggle"', page)
        self.assertIn('id="snapGap"', page)
        self.assertIn('id="bulkFillForm"', page)
        self.assertIn('id="bulkColorOrder"', page)
        self.assertIn("const COLOR_ORDER", page)
        self.assertIn("action:'create_front_range'", page)
        self.assertIn('type="number" min="0" max="1000" step="1" value="20"', page)
        self.assertIn("normalizeSnapGap", page)
        self.assertIn("update_shelf_snap_gap", page)
        self.assertIn("snap ${shelfSnapGap", page)
        self.assertIn("function snapPosition", page)
        self.assertIn("const familyOf", page)
        self.assertIn("function applyCatalogItem", page)
        self.assertIn("matches.length===1", page)
        self.assertIn("automatikusan kiválasztva", page)
        self.assertIn("function previewFrontFromForm", page)
        self.assertIn("renderStage(previewFrontFromForm())", page)
        self.assertIn('data-drag-rack=', page)
        self.assertIn("action:'reorder_rack'", page)
        self.assertIn("rackPlannerSnap", page)
        self.assertIn("rackPlannerSnapGap", page)
        self.assertIn("event.key!=='Delete'", page)
        self.assertIn("function deleteSelectedFront", page)
        self.assertNotIn("confirm('Törlöd ezt a frontot?')", page)
        self.assertIn('id="visualWorkspace"', page)
        self.assertIn("!event.target.closest('.rp-front')", page)
        script = page.split("<script>", 1)[1].split("</script>", 1)[0]
        script_path = Path(self.temporary.name) / "rack-planner.js"
        script_path.write_text(script, encoding="utf-8")
        result = subprocess.run(["node", "--check", script_path], text=True, capture_output=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_catalog_import_maps_filter_and_stock_fields(self) -> None:
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["Alkatr.-szám", "Alkatr.-leírás", "Biztonsági készlet", "Tárolh.menny.", "HOSSZ", "SZELESSEG", "SZIN.Desc", "SZIN_NETTFR.Desc"])
        sheet.append(["NFA_TEST", "Teszt front 293x597", 5, 20, 293, 597, "Matt fehér", "Mf. Fehér"])
        stream = BytesIO()
        workbook.save(stream)
        catalog = import_rack_catalog("raktárkészlet.xlsx", stream.getvalue())
        self.assertEqual(len(catalog["items"]), 1)
        self.assertEqual(catalog["items"][0]["size"], "293 × 597")
        self.assertEqual(catalog["items"][0]["color"], "Matt fehér")
        self.assertEqual(catalog["items"][0]["safety_stock"], 5)
        self.assertEqual(load_rack_catalog()["items"][0]["storage_capacity"], 20)


if __name__ == "__main__":
    unittest.main()
