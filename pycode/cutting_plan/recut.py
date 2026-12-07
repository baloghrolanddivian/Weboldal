"""Signed Félkész inventory receipts on the production Insight server."""

import hashlib
import json
import re
import sqlite3
import unicodedata
from contextlib import closing
from datetime import datetime
from decimal import Decimal, InvalidOperation
from uuid import UUID
from zoneinfo import ZoneInfo

from manufacturing.base.common import load_front_missing_index, load_korpusz_missing_index, load_selection_state
from manufacturing.common import (
    MANUFACTURING_MISSING_INDEX_LOCK, save_selection_state, sync_front_missing_state, sync_korpusz_missing_state,
)
from manufacturing.state_store import locked_state_file
from tools.shopfloor import ShopfloorApiClient, shopfloor_response_error


ROUTE = "/apps/szabasterv/visszavagas"
SEARCH_ROUTE = ROUTE + "/alkatreszek"
BOOK_ROUTE = ROUTE + "/konyveles"
COLOURS_ROUTE = ROUTE + "/szinek"
MARKED_ROUTE = ROUTE + "/piros-alkatreszek"
INSIGHT_SERVER = "https://app01.internal.divian.hu:9000"
# Keep production booking IDs and receipt links separate from test records.
BOOKINGS_DB_NAME = "recut-production.sqlite3"
LOCATION = 5
RECEIPT_MOVEMENT = (135, 221, 1)
MARKED_GROUPS = {
    "korpusz": ("osszekeszito", "korpusz_osszekeszites", load_korpusz_missing_index, sync_korpusz_missing_state),
    "front": ("front_osszekeszito", "front_osszekeszites", load_front_missing_index, sync_front_missing_state),
}
BUDAPEST = ZoneInfo("Europe/Budapest")
SIZE = re.compile(r"(?<![0-9])([0-9]{1,4})\s*[x×]\s*([0-9]{1,4})(?![0-9])", re.I)


class RecutError(RuntimeError):
    def __init__(self, message, status=502, uncertain=False):
        super().__init__(message)
        self.status = status
        self.uncertain = uncertain


def _client():
    try:
        return ShopfloorApiClient.for_endpoint("recut", base_url=INSIGHT_SERVER)
    except (OSError, ValueError, RuntimeError) as error:
        raise RecutError("Az éles Insight szerverhez nem sikerült csatlakozni.") from error


def _fold(value):
    return "".join(char for char in unicodedata.normalize("NFKD", str(value).casefold()) if char.isalnum())


def _marked_group(runtime_root, group):
    document, _, load, _ = MARKED_GROUPS[group]
    parts = {}
    productions = load(runtime_root)["productions"]
    for number in sorted(productions):
        if not number.isdigit():
            continue
        production = productions[number]
        categories = production.get("categories") if isinstance(production, dict) else None
        if not isinstance(categories, dict):
            continue
        seen = set()
        for category in categories.values():
            rows = category.get("rows") if isinstance(category, dict) else None
            if not isinstance(rows, dict):
                continue
            for state_key, row in rows.items():
                if not isinstance(row, dict) or state_key in seen:
                    continue
                source = row.get("doc_key") or row.get("xmlSourceFile") or state_key.split("::", 1)[0]
                if str(source).strip().lower().removesuffix(".xml") != document:
                    continue
                name = str(row.get("name") or row.get("source_name") or row.get("code") or "").strip()
                if not name:
                    continue
                seen.add(state_key)
                colour, size, edge = (str(row.get(field) or "").strip() for field in ("color", "size", "edge"))
                try:
                    quantity = max(1, int(row.get("quantity") or 1))
                except (ValueError, TypeError):
                    quantity = 1
                key = (name, colour, size, edge)
                parts.setdefault(key, []).append((number, state_key, str(row.get("recut_mark") or ""), quantity))
    result = {}
    for name, colour, size, edge in sorted(parts, key=lambda key: tuple(map(_fold, key))):
        key = (name, colour, size, edge)
        mark_id = hashlib.sha256(json.dumps((group, *key), ensure_ascii=False).encode("utf-8")).hexdigest()
        sources = parts[key]
        result[mark_id] = ({"id": mark_id, "name": name, "colour": colour, "size": size, "edge": edge,
                            "quantity": sum(source[3] for source in sources)}, sources)
    return result


