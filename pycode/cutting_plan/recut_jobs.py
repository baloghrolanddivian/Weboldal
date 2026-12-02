"""Pair red manufacturing needs with material for the small cutting workshop."""

import hashlib
import json
import re
import sqlite3
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from uuid import uuid4

from manufacturing.base.common import load_front_missing_index, load_korpusz_missing_index
from manufacturing.state_store import atomic_write_json, locked_state_file
from . import recut

QUEUE_ROUTE = "/apps/szabasterv/visszavagas/igenyek"
OPERATIONS = {
    "korpusz_osszekeszites": ("Korpusz", load_korpusz_missing_index),
    "front_osszekeszites": ("Front", load_front_missing_index),
    "cnc_furas": ("CNC fúró", None),
}


def _cnc_index(root):
    path = root / "recut-cnc.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def ensure_cnc_red(root, production, keys):
    saved = _cnc_index(root).get(production, {})
    missing = [key for key in keys if key not in saved]
    if missing:
        sync_cnc(root, production, missing, "red")


def sync_cnc(root, production, keys, state):
    snapshots = {}
    if state == "red":
        from manufacturing.base.workflow import _load_manufacturing_bundle_cached, _manufacturing_row_state_storage_key
        from manufacturing.cnc.sections import _manufacturing_cnc_sections

        sections, _, views, _, _ = _manufacturing_cnc_sections(_load_manufacturing_bundle_cached(production), production)
        wanted = set(keys)
        for section in [*sections, *(section for view in views for section in view.get("sections", []))]:
            for row in section.get("rows", []):
                direct = {_manufacturing_row_state_storage_key(production, row), row.get("row_id")}
                for key in wanted.intersection(direct):
                    snapshots[key] = row
                sources = row.get("sourceRowIds") or []
                for key in wanted.intersection(sources):
                    snapshots.setdefault(key, {**row, "quantity": 1 if len(sources) > 1 else row.get("quantity")})
    with locked_state_file():
        index = _cnc_index(root)
        if not snapshots and production not in index:
            return
        rows = index.setdefault(production, {})
        for key in keys:
            previous = rows.pop(key, None)
            if key in snapshots:
                row = snapshots[key]
                rows[key] = {field: row.get(field) for field in (
                    "name", "source_name", "color", "size", "edge", "quantity", "code", "part_number", "itmItemNumber"
                )}
                rows[key]["recut_mark"] = previous.get("recut_mark", "") if previous else uuid4().hex
        if not rows:
            index.pop(production, None)
        atomic_write_json(root / "recut-cnc.json", index)


def _needs(root):
    result = {}
    for operation, (label, load) in OPERATIONS.items():
        if load:
            productions = load(root)["productions"]
            entries = ((number, key, row) for number, p in productions.items()
                       for category in p.get("categories", {}).values() for key, row in category.get("rows", {}).items())
        else:
            entries = ((number, key, row) for number, rows in _cnc_index(root).items() for key, row in rows.items())
        for number, key, row in entries:
            identity = (operation, number, key, row.get("recut_mark") or "")
            ident = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
            try:
                quantity = max(1, int(row.get("quantity") or 1))
            except (TypeError, ValueError):
                quantity = 1
            need = {
                "id": ident, "operation": operation, "department": label, "production": number, "key": key,
                "name": row.get("name") or row.get("source_name") or row.get("code") or "Alkatrész",
                "colour": str(row.get("color") or "").strip(), "size": str(row.get("size") or ""),
                "edge": row.get("edge") or "",
                "quantity": quantity,
            }
            part_number = str(row.get("part_number") or row.get("itmItemNumber") or "").strip()
            fingerprint = (
                "spec", recut._fold(row.get("source_name") or need["name"]), recut._fold(need["colour"]),
                re.sub(r"\s+", "", need["size"].casefold().replace("×", "x")), str(need["edge"]).strip().casefold(),
            )
            if not all(fingerprint[1:4]):
                fingerprint = ("need", ident)
            need["part_number"] = part_number
            need["reference"] = str(row.get("code") or "").strip()
            need["part_key"] = json.dumps(("sku", part_number.casefold()) if part_number else fingerprint)
            result[ident] = need
    return result


