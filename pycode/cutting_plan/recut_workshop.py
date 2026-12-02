"""Book completed workshop cuts and close the associated manufacturing marks."""

import json
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from uuid import NAMESPACE_URL, uuid5

from manufacturing.admin.common import signal_admin_change
from manufacturing.base.common import load_selection_state
from manufacturing.common import MANUFACTURING_MISSING_INDEX_LOCK, save_selection_state
from manufacturing.state_store import locked_state_file
from . import recut, recut_jobs as jobs


def _request_id(kind, ident):
    return str(uuid5(NAMESPACE_URL, f"divian-workshop:{kind}:{ident}"))


def _options(members, catalogues):
    need, size = jobs._target(members)
    operations = {row["operation"] for row in members.values()}
    candidates = []
    for session in catalogues:
        rows = jobs._catalog(need, size, (session,))
        candidates.append({key: row for key, row in rows.items() if (row["length"], row["width"]) == size})
    all_parts = {key: row for group in candidates for key, row in group.items()}
    part = need["part_number"].casefold()
    if part:
        return [all_parts[part]] if part in all_parts else []
    preferred = {"korpusz_osszekeszites": 0, "front_osszekeszites": 1}
    if len(operations) == 1 and (index := preferred.get(next(iter(operations)))) is not None and index < len(candidates):
        all_parts = candidates[index] or all_parts
    return sorted(all_parts.values(), key=lambda row: row["part_number"])


def receipt_options(manufacturing_root, need, catalogues):
    return _options(jobs._members(jobs._needs(manufacturing_root), need), tuple(catalogues))


def _movement(root, client, catalogues, source, mode, ident, actor):
    part = source["part_number"]
    session = next((session for session in catalogues if any(
        str(row.get("part_number") or "").strip() == part for row in (session or {}).get("rows") or []
    )), None)
    return recut.book(root, session, {
        "mode": mode, "part_number": part, "quantity": source["quantity"], "colour": source["colour"],
        "width": source["length"], "height": source["width"], "request_id": _request_id(mode, ident),
    }, actor, client=client, retry_failed=True)