def marked_parts(runtime_root):
    """Read the same red-row snapshots the two picking workstations display."""
    return {group: [part for part, _ in _marked_group(runtime_root, group).values()] for group in MARKED_GROUPS}


def _positive_integer(value, maximum, message):
    if type(value) is int and 1 <= value <= maximum:
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,7}", value) and 1 <= int(value) <= maximum:
        return int(value)
    raise ValueError(message)


def _movement(mode):
    if mode not in ("issue", "receipt"):
        raise ValueError("Válaszd ki a készletműveletet.")
    return RECEIPT_MOVEMENT


def list_colours(session):
    rows = (session or {}).get("rows") or []
    if not rows:
        raise RecutError("A Félkész raktár cikkszámlistája még nem érhető el.", 503)
    colours = {str(row.get("icg_code") or "").strip() for row in rows}
    return sorted(colours - {""}, key=_fold)


def _catalog_matches(session, colour, width, height):
    colour_key = _fold(colour) if isinstance(colour, str) and len(colour) <= 100 else ""
    if not colour_key:
        raise ValueError("Add meg a színt.")
    width = _positive_integer(width, 4000, "A szélesség 1 és 4000 mm közötti egész szám legyen.")
    height = _positive_integer(height, 4000, "A magasság 1 és 4000 mm közötti egész szám legyen.")
    found = {}
    exact_colour = any(_fold(name) == colour_key for name in list_colours(session))
    for row in session["rows"]:
        part = str(row.get("part_number", "")).strip()
        description = str(row.get("description", "")).strip()
        part_colour = str(row.get("icg_code", "")).strip()
        stored_colour = _fold(part_colour)
        if not part or (stored_colour != colour_key if exact_colour else not stored_colour.startswith(colour_key)):
            continue
        size = SIZE.search(part) or SIZE.search(description)
        if size and sorted(map(int, size.groups())) == sorted((width, height)):
            found.setdefault(part.casefold(), {"part_number": part, "description": description, "colour": part_colour})
    return [found[key] for key in sorted(found)]


def _read_result(call):
    try:
        status, body = call()
        response = json.loads(body)
    except (OSError, ValueError) as error:
        raise RecutError("Az Insight lekérdezése sikertelen.") from error
    if not 200 <= status < 300 or not isinstance(response, dict):
        raise RecutError("Az Insight lekérdezése sikertelen.")
    return response, shopfloor_response_error(body)


def _lookup_item(client, part_number, mode):
    checkpoint, tab, transaction_type = _movement(mode)
    result, error = _read_result(lambda: client.run_procedure(
        checkpoint, tab, 1, {"scan": part_number, "invtTypeId": transaction_type, "uomPriority": 0}
    ))
    array = result.get("array")
    rows = array.get("data") if isinstance(array, dict) else None
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise RecutError("Az Insight érvénytelen alkatrészlistát adott.")
    if not rows:
        return None
    if error or result.get("returnValue") != 0:
        raise RecutError("Az Insight nem tudta feloldani az alkatrészszámot.")
    items = {
        (row["itmId"], row["transUomCode"], row.get("glcId"))
        for row in rows
        if type(row.get("itmId")) is int and row["itmId"] > 0 and row.get("lotId") is None
        and str(row.get("transUomCode") or "").strip().upper() == "DB"
    }
    return items.pop() if len(items) == 1 else None


def _stock_quantity(client, item_id, mode):
    locations, error = _read_result(lambda: client.get_json(
        f"/api/shopfloor/items/{item_id}/stockinglocations",
        {"cptId": _movement(mode)[0], "uomPriority": 0},
        timing_label="Visszavágás készlet",
    ))
    if error or not isinstance(locations.get("data"), list):
        raise RecutError("A Félkész raktár készlete nem kérdezhető le.")
    for location in locations["data"]:
        if not isinstance(location, dict) or location.get("lcId") != LOCATION:
            continue
        try:
            quantity = Decimal(str(location.get("quantity")))
        except InvalidOperation:
            return None
        if quantity.is_finite():
            return quantity
    return None


