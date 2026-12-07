"""Persistent rack, shelf, and door-front storage."""

from __future__ import annotations

import json
import threading
import uuid
from pathlib import Path


SHELF_WIDTH_MM = 2700
SHELF_HEIGHT_MM = 1050
COLOR_HEX = {
    "Matt fehér": "#ecebe6",
    "Matt grafit": "#45494b",
    "Matt szürke": "#929798",
    "Matt bézs": "#c8b9a2",
    "Matt cappuccino": "#a88c72",
    "Matt provance": "#93a794",
    "Dune Beige": "#c7b79f",
    "Pure White": "#f3f2ec",
    "Cedar Green": "#708678",
    "Mist Grey": "#a5aaa7",
    "Palo Santo Beige": "#b9a78e",
    "Mf. Antracit": "#3e4345",
    "Artizán tölgy": "#a77843",
    "Mf. Krém": "#e4d6b8",
    "Mf. Latte": "#b89473",
    "Mf. Fehér": "#ecebe5",
    "Wotan tölgy": "#8e6037",
    "Rusztikus fehér": "#ddd8c8",
    "Sonoma": "#b48756",
    "Beige": "#c8b79e",
    "Matt Antracit": "#373c3e",
}

_state_path: Path | None = None
_lock = threading.RLock()


def configure_rack_planner(runtime_dir: Path) -> None:
    """Configure the JSON state path for the module."""
    global _state_path
    _state_path = Path(runtime_dir) / "rack-layout.json"


def _path() -> Path:
    if _state_path is None:
        raise RuntimeError("A polctérképező nincs konfigurálva.")
    return _state_path


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _default_state() -> dict:
    return {"version": 1, "racks": []}


def _normalized_rotation(value: object) -> int:
    try:
        return 90 if int(value or 0) % 180 == 90 else 0
    except (TypeError, ValueError):
        return 0


def _normalized_snap_gap(value: object) -> int | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        return min(1000, max(0, int(value)))
    except (TypeError, ValueError):
        return None


def _front_footprint(front: dict) -> tuple[int, int]:
    width = int(front.get("width_mm", 0) or 0)
    height = int(front.get("height_mm", 0) or 0)
    return (height, width) if _normalized_rotation(front.get("rotation")) == 90 else (width, height)


def _clamp_front_position(front: dict) -> None:
    front["rotation"] = _normalized_rotation(front.get("rotation"))
    footprint_width, footprint_height = _front_footprint(front)
    front["x_mm"] = min(max(0, int(front.get("x_mm", 0) or 0)), max(0, SHELF_WIDTH_MM - footprint_width))
    front["y_mm"] = min(max(0, int(front.get("y_mm", 0) or 0)), max(0, SHELF_HEIGHT_MM - footprint_height))


def _place_front_after_rightmost(shelf: dict, front: dict, gap_mm: int) -> None:
    fronts = shelf.get("fronts", [])
    if not fronts:
        front["x_mm"] = 0
        front["y_mm"] = 0
        return
    anchor = max(fronts, key=lambda item: int(item.get("x_mm", 0) or 0) + _front_footprint(item)[0])
    anchor_width, _anchor_height = _front_footprint(anchor)
    front_width, front_height = _front_footprint(front)
    candidate_x = int(anchor.get("x_mm", 0) or 0) + anchor_width + gap_mm
    candidate_y = int(anchor.get("y_mm", 0) or 0)
    if candidate_x + front_width <= SHELF_WIDTH_MM and candidate_y + front_height <= SHELF_HEIGHT_MM:
        front["x_mm"] = candidate_x
        front["y_mm"] = candidate_y
    else:
        front["x_mm"] = 0
        front["y_mm"] = 0


def _place_fronts_in_row(shelf: dict, fronts: list[dict], gap_mm: int) -> None:
    """Place a validated batch in one horizontal row, or fail without mutation."""
    existing = shelf.get("fronts", [])
    start_x = 0
    if existing:
        start_x = max(
            int(item.get("x_mm", 0) or 0) + _front_footprint(item)[0]
            for item in existing
        ) + gap_mm
    cursor_x = start_x
    for front in fronts:
        front_width, front_height = _front_footprint(front)
        if front_height > SHELF_HEIGHT_MM or cursor_x + front_width > SHELF_WIDTH_MM:
            available = max(0, SHELF_WIDTH_MM - start_x)
            raise ValueError(
                f"A kiválasztott {len(fronts)} front nem fér el egymás mellett ezen a polcon "
                f"({available} mm szabad szélesség)."
            )
        front["x_mm"] = cursor_x
        front["y_mm"] = 0
        cursor_x += front_width + gap_mm


