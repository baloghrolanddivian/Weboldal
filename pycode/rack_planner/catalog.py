"""Excel-backed door-front catalog for the rack planner."""

from __future__ import annotations

import io
import json
import threading
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook


_catalog_path: Path | None = None
_lock = threading.RLock()


def configure_rack_catalog(runtime_dir: Path) -> None:
    """Configure the persistent catalog location."""
    global _catalog_path
    _catalog_path = Path(runtime_dir) / "front-catalog.json"


def _path() -> Path:
    if _catalog_path is None:
        raise RuntimeError("A frontkatalógus nincs konfigurálva.")
    return _catalog_path


def load_rack_catalog() -> dict:
    """Return the imported catalog or an empty catalog payload."""
    with _lock:
        path = _path()
        if not path.exists():
            return {"source_name": "", "imported_at": "", "items": []}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {"source_name": "", "imported_at": "", "items": []}
        return data if isinstance(data, dict) and isinstance(data.get("items"), list) else {"source_name": "", "imported_at": "", "items": []}


def _number(value: object, label: str, row_number: int, minimum: int = 0) -> int:
    if value in (None, ""):
        return 0
    try:
        number = int(float(str(value).replace(",", ".")))
    except (TypeError, ValueError):
        raise ValueError(f"A(z) {label} hibás a(z) {row_number}. sorban.") from None
    if number < minimum:
        raise ValueError(f"A(z) {label} nem lehet negatív a(z) {row_number}. sorban.")
    return number


def import_rack_catalog(filename: str, content: bytes) -> dict:
    """Parse the stock workbook and persist its usable door-front rows."""
    if not content:
        raise ValueError("Az Excel-fájl üres.")
    try:
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:
        raise ValueError(f"Az Excel-fájl nem olvasható: {exc}") from exc
    sheet = workbook.active
    rows = sheet.iter_rows(values_only=True)
    try:
        headers = [str(value or "").strip() for value in next(rows)]
    except StopIteration:
        raise ValueError("Az Excel-fájl nem tartalmaz adatokat.") from None
    columns = {name: index for index, name in enumerate(headers)}
    required = ["Alkatr.-szám", "Alkatr.-leírás", "Biztonsági készlet", "Tárolh.menny.", "HOSSZ", "SZELESSEG", "SZIN.Desc"]
    missing = [name for name in required if name not in columns]
    if missing:
        details = ", ".join(missing)
        raise ValueError(f"Hiányzó oszlopok: {details}.")

    items = []
    seen = set()
    for row_number, row in enumerate(rows, start=2):
        sku = str(row[columns["Alkatr.-szám"]] or "").strip()
        if not sku or sku in seen:
            continue
        seen.add(sku)
        description = str(row[columns["Alkatr.-leírás"]] or "").strip()
        width_mm = _number(row[columns["HOSSZ"]], "HOSSZ", row_number, 1)
        height_mm = _number(row[columns["SZELESSEG"]], "SZELESSEG", row_number, 1)
        color = str(row[columns["SZIN.Desc"]] or "").strip()
        if not color:
            continue
        safety_stock = _number(row[columns["Biztonsági készlet"]], "Biztonsági készlet", row_number)
        storage_capacity = _number(row[columns["Tárolh.menny."]], "Tárolh.menny.", row_number)
        items.append({
            "id": sku,
            "sku": sku,
            "description": description,
            "width_mm": width_mm,
            "height_mm": height_mm,
            "size": f"{width_mm} × {height_mm}",
            "color": color,
            "safety_stock": safety_stock,
            "storage_capacity": storage_capacity,
        })
    workbook.close()
    if not items:
        raise ValueError("Az Excel-fájlban nincs importálható cikksor.")
    items.sort(key=lambda item: (item["size"], item["color"].casefold(), item["sku"]))
    payload = {
        "source_name": Path(filename or "raktárkészlet.xlsx").name,
        "imported_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "items": items,
    }
    with _lock:
        path = _path()
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(path)
    return payload