def search_parts(session, colour, width, height, *, mode="issue", include_unstocked=False, client=None):
    _movement(mode)
    candidates = _catalog_matches(session, colour, width, height)
    if not candidates:
        return []
    client = client or _client()
    matches = []
    for candidate in candidates:
        item = _lookup_item(client, candidate["part_number"], mode)
        if not item:
            continue
        quantity = _stock_quantity(client, item[0], mode)
        if quantity is None and mode == "issue" and not include_unstocked:
            continue
        available = None if quantity is None else float(quantity)
        if quantity is not None and quantity == quantity.to_integral_value():
            available = int(quantity)
        matches.append({**candidate, "available": available})
    return matches


def _receipt_gl_code(client, gl_id):
    checkpoint, tab, _ = _movement("receipt")
    result, error = _read_result(lambda: client.run_procedure(checkpoint, tab, 3, {}))
    array = result.get("array")
    rows = array.get("data") if isinstance(array, dict) else None
    if not error and result.get("returnValue") == 0 and isinstance(rows, list) and gl_id is not None:
        for row in rows:
            if isinstance(row, dict) and row.get("glcId") == gl_id and row.get("glcCode"):
                return row["glcCode"]
    raise RecutError("Az Insight nem adott könyvelési osztályt a bevételezéshez.")


def _transact(client, item, quantity, mode):
    checkpoint, tab, transaction_type = _movement(mode)
    item_id, unit, gl_id = item
    payload = {
        "itmId": item_id, "lotId": None, "invtTypeId": transaction_type,
        "invtTransDate": None,
        "prdId": None, "invtTransUomQty": -quantity if mode == "issue" else quantity, "transUomCode": unit,
        "glcCode": _receipt_gl_code(client, gl_id),
        "invtComment": "", "lcIdFrom": LOCATION,
        "lcIdTo": None, "isLocQty": False,
    }
    uncertain = "A könyvelés eredménye nem ellenőrizhető. Ellenőrizd az éles Insightban, mielőtt újra könyvelsz."
    try:
        status, body = client.run_procedure(checkpoint, tab, 2, payload)
        response = json.loads(body)
    except (OSError, ValueError) as error:
        raise RecutError(uncertain, uncertain=True) from error
    if status >= 500 or not isinstance(response, dict):
        raise RecutError(uncertain, uncertain=True)
    error = shopfloor_response_error(body)
    if not 200 <= status < 300 or error or response.get("returnValue") not in (0, None):
        raise RecutError("Az Insight elutasította a könyvelést.")
    if response.get("returnValue") != 0:
        raise RecutError(uncertain, uncertain=True)


def _allocate_receipt(conn, request_id, group, sources, current, part, quantity):
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        applied = conn.execute("SELECT applied FROM recut_receipt_links WHERE id=?", (request_id,)).fetchone()[0]
        if applied:
            return
        allowed = {tuple(source[:3]) for source in sources}
        for number, state_key, generation, required in current:
            if (number, state_key, generation) not in allowed:
                continue
            identity = (group, number, state_key, generation, part)
            received = _received(conn, identity)
            allocated = min(quantity, max(0, required - received))
            if allocated:
                conn.execute("""INSERT INTO recut_received VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(group_name, production, state_key, generation, part)
                    DO UPDATE SET quantity=excluded.quantity""", (*identity, received + allocated))
            quantity -= allocated
            if quantity == 0:
                break
        conn.execute("UPDATE recut_receipt_links SET applied=1 WHERE id=?", (request_id,))


def _received(conn, identity):
    row = conn.execute("""SELECT quantity FROM recut_received
        WHERE group_name=? AND production=? AND state_key=? AND generation=? AND part=?""", identity).fetchone()
    return row[0] if row else 0