def color_hex_for_name(name: object, supplied: object = None) -> str:
    """Return a stable, name-like display color for a front finish."""
    clean_name = str(name or "").strip()
    exact_colors = {label.casefold(): value for label, value in COLOR_HEX.items()}
    normalized = clean_name.casefold()
    if normalized in exact_colors:
        return exact_colors[normalized]

    semantic_colors = (
        (("antracit", "graphite", "grafit"), "#414648"),
        (("pure white", "fehér", "white"), "#eeede7"),
        (("cedar", "green", "zöld", "provance"), "#74897a"),
        (("mist", "grey", "gray", "szürke"), "#a2a8a5"),
        (("beige", "bézs", "dune", "palo santo"), "#c5b49b"),
        (("krém", "cream"), "#e4d6b8"),
        (("latte", "cappuccino"), "#b38f70"),
        (("tölgy", "oak", "wotan", "sonoma", "artizán"), "#a17243"),
    )
    for keywords, color in semantic_colors:
        if any(keyword in normalized for keyword in keywords):
            return color

    custom = str(supplied or "").strip().lower()
    if custom.startswith("#") and len(custom) in {4, 7}:
        return custom
    return "#9aa0a0"


def front_family_for(sku: object, name: object = "") -> str:
    """Recognize the Antónia, Laura, or Zille front family."""
    sku_text = f"_{str(sku or '').upper().strip('_')}_"
    name_text = str(name or "").casefold()
    if "antónia" in name_text or "_ANT_" in sku_text:
        return "Antónia"
    if "laura" in name_text or "_LU_" in sku_text:
        return "Laura"
    if "zille" in name_text or "_ZI_" in sku_text:
        return "Zille"
    return ""


def _load() -> dict:
    path = _path()
    if not path.exists():
        return _default_state()
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return _default_state()
    if not isinstance(value, dict) or not isinstance(value.get("racks"), list):
        return _default_state()
    for rack in value["racks"]:
        for shelf in rack.get("shelves", []):
            shelf["width_mm"] = SHELF_WIDTH_MM
            shelf["height_mm"] = SHELF_HEIGHT_MM
            if "snap_gap_mm" in shelf:
                shelf["snap_gap_mm"] = _normalized_snap_gap(shelf.get("snap_gap_mm"))
            for front in shelf.get("fronts", []):
                front["color_hex"] = color_hex_for_name(front.get("color"), front.get("color_hex"))
                front["family"] = front_family_for(front.get("sku"), front.get("name"))
                _clamp_front_position(front)
    return value


def _save(state: dict) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def load_rack_state() -> dict:
    """Return the current state as a detached JSON-compatible object."""
    with _lock:
        return json.loads(json.dumps(_load(), ensure_ascii=False))


def sync_rack_front_colors(catalog: dict) -> dict:
    """Refresh placed front colors from the imported catalog by item id or SKU."""
    items = catalog.get("items", []) if isinstance(catalog, dict) else []
    by_id = {
        str(item.get("id") or item.get("sku") or ""): item
        for item in items
        if isinstance(item, dict) and (item.get("id") or item.get("sku"))
    }
    with _lock:
        state = _load()
        changed = False
        for rack in state["racks"]:
            for shelf in rack.get("shelves", []):
                for front in shelf.get("fronts", []):
                    key = str(front.get("catalog_item_id") or front.get("sku") or "")
                    item = by_id.get(key)
                    color = str((item or {}).get("color") or "").strip()
                    if not color:
                        continue
                    color_hex = color_hex_for_name(color)
                    if front.get("color") != color or front.get("color_hex") != color_hex:
                        front["color"] = color
                        front["color_hex"] = color_hex
                        changed = True
        if changed:
            _save(state)
        return json.loads(json.dumps(state, ensure_ascii=False))