def _connect(root):
    root.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(root / "recut-jobs.sqlite3", timeout=10)
    conn.row_factory = sqlite3.Row
    with conn:
        conn.execute("CREATE TABLE IF NOT EXISTS materials (id TEXT PRIMARY KEY, label TEXT NOT NULL)")
        conn.execute("""CREATE TABLE IF NOT EXISTS assignments (
            need TEXT NOT NULL, material TEXT NOT NULL, quantity INTEGER NOT NULL,
            PRIMARY KEY (need, material))""")
        conn.execute("""CREATE TABLE IF NOT EXISTS requests (
            need TEXT PRIMARY KEY, quantity INTEGER NOT NULL, version INTEGER NOT NULL)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS material_stock (
            material TEXT PRIMARY KEY, part_number TEXT NOT NULL, colour TEXT NOT NULL,
            length INTEGER NOT NULL, width INTEGER NOT NULL)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS material_quantities (
            material TEXT PRIMARY KEY, quantity INTEGER NOT NULL)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS workshop_jobs (
            id TEXT PRIMARY KEY, state TEXT NOT NULL, plan TEXT NOT NULL)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS workshop_members (need TEXT PRIMARY KEY, job TEXT NOT NULL)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS workshop_materials (material TEXT PRIMARY KEY)""")
    return conn


def queue(root, manufacturing_root):
    needs = _needs(manufacturing_root)
    with closing(_connect(root)) as conn:
        with conn:
            conn.execute("BEGIN")
            requests = {row["need"]: row for row in conn.execute("SELECT * FROM requests")}
            for need_id, need in needs.items():
                request = requests.get(need_id)
                need["requested"] = min(need["quantity"], request["quantity"]) if request else need["quantity"]
                need["version"] = request["version"] if request else 0
                need["dimensions"] = _dimensions(need["size"])
            assignments = [dict(row) for row in conn.execute(
                "SELECT need,material,quantity FROM assignments WHERE material<>'own' ORDER BY rowid"
            ) if row["need"] in needs]
            active_materials = {row["material"] for row in assignments}
            materials = [dict(row) for row in conn.execute("""
                SELECT m.id,m.label,s.part_number,s.colour,s.length,s.width,q.quantity AS source_quantity,
                       w.material IS NOT NULL AS workshop_locked
                FROM materials m LEFT JOIN material_stock s ON s.material=m.id
                LEFT JOIN material_quantities q ON q.material=m.id
                LEFT JOIN workshop_materials w ON w.material=m.id ORDER BY m.label,m.rowid
            """) if row["id"] in active_materials]
            pending, completed = [], []
            for record in conn.execute("SELECT id,state,plan FROM workshop_jobs ORDER BY rowid DESC"):
                plan = json.loads(record["plan"])
                cuts = plan.get("cuts")
                if cuts is None:
                    cuts = dict(conn.execute("""SELECT a.material,SUM(a.quantity) FROM assignments a
                        JOIN workshop_members w ON w.need=a.need WHERE w.job=? GROUP BY a.material""", (record["id"],)))
                part = plan["members"][0]
                snapshot = {"id": record["id"], "name": part["name"], "colour": part["colour"], "size": part["size"],
                            "quantity": plan["receipt"]["quantity"], "members": [row["id"] for row in plan["members"]],
                            "completed_at": plan.get("completed_at"),
                            "sources": [{**source, "source_quantity": source["quantity"], "quantity": cuts[key]}
                                        for key, source in plan["donors"].items() if cuts.get(key)]}
                (completed if record["state"] == "complete" else pending).append(snapshot)
    completed.sort(key=lambda job: job["completed_at"] or "", reverse=True)
    return {"needs": list(needs.values()), "materials": materials, "assignments": assignments,
            "pending": pending, "completed": completed}


def _dimensions(value):
    match = recut.SIZE.search(value)
    return tuple(map(int, match.groups())) if match else None


def _fits(source, need, minimum):
    colour = recut._fold(need["colour"])
    return (colour and recut._fold(source["colour"]) == colour
            and source["length"] >= minimum[0] and source["width"] >= minimum[1])


def _members(needs, ident):
    need = needs.get(ident) if isinstance(ident, str) else None
    if not need:
        raise ValueError("A gyártási tétel már nem piros. Frissítsd a listát.")
    return {key: row for key, row in needs.items() if row["part_key"] == need["part_key"]}


def _target(members):
    specs = [(row, _dimensions(row["size"])) for row in members.values() if recut._fold(row["colour"])]
    specs = [(row, size) for row, size in specs if size]
    if not specs or len({recut._fold(row["colour"]) for row, _ in specs}) > 1:
        raise ValueError("A készletkereséshez egyező szín és érvényes méret szükséges.")
    return specs[0][0], tuple(map(max, zip(*(size for _, size in specs))))