def _finish_receipt(conn, runtime_root, request_id, group, mark_id, part, quantity):
    try:
        link = conn.execute("SELECT sources FROM recut_receipt_links WHERE id=?", (request_id,)).fetchone()
        sources = json.loads(link[0])
        allowed = {tuple(source[:3]) for source in sources}
        current = _marked_group(runtime_root, group).get(mark_id, (None, []))[1]
        _allocate_receipt(conn, request_id, group, sources, current, part, quantity)
        changed = False
        remaining = 0
        _, operation, _, sync = MARKED_GROUPS[group]
        with MANUFACTURING_MISSING_INDEX_LOCK:
            for number, state_key, generation, required in _marked_group(runtime_root, group).get(mark_id, (None, []))[1]:
                if (number, state_key, generation) not in allowed:
                    continue
                received = _received(conn, (group, number, state_key, generation, part))
                if received < required:
                    remaining += required - received
                    continue
                state_root = runtime_root / operation
                with locked_state_file():
                    state = load_selection_state(state_root, number, fallback_runtime_root=runtime_root).get(state_key)
                    if state == "red":
                        save_selection_state(state_root, number, state_key, "green", fallback_runtime_root=runtime_root)
                if state in {"green", "red"}:
                    sync(runtime_root, number, [state_key], "green")
                    changed = True
        return {"marked_remaining": remaining, "production_changed": changed}
    except (OSError, sqlite3.Error, ValueError) as error:
        raise RecutError("A bevételezés megtörtént. Az összekészítő állapotának mentését próbáld újra az Eredmény ellenőrzése gombbal.",
                         uncertain=True) from error


def booking_states(root, request_ids):
    database = root / BOOKINGS_DB_NAME
    if not database.is_file():
        return {}
    with closing(sqlite3.connect(database, timeout=10)) as conn:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='recut_bookings'").fetchone():
            return {}
        records = (conn.execute("SELECT id,state FROM recut_bookings WHERE id=?", (ident,)).fetchone() for ident in request_ids)
        return dict(row for row in records if row is not None)