def _text(value: object, label: str, maximum: int = 80) -> str:
    clean = str(value or "").strip()
    if not clean:
        raise ValueError(f"A(z) {label} megadása kötelező.")
    if len(clean) > maximum:
        raise ValueError(f"A(z) {label} legfeljebb {maximum} karakter lehet.")
    return clean


def _optional_text(value: object, maximum: int) -> str:
    return str(value or "").strip()[:maximum]


def _integer(value: object, label: str, minimum: int, maximum: int) -> int:
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        raise ValueError(f"A(z) {label} csak egész szám lehet.") from None
    if number < minimum or number > maximum:
        raise ValueError(f"A(z) {label} {minimum} és {maximum} közé essen.")
    return number


def _rack(state: dict, rack_id: object) -> dict:
    clean_id = str(rack_id or "")
    for item in state["racks"]:
        if item.get("id") == clean_id:
            return item
    raise ValueError("A kiválasztott állvány nem található.")


def _shelf(state: dict, shelf_id: object) -> tuple[dict, dict]:
    clean_id = str(shelf_id or "")
    for rack in state["racks"]:
        for shelf in rack.get("shelves", []):
            if shelf.get("id") == clean_id:
                return rack, shelf
    raise ValueError("A kiválasztott polc nem található.")


def _front(shelf: dict, front_id: object) -> dict:
    clean_id = str(front_id or "")
    for item in shelf.get("fronts", []):
        if item.get("id") == clean_id:
            return item
    raise ValueError("A kiválasztott front nem található.")


def _front_fields(payload: dict, existing: dict | None = None) -> dict:
    width = _integer(payload.get("width_mm"), "szélesség", 1, SHELF_WIDTH_MM)
    height = _integer(payload.get("height_mm"), "magasság", 1, SHELF_HEIGHT_MM)
    color = _text(payload.get("color"), "szín", 40)
    color_hex = color_hex_for_name(color, payload.get("color_hex"))
    safety_stock = _integer(payload.get("safety_stock", 0), "biztonsági készlet", 0, 100000)
    storage_capacity = _integer(payload.get("storage_capacity", 0), "tárolható mennyiség", 0, 100000)
    if storage_capacity and safety_stock > storage_capacity:
        raise ValueError("A biztonsági készlet nem lehet nagyobb a tárolható mennyiségnél.")
    sku = _optional_text(payload.get("sku"), 100)
    fallback_name = sku or f"{width} × {height} · {color}"
    name = _optional_text(payload.get("name"), 180) or fallback_name
    family = front_family_for(sku, name)
    rotation = _integer(payload.get("rotation", (existing or {}).get("rotation", 0)), "forgatás", 0, 90)
    if rotation not in {0, 90}:
        raise ValueError("A forgatás csak 0° vagy 90° lehet.")
    position_x = _integer(payload.get("x_mm", (existing or {}).get("x_mm", 0)), "X pozíció", 0, SHELF_WIDTH_MM)
    position_y = _integer(payload.get("y_mm", (existing or {}).get("y_mm", 0)), "Y pozíció", 0, SHELF_HEIGHT_MM)
    result = {
        "name": name,
        "family": family,
        "sku": sku,
        "catalog_item_id": _optional_text(payload.get("catalog_item_id"), 100),
        "width_mm": width,
        "height_mm": height,
        "color": color,
        "color_hex": color_hex,
        "safety_stock": safety_stock,
        "storage_capacity": storage_capacity,
        "rotation": rotation,
        "x_mm": position_x,
        "y_mm": position_y,
    }
    _clamp_front_position(result)
    return result