def _catalog(need, minimum, sessions, codes=None):
    candidates = {}
    for session in sessions:
        for row in (session or {}).get("rows") or []:
            part = str(row.get("part_number") or "").strip()
            code = part.casefold()
            if not part or code in candidates or (codes is not None and code not in codes):
                continue
            description = str(row.get("description") or "").strip()
            size = _dimensions(part) or _dimensions(description)
            if not size:
                continue
            source = {"part_number": part, "description": description, "colour": str(row.get("icg_code") or ""),
                      "length": size[0], "width": size[1]}
            if _fits(source, need, minimum):
                candidates[code] = source
    return candidates


def _available(candidates):
    if not candidates:
        return []
    client = recut._client()

    def lookup(source):
        item = recut._lookup_item(client, source["part_number"], "issue")
        available = recut._stock_quantity(client, item[0], "issue") if item else None
        if available is not None and available >= 1:
            return {**source, "available": int(available)}
        return None

    with ThreadPoolExecutor(max_workers=3) as executor:
        return [source for source in executor.map(lookup, candidates) if source is not None]


def search_materials(root, manufacturing_root, ident, length, width, sessions):
    state = queue(root, manufacturing_root)
    need, size = _target(_members({row["id"]: row for row in state["needs"]}, ident))
    length = recut._positive_integer(length, 9999, "Adj meg érvényes hosszúságot.")
    width = recut._positive_integer(width, 9999, "Adj meg érvényes szélességet.")
    minimum = max(length, size[0]), max(width, size[1])
    shared = [source for source in state["materials"] if source["part_number"] and _fits(source, need, minimum)]
    sessions = tuple(sessions)
    if not any((session or {}).get("rows") for session in sessions):
        raise recut.RecutError("A Félkész raktár cikkszámlistája még nem érhető el.", 503)
    candidates = _catalog(need, minimum, sessions)
    ordered = sorted(candidates.values(), key=lambda row: (row["length"] * row["width"], row["part_number"]))
    return {"stock": _available(ordered), "shared": shared}


def _distribute(members, previous, existing, requested, quantities):
    remaining = {ident: row["quantity"] for ident, row in members.items()}
    portions = {ident: {} for ident in members}
    unassigned = quantities.copy()
    for material, amount in unassigned.items():
        for ident, capacity in remaining.items():
            saved = min(existing[ident].get(material, 0), capacity, amount)
            if saved:
                portions[ident][material] = saved
                remaining[ident] -= saved
                amount -= saved
        unassigned[material] = amount
    for material, amount in unassigned.items():
        for ident, capacity in remaining.items():
            extra = min(capacity, amount)
            if extra:
                portions[ident][material] = portions[ident].get(material, 0) + extra
                remaining[ident] -= extra
                amount -= extra
            if not amount:
                break

    counts = {ident: sum(parts.values()) for ident, parts in portions.items()}
    uncovered = requested - sum(counts.values())
    for limit in (previous, {ident: row["quantity"] for ident, row in members.items()}):
        for ident in members:
            added = min(max(0, limit[ident] - counts[ident]), uncovered)
            counts[ident] += added
            uncovered -= added
    return counts, portions