def book(root, session, data, actor, *, client=None, manufacturing_root=None, retry_failed=False):
    mode = data.get("mode", "issue")
    _movement(mode)
    raw_quantity = data.get("quantity")
    negative_receipt = mode == "receipt" and (
        (type(raw_quantity) is int and raw_quantity < 0)
        or (isinstance(raw_quantity, str) and raw_quantity.startswith("-"))
    )
    if negative_receipt:
        # Keep the existing identity for deduction retries, including saved workshop bookings.
        mode = "issue"
        raw_quantity = -raw_quantity if type(raw_quantity) is int else raw_quantity[1:]
    quantity = _positive_integer(raw_quantity, 9999999, "A darabszám nullától eltérő egész szám legyen.")
    mark_id = data.get("marked_id", "") if mode == "receipt" else ""
    group = data.get("group", "korpusz")
    if not isinstance(mark_id, str) or (mark_id and (
        not re.fullmatch(r"[a-f0-9]{64}", mark_id) or not isinstance(group, str)
        or group not in MARKED_GROUPS or manufacturing_root is None
    )):
        raise ValueError("Érvénytelen összekészítési tétel.")
    part = data.get("part_number")
    try:
        request_id = str(UUID(data.get("request_id")))
    except (ValueError, TypeError, AttributeError) as error:
        raise ValueError("Hiányzik vagy érvénytelen a könyvelés azonosítója.") from error
    if not isinstance(part, str) or not part:
        raise ValueError("Válassz alkatrészszámot a találatok közül.")
    identity = (str(actor), part, quantity, mode)
    root.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(root / BOOKINGS_DB_NAME, timeout=10)) as conn:
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("""CREATE TABLE IF NOT EXISTS recut_bookings (
                id TEXT PRIMARY KEY, actor TEXT NOT NULL, part TEXT NOT NULL, quantity INTEGER NOT NULL,
                state TEXT NOT NULL, error TEXT NOT NULL DEFAULT '', status INTEGER NOT NULL DEFAULT 200,
                created_at TEXT NOT NULL, mode TEXT NOT NULL DEFAULT 'issue')""")
            if not any(row[1] == "mode" for row in conn.execute("PRAGMA table_info(recut_bookings)")):
                conn.execute("ALTER TABLE recut_bookings ADD COLUMN mode TEXT NOT NULL DEFAULT 'issue'")
            conn.execute("""CREATE TABLE IF NOT EXISTS recut_receipt_links (
                id TEXT PRIMARY KEY, group_name TEXT NOT NULL, marked_id TEXT NOT NULL,
                sources TEXT NOT NULL DEFAULT '[]', applied INTEGER NOT NULL DEFAULT 0)""")
            conn.execute("""CREATE TABLE IF NOT EXISTS recut_received (
                group_name TEXT NOT NULL, production TEXT NOT NULL, state_key TEXT NOT NULL, generation TEXT NOT NULL,
                part TEXT NOT NULL, quantity INTEGER NOT NULL, PRIMARY KEY(group_name, production, state_key, generation, part))""")
            inserted = conn.execute(
                "INSERT OR IGNORE INTO recut_bookings (id, actor, part, quantity, mode, state, created_at) VALUES (?, ?, ?, ?, ?, 'pending', ?)",
                (request_id, *identity, datetime.now(BUDAPEST).isoformat()),
            ).rowcount
            if not inserted:
                previous = conn.execute(
                    "SELECT actor, part, quantity, mode, state, error, status FROM recut_bookings WHERE id=?", (request_id,)
                ).fetchone()
                previous_link = conn.execute("SELECT group_name, marked_id FROM recut_receipt_links WHERE id=?", (request_id,)).fetchone()
                if (retry_failed and not mark_id and previous[:4] == identity
                        and previous_link is None and previous[4] == "failed"):
                    inserted = conn.execute(
                        "UPDATE recut_bookings SET state='pending',error='',status=200 WHERE id=? AND state='failed'",
                        (request_id,),
                    ).rowcount
            elif mark_id:
                conn.execute("INSERT INTO recut_receipt_links (id, group_name, marked_id) VALUES (?, ?, ?)",
                             (request_id, group, mark_id))
        result = {"part_number": part, "quantity": -quantity if negative_receipt else quantity}
        if not inserted:
            if previous[:4] != identity or previous_link != ((group, mark_id) if mark_id else None):
                raise RecutError("A kérésazonosító már másik könyveléshez tartozik.", 409)
            _, _, _, _, previous_state, error_message, status = previous
            if previous_state == "complete":
                if mark_id:
                    result.update(_finish_receipt(conn, manufacturing_root, request_id, group, mark_id, part, quantity))
                return result
            if previous_state == "pending":
                raise RecutError("A könyvelés eredménye még nem ismert. Ellenőrizd az éles Insightban.", 409, uncertain=True)
            raise RecutError(error_message, status, uncertain=previous_state == "unknown")

        try:
            matches = _catalog_matches(session, data.get("colour"), data.get("width"), data.get("height"))
            if not any(row["part_number"] == part for row in matches):
                raise RecutError("A kiválasztott cikkszám már nem szerepel a keresés találatai között.", 400)
            if mark_id:
                target = _marked_group(manufacturing_root, group).get(mark_id)
                size = SIZE.match(target[0]["size"]) if target else None
                dimensions = sorted((int(data["width"]), int(data["height"])))
                if not size or sorted(map(int, size.groups())) != dimensions or _fold(target[0]["colour"]) != _fold(data["colour"]):
                    raise RecutError("A kiválasztott piros tétel megváltozott. Válaszd ki újra a listából.", 409)
                with conn:
                    conn.execute("UPDATE recut_receipt_links SET sources=? WHERE id=?",
                                 (json.dumps(target[1]), request_id))
            client = client or _client()
            item = _lookup_item(client, part, mode)
            if not item:
                raise RecutError("A kiválasztott cikkszám nem érhető el az éles Insightban.", 409)
            _transact(client, item, quantity, mode)
        except (ValueError, RecutError) as error:
            known = isinstance(error, RecutError)
            state = "unknown" if known and error.uncertain else "failed"
            with conn:
                conn.execute("UPDATE recut_bookings SET state=?, error=?, status=? WHERE id=?",
                             (state, str(error), error.status if known else 400, request_id))
            raise
        with conn:
            conn.execute("UPDATE recut_bookings SET state='complete' WHERE id=?", (request_id,))
        if mark_id:
            result.update(_finish_receipt(conn, manufacturing_root, request_id, group, mark_id, part, quantity))
    return result