def _prepare(root, manufacturing_root, data, actor, catalogues):
    with closing(jobs._connect(root)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        versions = data.get("versions")
        if not isinstance(versions, dict) or not versions or any(type(value) is not int for value in versions.values()):
            raise ValueError("Érvénytelen készre jelentés.")
        ident = _request_id("completion", ",".join(sorted(versions)))
        existing = conn.execute("SELECT id FROM workshop_jobs WHERE id=?", (ident,)).fetchone()
        if existing:
            return ident

        members = jobs._members(jobs._needs(manufacturing_root), data.get("need"))
        if members.keys() != versions.keys():
            raise ValueError("Az összevont tétel közben megváltozott. Frissítsd a listát.")
        options = _options(members, catalogues)
        if not options:
            raise ValueError("A kész alkatrész cikkszáma nem található a Félkész katalógusban.")
        selected = data.get("part_number")
        receipt = next((part for part in options if part["part_number"] == selected), None)
        if selected is None and len(options) == 1:
            receipt = options[0]
        if receipt is None:
            raise ValueError("Válaszd ki a kész alkatrész cikkszámát.")

        quantity = 0
        cuts = Counter()
        for key, need in members.items():
            saved = conn.execute("SELECT quantity,version FROM requests WHERE need=?", (key,)).fetchone()
            if versions[key] != (saved["version"] if saved else 0):
                raise ValueError("Az igényt közben módosították. Frissítsd a listát.")
            if conn.execute("SELECT 1 FROM workshop_members WHERE need=?", (key,)).fetchone():
                raise ValueError("Ehhez a tételhez már tartozik készre jelentés.")
            requested = min(saved["quantity"], need["quantity"]) if saved else need["quantity"]
            parts = list(conn.execute("SELECT material,quantity FROM assignments WHERE need=? AND material<>'own'", (key,)))
            if sum(part["quantity"] for part in parts) > requested:
                raise ValueError("A párosított darabszám nagyobb az igénynél. Módosítsd a párosítást.")
            quantity += requested
            for part in parts:
                cuts[part["material"]] += part["quantity"]
        if quantity == 0:
            raise ValueError("A tételhez nincs visszavágandó mennyiség.")
        if data.get("requested", quantity) != quantity:
            raise ValueError("A visszavágandó darabszám közben megváltozott. Frissítsd a listát.")

        donors = {}
        for material in sorted(cuts):
            source = conn.execute("""SELECT s.*, q.quantity FROM material_stock s
                JOIN material_quantities q ON q.material=s.material WHERE s.material=?""", (material,)).fetchone()
            if not source:
                raise ValueError("Minden biztosított alapanyaghoz add meg a cikkszámot és a raktárról vitt darabszámot.")
            donors[material] = dict(source)
        if "source_quantities" in data and data["source_quantities"] != {key: donor["quantity"] for key, donor in donors.items()}:
            raise ValueError("A biztosított alapanyag darabszáma közben megváltozott. Frissítsd a listát.")
        plan = {"name": next(iter(members.values()))["name"], "actor": str(actor), "members": list(members.values()),
                "receipt": {**receipt, "quantity": quantity}, "donors": donors, "cuts": cuts}
        conn.execute("INSERT INTO workshop_jobs VALUES (?, 'pending', ?)", (ident, json.dumps(plan)))
        conn.executemany("INSERT INTO workshop_members VALUES (?,?)", ((key, ident) for key in members))
        conn.executemany("INSERT OR IGNORE INTO workshop_materials VALUES (?)", ((key,) for key in donors))
    return ident


def _green(manufacturing_root, members):
    syncs = {operation: sync for _, operation, _, sync in recut.MARKED_GROUPS.values()}
    syncs["cnc_furas"] = jobs.sync_cnc
    with MANUFACTURING_MISSING_INDEX_LOCK:
        with locked_state_file():
            active = jobs._needs(manufacturing_root)
            changed = {}
            for row in members:
                if row["id"] not in active:
                    continue
                operation, number, key = row["operation"], row["production"], row["key"]
                state_root = manufacturing_root / operation
                state = load_selection_state(state_root, number, fallback_runtime_root=manufacturing_root).get(key)
                if state == "red":
                    save_selection_state(state_root, number, key, "green", fallback_runtime_root=manufacturing_root)
                if state in {"red", "green"}:
                    changed.setdefault((operation, number), []).append(key)
            for (operation, number), keys in changed.items():
                syncs[operation](manufacturing_root, number, keys, "green")


def _preflight(client, movements):
    stock = Counter()
    for mode, _, source, _ in movements:
        item = recut._lookup_item(client, source["part_number"], mode)
        if item is None:
            raise recut.RecutError(f"Az Insightban nem érhető el ez a cikkszám: {source['part_number']}.", 409)
        if mode == "issue":
            stock[item[0]] += source["quantity"]
        else:
            recut._receipt_gl_code(client, item[2])
    for item_id, quantity in stock.items():
        available = recut._stock_quantity(client, item_id, "issue")
        if available is None or available < quantity:
            raise recut.RecutError("A Félkész raktár tesztkészlete kisebb a raktárról vitt darabszámnál.", 409)


def complete(root, manufacturing_root, data, actor, catalogues, *, client=None):
    catalogues = tuple(catalogues)
    ident = data.get("completion")
    if ident is None:
        ident = _prepare(root, manufacturing_root, data, actor, catalogues)
    if not isinstance(ident, str):
        raise ValueError("Érvénytelen készre jelentés.")
    with closing(jobs._connect(root)) as conn:
        record = conn.execute("SELECT state,plan FROM workshop_jobs WHERE id=?", (ident,)).fetchone()
    if not record:
        raise ValueError("A készre jelentés nem található.")
    if record["state"] == "complete":
        return jobs.queue(root, manufacturing_root)

    plan = json.loads(record["plan"])
    moves = [("issue", material, source, "kisszabaszat") for material, source in plan["donors"].items()]
    moves.append(("receipt", ident, plan["receipt"], plan["actor"]))
    try:
        ids = [_request_id(mode, key) for mode, key, _, _ in moves]
        states = recut.booking_states(root, ids)
        if any(state in {"unknown", "pending"} for state in states.values()):
            raise recut.RecutError("Az előző készletmozgás eredménye nem ismert. Ellenőrizd a teszt Insightban.", 409, uncertain=True)
        remaining = [move for move, key in zip(moves, ids) if states.get(key) != "complete"]
        if remaining:
            client = client or recut._client()
            _preflight(client, remaining)
            for mode, key, source, booked_by in remaining:
                _movement(root, client, catalogues, source, mode, key, booked_by)
        _green(manufacturing_root, plan["members"])
        with closing(jobs._connect(root)) as conn, conn:
            plan["completed_at"] = datetime.now(timezone.utc).isoformat()
            changed = conn.execute("UPDATE workshop_jobs SET state='complete',plan=? WHERE id=? AND state='pending'",
                                   (json.dumps(plan), ident)).rowcount
            if changed:
                signal_admin_change(manufacturing_root, kind="recut", target=ident)
    except (OSError, ValueError, sqlite3.Error, recut.RecutError) as error:
        status = error.status if isinstance(error, recut.RecutError) else 502
        uncertain = isinstance(error, recut.RecutError) and error.uncertain
        raise recut.RecutError(str(error), status, uncertain) from error
    return jobs.queue(root, manufacturing_root)