def apply_rack_action(payload: dict) -> dict:
    """Validate and apply one UI action, then return the complete state."""
    if not isinstance(payload, dict):
        raise ValueError("Hibás kérés.")
    action = str(payload.get("action") or "").strip()
    with _lock:
        state = _load()

        if action == "create_rack":
            state["racks"].append({
                "id": _new_id("rack"),
                "name": _text(payload.get("name"), "állványnév"),
                "shelves": [],
            })
        elif action == "rename_rack":
            _rack(state, payload.get("rack_id"))["name"] = _text(payload.get("name"), "állványnév")
        elif action == "reorder_rack":
            rack = _rack(state, payload.get("rack_id"))
            target = _rack(state, payload.get("target_rack_id"))
            placement = str(payload.get("placement") or "before")
            if placement not in {"before", "after"}:
                raise ValueError("Az állvány helyzete csak előtte vagy utána lehet.")
            if rack is not target:
                state["racks"].remove(rack)
                target_index = state["racks"].index(target)
                state["racks"].insert(target_index + (1 if placement == "after" else 0), rack)
        elif action == "delete_rack":
            rack = _rack(state, payload.get("rack_id"))
            state["racks"].remove(rack)
        elif action == "create_shelf":
            rack = _rack(state, payload.get("rack_id"))
            rack.setdefault("shelves", []).append({
                "id": _new_id("shelf"),
                "name": _text(payload.get("name"), "polcnév"),
                "width_mm": SHELF_WIDTH_MM,
                "height_mm": SHELF_HEIGHT_MM,
                "snap_gap_mm": _integer(payload.get("snap_gap_mm", 20), "snap hézag", 0, 1000),
                "fronts": [],
            })
        elif action == "rename_shelf":
            _rack_item, shelf = _shelf(state, payload.get("shelf_id"))
            shelf["name"] = _text(payload.get("name"), "polcnév")
        elif action == "update_shelf_snap_gap":
            _rack_item, shelf = _shelf(state, payload.get("shelf_id"))
            shelf["snap_gap_mm"] = _integer(payload.get("snap_gap_mm"), "snap hézag", 0, 1000)
        elif action == "delete_shelf":
            rack, shelf = _shelf(state, payload.get("shelf_id"))
            rack["shelves"].remove(shelf)
        elif action == "create_front":
            _rack_item, shelf = _shelf(state, payload.get("shelf_id"))
            front = {"id": _new_id("front"), **_front_fields(payload)}
            if payload.get("auto_place") is True:
                gap_mm = _integer(payload.get("snap_gap_mm", 20), "snap hézag", 0, 1000)
                shelf["snap_gap_mm"] = gap_mm
                _place_front_after_rightmost(shelf, front, gap_mm)
            shelf.setdefault("fronts", []).append(front)
        elif action == "create_front_range":
            _rack_item, shelf = _shelf(state, payload.get("shelf_id"))
            raw_fronts = payload.get("fronts")
            if not isinstance(raw_fronts, list) or not raw_fronts:
                raise ValueError("Legalább egy frontot ki kell választani.")
            if len(raw_fronts) > 100:
                raise ValueError("Egyszerre legfeljebb 100 front helyezhető el.")
            gap_mm = _integer(payload.get("snap_gap_mm", 20), "snap hézag", 0, 1000)
            shelf["snap_gap_mm"] = gap_mm
            fronts = [
                {"id": _new_id("front"), **_front_fields(item)}
                for item in raw_fronts
                if isinstance(item, dict)
            ]
            if len(fronts) != len(raw_fronts):
                raise ValueError("A kiválasztott frontlista hibás.")
            _place_fronts_in_row(shelf, fronts, gap_mm)
            shelf.setdefault("fronts", []).extend(fronts)
        elif action == "update_front":
            _rack_item, shelf = _shelf(state, payload.get("shelf_id"))
            front = _front(shelf, payload.get("front_id"))
            front.update(_front_fields(payload, front))
        elif action == "move_front":
            _rack_item, shelf = _shelf(state, payload.get("shelf_id"))
            front = _front(shelf, payload.get("front_id"))
            x_mm = _integer(payload.get("x_mm"), "vízszintes pozíció", 0, SHELF_WIDTH_MM)
            y_mm = _integer(payload.get("y_mm"), "függőleges pozíció", 0, SHELF_HEIGHT_MM)
            front["x_mm"] = x_mm
            front["y_mm"] = y_mm
            _clamp_front_position(front)
        elif action == "rotate_front":
            _rack_item, shelf = _shelf(state, payload.get("shelf_id"))
            front = _front(shelf, payload.get("front_id"))
            front["rotation"] = 0 if _normalized_rotation(front.get("rotation")) == 90 else 90
            _clamp_front_position(front)
        elif action == "delete_front":
            _rack_item, shelf = _shelf(state, payload.get("shelf_id"))
            shelf["fronts"].remove(_front(shelf, payload.get("front_id")))
        else:
            raise ValueError("Ismeretlen művelet.")

        _save(state)
        return json.loads(json.dumps(state, ensure_ascii=False))