def save_request(root, manufacturing_root, data, sessions):
    need_id = data.get("need")
    grouped = "versions" in data

    def selected():
        members = _members(_needs(manufacturing_root), need_id)
        return members if grouped else {need_id: members[need_id]}

    members = selected()
    versions = data.get("versions") if grouped else {need_id: data.get("version")}
    requested, assignments = data.get("requested"), data.get("assignments")
    maximum = sum(row["quantity"] for row in members.values())
    if not isinstance(versions, dict) or any(type(value) is not int for value in versions.values()) or not isinstance(assignments, list):
        raise ValueError("Érvénytelen visszavágási igény.")
    if versions.keys() != members.keys():
        raise ValueError("Az összevont tétel közben megváltozott. Nyisd meg újra.")
    if type(requested) is not int or not 0 <= requested <= maximum:
        raise ValueError(f"A visszavágandó mennyiség 0 és {maximum} db között lehet.")
    quantities, new_parts, source_counts = {}, {}, {}
    for assignment in assignments:
        if not isinstance(assignment, dict):
            raise ValueError("Érvénytelen párosítás.")
        ident, quantity, part = assignment.get("id"), assignment.get("quantity"), assignment.get("part_number")
        if (not isinstance(ident, str) or not re.fullmatch(r"[a-f0-9]{32}", ident) or ident in quantities
                or type(quantity) is not int or quantity < 1):
            raise ValueError("Érvénytelen párosítás.")
        quantities[ident] = quantity
        if "source_quantity" in assignment:
            source_count = assignment["source_quantity"]
            previous = assignment.get("previous_source_quantity")
            if (type(source_count) is not int or not 1 <= source_count <= 9999999
                    or (previous is not None and (type(previous) is not int or not 1 <= previous <= 9999999))):
                raise ValueError("A raktárról vitt darabszám pozitív egész szám legyen.")
            source_counts[ident] = (source_count, previous)
        if part is not None:
            if not isinstance(part, str) or not part.strip() or len(part) > 160:
                raise ValueError("Érvénytelen alapanyag-cikkszám.")
            new_parts[ident] = part.strip().casefold()
    if sum(quantities.values()) > requested:
        raise ValueError("A párosított darabszám több, mint a visszavágási igény.")

    if new_parts:
        need, size = _target(members)
        required = Counter()
        for ident, code in new_parts.items():
            required[code] += source_counts.get(ident, (1, None))[0]
        codes = set(required)
        candidates = _catalog(need, size, sessions, codes)
        if candidates.keys() != codes:
            raise ValueError("A kiválasztott alapanyag színe vagy mérete eltér az igénytől.")
        available = {row["part_number"].casefold(): row for row in _available(candidates.values())}
        if any(available.get(code, {}).get("available", 0) < count for code, count in required.items()):
            raise ValueError("A kiválasztott alapanyag már nem elérhető a megadott darabszámban a Félkész raktárban.")

    with closing(_connect(root)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        if selected() != members:
            raise ValueError("A gyártási tétel közben megváltozott. Nyisd meg újra.")
        previous_counts, existing = {}, {}
        for key, row in members.items():
            if conn.execute("SELECT 1 FROM workshop_members WHERE need=?", (key,)).fetchone():
                raise ValueError("A könyvelés elindult. A visszavágási igény már nem módosítható.")
            request = conn.execute("SELECT quantity,version FROM requests WHERE need=?", (key,)).fetchone()
            if versions[key] != (request["version"] if request else 0):
                raise ValueError("Ezt az igényt közben módosították. Nyisd meg újra.")
            previous_counts[key] = min(row["quantity"], request["quantity"]) if request else row["quantity"]
            existing[key] = dict(conn.execute(
                "SELECT material,quantity FROM assignments WHERE need=? AND material<>'own'", (key,)
            ).fetchall())
        linked = {material for parts in existing.values() for material in parts}
        for ident in quantities:
            if ident in new_parts:
                source = available[new_parts[ident]]
                if conn.execute("SELECT 1 FROM materials WHERE id=?", (ident,)).fetchone():
                    raise ValueError("Ez az alapanyag-azonosító már használatban van.")
                label = f"{source['length']} × {source['width']} mm · {source['colour']} · {source['part_number']}"
                conn.execute("INSERT INTO materials VALUES (?,?)", (ident, label))
                conn.execute("INSERT INTO material_stock VALUES (?,?,?,?,?)", (
                    ident, source["part_number"], source["colour"], source["length"], source["width"]
                ))
            elif ident not in linked:
                need, size = _target(members)
                source = conn.execute("SELECT * FROM material_stock WHERE material=?", (ident,)).fetchone()
                if not source or not _fits(source, need, size):
                    raise ValueError("A kiválasztott alapanyag színe vagy mérete eltér az igénytől.")
            if ident in source_counts:
                source_count, previous = source_counts[ident]
                recorded = conn.execute("SELECT quantity FROM material_quantities WHERE material=?", (ident,)).fetchone()
                if recorded and recorded["quantity"] == source_count:
                    continue
                if conn.execute("SELECT 1 FROM workshop_materials WHERE material=?", (ident,)).fetchone():
                    raise ValueError("Az alapanyag raktárról vitt darabszámát már rögzítették a készre jelentésnél.")
                if (recorded["quantity"] if recorded else None) != previous:
                    raise ValueError("Az alapanyag raktárról vitt mennyiségét közben módosították. Nyisd meg újra.")
                conn.execute("""INSERT INTO material_quantities VALUES (?,?)
                    ON CONFLICT(material) DO UPDATE SET quantity=excluded.quantity""", (ident, source_count))
        counts, portions = _distribute(members, previous_counts, existing, requested, quantities)
        conn.executemany("""INSERT INTO requests VALUES (?,?,?)
            ON CONFLICT(need) DO UPDATE SET quantity=excluded.quantity,version=excluded.version""",
                         ((key, count, versions[key] + 1) for key, count in counts.items()))
        conn.executemany("DELETE FROM assignments WHERE need=?", ((key,) for key in members))
        conn.executemany("INSERT INTO assignments VALUES (?,?,?)",
                         ((key, material, amount) for key, parts in portions.items() for material, amount in parts.items()))
    return queue(root, manufacturing_root)
