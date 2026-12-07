"""Durable daily cutting plans with optimistic concurrency control."""

import json
import hashlib
import re
import sqlite3
import uuid
from copy import deepcopy
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import date, datetime, timezone
from pathlib import Path
from .history_store import initialize_history, record_event, snapshot_item

BLOCK_COLOURS = ("Canyon", "San Remo", "Sonoma")


class PlanConflict(ValueError):
    """A day was saved by another editor."""


def validate_day(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Válassz érvényes napot.")
    date.fromisoformat(value)
    return value


def validate_plans(plans):
    if not isinstance(plans, list) or len(plans) > 100:
        raise ValueError("Legfeljebb 100 színblokk menthető.")
    ids = set()
    for plan in plans:
        if not isinstance(plan, dict):
            raise ValueError("Hibás színblokk.")
        for key in ("id", "colour", "material", "boardSize"):
            if not isinstance(plan.get(key), str) or not plan[key].strip() or len(plan[key]) > 200:
                raise ValueError("Hiányzó vagy túl hosszú színblokk-adat.")
        if plan["id"] in ids:
            raise ValueError("Ismétlődő színblokk-azonosító.")
        ids.add(plan["id"])
        if "cutting_image_name" in plan and (not isinstance(plan["cutting_image_name"], str) or not plan["cutting_image_name"].strip() or len(plan["cutting_image_name"]) > 200):
            raise ValueError("Adj meg egy legfeljebb 200 karakteres vágásikép-nevet.")
        if "block_id" in plan and (not isinstance(plan["block_id"], str) or not plan["block_id"] or len(plan["block_id"]) > 200):
            raise ValueError("Hibás blokkazonosító.")
        for group in ("mainRows", "offcutRows"):
            rows = plan.get(group)
            if not isinstance(rows, list) or len(rows) > 1000:
                raise ValueError("Hibás vagy túl sok méretsor.")
            row_ids = set()
            for row in rows:
                if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"] or len(row["id"]) > 200 or row["id"] in row_ids:
                    raise ValueError("Hibás méretsor-azonosító.")
                row_ids.add(row["id"])
                mode = row.get("sizeMode", "")
                if not isinstance(mode, str) or not re.fullmatch(r"(?:manual|\d{1,7}x\d{1,7})?", mode):
                    raise ValueError("Hibás méretválasztás.")
                for field in ("width", "height", "pieces") + (("boards",) if group == "mainRows" else ()):
                    number = row.get(field, "")
                    if isinstance(number, bool) or not isinstance(number, (str, int)) or not re.fullmatch(r"\d{0,7}", str(number)):
                        raise ValueError("A méretek és darabszámok nemnegatív egész számok lehetnek.")
                if not isinstance(row.get("strip100", False), bool):
                    raise ValueError("Hibás +100 jelölés.")
    return plans


_transaction_connection = ContextVar('cutting_transaction_connection', default=None)


class _JoinedConnection:
    """Domain operations join a tablet transaction without committing it."""
    def __init__(self, connection):
        self.connection = connection

    def execute(self, sql, *args):
        if sql.strip().upper() in ('BEGIN', 'BEGIN IMMEDIATE'):
            return self.connection.cursor()
        return self.connection.execute(sql, *args)

    def __getattr__(self, name):
        return getattr(self.connection, name)


@contextmanager
def atomic(root):
    """Run a group of existing validated store operations as one transaction."""
    with _connect(root) as conn:
        conn.execute('BEGIN IMMEDIATE')
        token = _transaction_connection.set((Path(root).resolve(), _JoinedConnection(conn)))
        try:
            yield conn
        finally:
            _transaction_connection.reset(token)


@contextmanager
def _connect(root):
    root = Path(root)
    active = _transaction_connection.get()
    if active is not None:
        if root.resolve() != active[0]:
            raise ValueError('Eltérő adatbázis egy tranzakcióban.')
        yield active[1]
        return
    root.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(root / "daily-plans.sqlite3", timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            conn.execute("CREATE TABLE IF NOT EXISTS days (day TEXT PRIMARY KEY, plans TEXT NOT NULL, revision INTEGER NOT NULL, updated_at TEXT NOT NULL)")
            conn.execute("CREATE TABLE IF NOT EXISTS blocks (id TEXT PRIMARY KEY, plan TEXT NOT NULL, revision INTEGER NOT NULL, updated_at TEXT NOT NULL)")
            conn.execute("CREATE TABLE IF NOT EXISTS progress (day TEXT NOT NULL, plan_id TEXT NOT NULL, row_group TEXT NOT NULL, row_id TEXT NOT NULL, actual INTEGER NOT NULL, done INTEGER NOT NULL, revision INTEGER NOT NULL, signature TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY(day, plan_id, row_group, row_id))")
            conn.execute("CREATE TABLE IF NOT EXISTS pallets (id TEXT PRIMARY KEY, day TEXT NOT NULL, name TEXT NOT NULL, status TEXT NOT NULL, allocations TEXT NOT NULL, revision INTEGER NOT NULL, updated_at TEXT NOT NULL)")
            conn.execute("CREATE TABLE IF NOT EXISTS pallet_dispatch (pallet_id TEXT PRIMARY KEY, sent_at TEXT NOT NULL)")
            conn.execute("CREATE TABLE IF NOT EXISTS pallet_wrapping (pallet_id TEXT PRIMARY KEY, items TEXT NOT NULL, revision INTEGER NOT NULL, completed_at TEXT, updated_at TEXT NOT NULL)")
            conn.execute("CREATE TABLE IF NOT EXISTS pallet_wrapping_quantities (pallet_id TEXT PRIMARY KEY, quantities TEXT NOT NULL)")
            conn.execute("CREATE TABLE IF NOT EXISTS pallet_putaway (pallet_id TEXT PRIMARY KEY, stored_at TEXT NOT NULL)")
            conn.execute("CREATE TABLE IF NOT EXISTS pallet_putaway_items (pallet_id TEXT NOT NULL, item_key TEXT NOT NULL, stored_at TEXT NOT NULL, PRIMARY KEY(pallet_id,item_key))")
            conn.execute("CREATE TABLE IF NOT EXISTS pallet_putaway_quantities (pallet_id TEXT PRIMARY KEY, quantities TEXT NOT NULL)")
            conn.execute("CREATE TABLE IF NOT EXISTS tablet_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            conn.execute("CREATE TABLE IF NOT EXISTS pallet_print_jobs (pallet_id TEXT NOT NULL, pallet_revision INTEGER NOT NULL, status TEXT NOT NULL, job_id INTEGER, error TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY(pallet_id,pallet_revision))")
            initialize_history(conn)
            yield conn
    finally:
        conn.close()


def list_days(root):
    with _connect(root) as conn:
        days = []
        for row in conn.execute("SELECT day, plans, revision, updated_at FROM days ORDER BY day DESC"):
            record = dict(row)
            totals = {}
            for plan in json.loads(record.pop("plans")):
                colour = plan["colour"] + (" · Blokk" if plan.get("block_id") else "")
                totals[colour] = totals.get(colour, 0) + sum(int(item.get("boards") or 0) for item in plan.get("mainRows", []))
            record["colours"] = [{"colour": colour, "boards": boards} for colour, boards in sorted(totals.items(), key=lambda item: item[0].casefold())]
            record["total_boards"] = sum(totals.values())
            days.append(record)
        return days


def load_day(root, day):
    validate_day(day)
    with _connect(root) as conn:
        row = conn.execute("SELECT * FROM days WHERE day = ?", (day,)).fetchone()
        progress = [dict(item) for item in conn.execute("SELECT * FROM progress WHERE day = ?", (day,))]
    if row is None:
        return {"day": day, "plans": [], "revision": 0, "updated_at": None, "progress": []}
    plans = json.loads(row["plans"])
    signatures = {(plan["id"], group, item["id"]): _row_signature(plan, group, item) for plan in plans for group in ("mainRows", "offcutRows") for item in plan[group]}
    for item in progress:
        item["done"] = bool(item["done"])
        item["matches_plan"] = item.pop("signature") == signatures.get((item["plan_id"], item["row_group"], item["row_id"]))
    return {**dict(row), "plans": plans, "progress": progress}


def _row_signature(plan, group, row):
    values = [plan["colour"], plan["material"], plan["boardSize"], group, *[row.get(key, "") for key in ("width", "height", "boards", "pieces", "strip100")]]
    if plan.get("block_id"):
        values.append(plan["block_id"])
    if plan.get("cutting_image_name"):
        values.append(plan["cutting_image_name"])
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode("utf-8")).hexdigest()


def _board_groups(plans):
    groups = {}
    for plan in plans:
        parent = None
        for row in plan["mainRows"]:
            boards = int(row.get("boards") or 0)
            if boards:
                parent = (row["id"], boards)
            groups[plan["id"], "mainRows", row["id"]] = parent
    return groups


def _allocated_totals(conn, day, exclude=None):
    totals = {}
    for pallet in conn.execute("SELECT id, allocations FROM pallets WHERE day=?", (day,)):
        if pallet["id"] == exclude:
            continue
        for item in json.loads(pallet["allocations"]):
            key = (item["plan_id"], item["row_group"], item["row_id"])
            totals[key] = totals.get(key, 0) + item["quantity"]
    return totals


def save_progress(root, day, plan_id, row_group, row_id, actual, done, revision, plan_revision):
    validate_day(day)
    if type(actual) is not int or not 0 <= actual <= 9999999 or type(done) is not bool:
        raise ValueError("A tényleges darabszám nemnegatív egész szám legyen.")
    if type(revision) is not int or revision < 0 or type(plan_revision) is not int:
        raise ValueError("Hibás verzió.")
    if row_group not in ("mainRows", "offcutRows") or not isinstance(plan_id, str) or not isinstance(row_id, str):
        raise ValueError("Hibás tételazonosító.")
    updated_at = datetime.now(timezone.utc).isoformat()
    with _connect(root) as conn:
        conn.execute("BEGIN IMMEDIATE")
        record = conn.execute("SELECT * FROM days WHERE day = ?", (day,)).fetchone()
        if record is None:
            raise ValueError("A napi terv nem található.")
        if record["revision"] != plan_revision:
            raise PlanConflict("A szabászmester módosította a tervet. Nyisd meg újra a napot az aktuális tételekhez.")
        plans = json.loads(record["plans"])
        plan = next((item for item in plans if item["id"] == plan_id), None)
        row = next((item for item in plan[row_group] if item["id"] == row_id), None) if plan else None
        if row is None:
            raise ValueError("A tétel már nem található a napi tervben.")
        key = (day, plan_id, row_group, row_id)
        previous = conn.execute("SELECT revision FROM progress WHERE day=? AND plan_id=? AND row_group=? AND row_id=?", key).fetchone()
        if (previous[0] if previous else 0) != revision:
            raise PlanConflict("Ezt a tételt közben más is mentette. Nyisd meg újra a napot a friss adatokhoz.")
        allocated = _allocated_totals(conn, day).get((plan_id, row_group, row_id), 0)
        if allocated and not done:
            raise ValueError(f"Ebből a tételből már {allocated} db raklapra került. A levágva jelölés visszavonásához előbb vedd le a darabokat a raklapról.")
        if actual < allocated:
            raise ValueError(f"Ebből a tételből már {allocated} db raklapra került. Előbb javítsd a raklapok tartalmát.")
        conn.execute("INSERT INTO progress VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(day,plan_id,row_group,row_id) DO UPDATE SET actual=excluded.actual,done=excluded.done,revision=excluded.revision,signature=excluded.signature,updated_at=excluded.updated_at", (*key, actual, done, revision + 1, _row_signature(plan, row_group, row), updated_at))
        if done:
            record_event(conn, "szabasz", [*key, revision + 1], updated_at, [snapshot_item(plan, row, row_group, actual)])
    return {"day": day, "plan_id": plan_id, "row_group": row_group, "row_id": row_id, "actual": actual, "done": done, "revision": revision + 1, "matches_plan": True, "updated_at": updated_at}


def save_day(root, day, plans, revision):
    validate_day(day)
    validate_plans(plans)
    if type(revision) is not int or revision < 0:
        raise ValueError("Hibás tervverzió.")
    encoded = json.dumps(plans, ensure_ascii=False, allow_nan=False)
    if len(encoded.encode("utf-8")) > 2 * 1024 * 1024:
        raise ValueError("A napi terv túl nagy.")
    updated_at = datetime.now(timezone.utc).isoformat()
    with _connect(root) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT revision, plans FROM days WHERE day = ?", (day,)).fetchone()
        if (row[0] if row else 0) != revision:
            raise PlanConflict("Ezt a napot közben más is mentette. A saját módosításaid megmaradtak; az új verzió megnyitásához töltsd újra a napot.")
        if row:
            previous_plans = json.loads(row["plans"])
            previous_blocks = {p["id"]: p.get("block_id") for p in previous_plans if p.get("block_id")}
            if any(p["id"] in previous_blocks and p.get("block_id") != previous_blocks[p["id"]] for p in plans):
                raise ValueError("A Blokk jelölés nem módosítható.")
            old = {(p["id"], g, r["id"]): _row_signature(p, g, r) for p in previous_plans for g in ("mainRows", "offcutRows") for r in p[g]}
            new = {(p["id"], g, r["id"]): _row_signature(p, g, r) for p in plans for g in ("mainRows", "offcutRows") for r in p[g]}
            old_groups, new_groups = _board_groups(previous_plans), _board_groups(plans)
            changed = {key for key in old.keys() | new.keys() if old.get(key) != new.get(key) or old_groups.get(key) != new_groups.get(key)}
            completed = {tuple(item) for item in conn.execute("SELECT plan_id, row_group, row_id FROM progress WHERE day=? AND done=1", (day,))}
            if changed & completed:
                raise ValueError("A szabász által levágottnak jelölt tétel nem módosítható vagy törölhető. Nyisd meg újra a napot az aktuális állapothoz.")
            if changed & _allocated_totals(conn, day).keys():
                raise ValueError("Raklapra osztott tétel nem módosítható vagy törölhető. Előbb vedd le a raklapokról.")
            conn.executemany("DELETE FROM progress WHERE day=? AND plan_id=? AND row_group=? AND row_id=? AND done=0",
                             ((day, *key) for key in changed))
        conn.execute("INSERT INTO days VALUES (?, ?, ?, ?) ON CONFLICT(day) DO UPDATE SET plans=excluded.plans, revision=excluded.revision, updated_at=excluded.updated_at", (day, encoded, revision + 1, updated_at))
    return {"day": day, "plans": plans, "revision": revision + 1, "updated_at": updated_at}


def list_blocks(root):
    with _connect(root) as conn:
        return [{**dict(row), "plan": json.loads(row["plan"])} for row in conn.execute("SELECT * FROM blocks ORDER BY updated_at DESC, id")]


def block_images(plan):
    """Read named cutting images, including the original single-image blocks."""
    if "cuttingImages" in plan:
        return deepcopy(plan["cuttingImages"])
    if plan.get("mainRows") or plan.get("offcutRows"):
        image = deepcopy(plan)
        image["cutting_image_name"] = "Vágási kép 1"
        return [image]
    return []


def save_block(root, plan, revision):
    validate_plans([plan])
    if type(revision) is not int or revision < 0:
        raise ValueError("Hibás blokkverzió.")
    plan = deepcopy(plan)
    requirements = plan.get("requiredQuantities", {})
    if not isinstance(requirements, dict) or len(requirements) > 10000:
        raise ValueError("Hibás vagy túl sok méretigény.")
    for key, quantity in requirements.items():
        if not isinstance(key, str) or not re.fullmatch(r"(?:[1-9]\d{0,6}x[1-9]\d{0,6}|strip100)", key):
            raise ValueError("Hibás igényméret.")
        if type(quantity) is not int or not 0 <= quantity <= 9999999:
            raise ValueError("Az igényelt darabszám 0 és 9999999 közötti egész szám legyen.")
    if "cuttingImages" in plan:
        images = plan["cuttingImages"]
        if not isinstance(images, list) or len(images) > 100:
            raise ValueError("Legfeljebb 100 vágási kép menthető egy blokkban.")
        validate_plans(images)
        for image in images:
            if "cutting_image_name" not in image:
                raise ValueError("Nevezd el a vágási képet.")
            image.pop("block_id", None)
            image.pop("cuttingImages", None)
            image.update(colour="Blokk", material="Standard bútorlap", boardSize="2800 × 2070 mm")
        plan.update(mainRows=[], offcutRows=[])
    plan.pop("block_id", None)
    plan.update(colour="Blokk", material="Standard bútorlap", boardSize="2800 × 2070 mm")
    encoded = json.dumps(plan, ensure_ascii=False, allow_nan=False)
    if len(encoded.encode("utf-8")) > 2 * 1024 * 1024:
        raise ValueError("A blokk túl nagy.")
    with _connect(root) as conn:
        conn.execute("BEGIN IMMEDIATE")
        previous = conn.execute("SELECT revision FROM blocks WHERE id=?", (plan["id"],)).fetchone()
        if (previous[0] if previous else 0) != revision:
            raise PlanConflict("A blokk közben módosult. Nyisd meg újra.")
        updated = datetime.now(timezone.utc).isoformat()
        conn.execute("INSERT INTO blocks VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET plan=excluded.plan,revision=excluded.revision,updated_at=excluded.updated_at", (plan["id"], encoded, revision + 1, updated))
    return {"id": plan["id"], "plan": plan, "revision": revision + 1, "updated_at": updated}


def dispatch_block(root, block_id, block_revision, day, colour, revision):
    validate_day(day)
    if not isinstance(colour, str) or colour not in BLOCK_COLOURS:
        raise ValueError("Blokkhoz Canyon, San Remo vagy Sonoma szín választható.")
    if not isinstance(block_id, str) or type(block_revision) is not int or type(revision) is not int or revision < 0:
        raise ValueError("Hibás blokk vagy tervverzió.")
    with _connect(root) as conn:
        conn.execute("BEGIN IMMEDIATE")
        block = conn.execute("SELECT * FROM blocks WHERE id=?", (block_id,)).fetchone()
        if not block or block["revision"] != block_revision:
            raise PlanConflict("A blokk közben módosult. Nyisd meg újra.")
        row = conn.execute("SELECT * FROM days WHERE day=?", (day,)).fetchone()
        if (row["revision"] if row else 0) != revision:
            raise PlanConflict("A napi terv közben módosult. Próbáld újra a kiküldést.")
        images = block_images(json.loads(block["plan"]))
        if not images or any(not (image["mainRows"] or image["offcutRows"]) for image in images):
            raise ValueError("Kiküldés előtt adj méreteket minden vágási képhez.")
        evogloss = "evogloss" in colour.casefold()
        plans = json.loads(row["plans"]) if row else []
        for image in images:
            image.update(id=uuid.uuid4().hex, block_id=block_id, colour=colour.strip(), material="Evogloss lap" if evogloss else "Standard bútorlap", boardSize="2800 × 1220 mm" if evogloss else "2800 × 2070 mm")
            plans.append(image)
        validate_plans(plans)
        encoded = json.dumps(plans, ensure_ascii=False, allow_nan=False)
        if len(encoded.encode("utf-8")) > 2 * 1024 * 1024:
            raise ValueError("A napi terv túl nagy.")
        updated = datetime.now(timezone.utc).isoformat()
        conn.execute("INSERT INTO days VALUES (?,?,?,?) ON CONFLICT(day) DO UPDATE SET plans=excluded.plans,revision=excluded.revision,updated_at=excluded.updated_at", (day, encoded, revision + 1, updated))
    return {"day": day, "plans": plans, "revision": revision + 1, "updated_at": updated}
