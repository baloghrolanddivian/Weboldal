"""Tablet UI adapter over the existing cutting, pallet and history stores.

The browser submits an optimistic snapshot. All differences are validated by
the domain stores and committed together; the legacy APIs use the same tables.
"""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import uuid

from manufacturing.routes import MANUFACTURING_ROUTE

from .store import (_connect, atomic, PlanConflict, _row_signature, save_day,
                    save_progress, save_block, block_images, validate_day)
from .pallet_store import save_pallet, delete_pallet, save_wrapping, save_putaway, wrapping_key
from .recut import BOOK_ROUTE, COLOURS_ROUTE, MARKED_ROUTE, SEARCH_ROUTE
from .recut_jobs import QUEUE_ROUTE

TABLES = ('days', 'blocks', 'progress', 'pallets', 'pallet_dispatch',
          'pallet_wrapping', 'pallet_wrapping_quantities', 'pallet_putaway',
          'pallet_putaway_items', 'pallet_putaway_quantities', 'tablet_meta')


def _records(conn, table):
    return [dict(r) for r in conn.execute(f'SELECT * FROM {table} ORDER BY rowid')]


def _meta(conn, key, value):
    conn.execute('INSERT INTO tablet_meta VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',
                 (key, json.dumps(value, ensure_ascii=False)))


def _snapshot(conn):
    data = {table: _records(conn, table) for table in TABLES}
    token = hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    meta = {r['key']: json.loads(r['value']) for r in data['tablet_meta']}
    blocks = {r['id']: json.loads(r['plan']) for r in data['blocks']}
    progress = {(r['day'], r['plan_id'], r['row_group'], r['row_id']): r for r in data['progress']}
    jobs, sources, pallets = [], {}, []
    for day in data['days']:
        for plan in json.loads(day['plans']):
            info = meta.get(f"job:{day['day']}:{plan['id']}", {})
            job = dict(id=info.get('id', f"{day['day']}::{plan['id']}"),
                       _planId=plan['id'], day=day['day'], colour=plan['colour'],
                       material=plan['material'], name=info.get('name', plan.get('cutting_image_name', '')),
                       stage=info.get('stage', 'cut'), rows=[], events=info.get('events', []))
            if plan.get('block_id'):
                block_id = plan['block_id']
                job.update(blockId=block_id, blockName=blocks.get(block_id, {}).get('name') or 'Blokk',
                           cutName=plan.get('cutting_image_name', ''))
            for group in ('mainRows', 'offcutRows'):
                for r in plan[group]:
                    p = progress.get((day['day'], plan['id'], group, r['id']))
                    if p and p['signature'] != _row_signature(plan, group, r):
                        p = None
                    number = lambda value: int(value) if str(value) else ''
                    item = dict(_id=r['id'], w=number(r.get('width', '')), h=number(r.get('height', '')),
                                boards=number(r.get('boards', '')), pieces=number(r.get('pieces', '')),
                                actual=p['actual'] if p else number(r.get('pieces', '')), cut=bool(p and p['done']),
                                wrap=False, reject=0, stored=False, strip100=bool(r.get('strip100')),
                                group='main' if group == 'mainRows' else 'offcut')
                    sources[(day['day'], plan['id'], group, r['id'])] = (job, len(job['rows']))
                    job['rows'].append(item)
            jobs.append(job)
    wrapping = {r['pallet_id']: r for r in data['pallet_wrapping']}
    dispatched_at = {r['pallet_id']: r['sent_at'] for r in data['pallet_dispatch']}
    quantities = {r['pallet_id']: json.loads(r['quantities']) for r in data['pallet_wrapping_quantities']}
    stored_quantities = {r['pallet_id']: json.loads(r['quantities']) for r in data['pallet_putaway_quantities']}
    stored = {r['pallet_id'] for r in data['pallet_putaway']}
    stored_items = {(r['pallet_id'], r['item_key']) for r in data['pallet_putaway_items']}
    ready_totals = {}
    for p in data['pallets']:
        info = meta.get('pallet:' + p['id'], {})
        pallet = dict(id=p['id'], day=p['day'], name=p['name'], status=p['status'], allocations=[])
        task_rows = []
        w = wrapping.get(p['id'], {})
        marks = json.loads(w.get('items', '{}'))
        for a in json.loads(p['allocations']):
            source = sources.get((p['day'], a['plan_id'], a['row_group'], a['row_id']))
            if not source:
                raise ValueError('Egy raklap forrássora hiányzik. Az adatokat helyre kell állítani.')
            job, index = source
            pallet['allocations'].append(dict(jobId=job['id'], rowIndex=index, quantity=a['quantity']))
            key = wrapping_key(a)
            actual = quantities.get(p['id'], {}).get(key, a['quantity'])
            task_rows.append({**job['rows'][index], 'actual': a['quantity'], 'pieces': a['quantity'],
                              'boards': 0, 'cut': True, 'wrap': marks.get(key, False),
                              'reject': a['quantity'] - actual,
                              'storedActual': stored_quantities.get(p['id'], {}).get(key, actual),
                              'stored': p['id'] in stored or (p['id'], key) in stored_items,
                              'sourceColour': job['colour'], 'sourceJobId': job['id'], 'sourceRowIndex': index})
            if p['status'] == 'ready':
                source_key = (job['id'], index)
                ready_totals[source_key] = ready_totals.get(source_key, 0) + a['quantity']
        if p['status'] == 'ready':
            pallet['taskId'] = info.get('taskId', 'pallet::' + p['id'])
            pallet['closedAt'] = dispatched_at.get(p['id'], p['updated_at'])
            palette = list(dict.fromkeys(r['sourceColour'] for r in task_rows))
            jobs.append(dict(id=pallet['taskId'], origin='pallet', pallet=p['id'], name=p['name'], day=p['day'],
                             colour=palette[0] if len(palette) == 1 else 'Vegyes raklap', rows=task_rows,
                             stage='done' if p['id'] in stored else 'store' if w.get('completed_at') else 'wrap',
                             events=info.get('events', [])))
        pallets.append(pallet)
    for job in jobs:
        if job.get('origin') != 'pallet' and job['stage'] != 'plan':
            job['stage'] = 'cut_done' if job['rows'] and all(r['cut'] and ready_totals.get((job['id'], i), 0) >= int(r['actual'] or 0) for i, r in enumerate(job['rows'])) else 'cut'
    templates = []
    for block_id, plan in blocks.items():
        for index, image in enumerate(block_images(plan)):
            rows = []
            for group in ('mainRows', 'offcutRows'):
                rows += [dict(w=r.get('width', ''), h=r.get('height', ''), boards=r.get('boards', ''),
                              pieces=r.get('pieces', ''), strip100=bool(r.get('strip100')),
                              group='main' if group == 'mainRows' else 'offcut') for r in image.get(group, [])]
            templates.append(dict(_id=f"{block_id}:{index}", blockId=block_id,
                                  name=plan.get('name') or plan['colour'],
                                  cutName=image.get('cutting_image_name', ''), rows=rows))
    return dict(token=token, state=dict(version=3, jobs=jobs, pallets=pallets, templates=templates, activePallets={}))


def load_state(root):
    with _connect(root) as conn:
        conn.execute('BEGIN')
        return _snapshot(conn)


def _integer(value):
    if type(value) is not int or not 0 <= value <= 9999999:
        raise ValueError('A darabszám nemnegatív egész szám legyen.')
    return value


def _row_group(row):
    return 'offcutRows' if row.get('group') == 'offcut' else 'mainRows'


def _rows(job):
    result = {'mainRows': [], 'offcutRows': []}
    for row in job['rows']:
        group = _row_group(row)
        item = dict(id=row['_id'], sizeMode='manual', width=str(row['w']), height=str(row['h']),
                    pieces=str(row['pieces']), strip100=bool(row.get('strip100')))
        if group == 'mainRows':
            item['boards'] = str(row['boards'])
        result[group].append(item)
    return result


def save_state(root, expected, desired):
    if not isinstance(desired, dict) or not isinstance(desired.get('jobs'), list) or not isinstance(desired.get('pallets'), list) or not isinstance(desired.get('templates'), list):
        raise ValueError('Hibás tabletes mentés.')
    if len(desired['jobs']) > 10000 or len(desired['pallets']) > 10000:
        raise ValueError('Túl sok tétel.')
    ids = [j.get('id') for j in desired['jobs']]
    if any(not isinstance(i, str) or not i or len(i) > 250 for i in ids) or len(set(ids)) != len(ids):
        raise ValueError('Hibás vagy ismétlődő munkaazonosító.')
    with atomic(root) as conn:
        current = _snapshot(conn)
        if current['token'] != expected:
            raise PlanConflict('Közben másik kolléga is mentett. Betöltöttük a friss adatokat; ismételd meg a módosítást.')
        old = {j['id']: j for j in current['state']['jobs']}
        jobs = {j['id']: j for j in desired['jobs']}
        old_pallets = {p['id']: p for p in current['state']['pallets']}
        pallets = {p['id']: p for p in desired['pallets']}
        if len(pallets) != len(desired['pallets']):
            raise ValueError('Ismétlődő raklap.')
        # Persist plan changes before progress, so row signatures refer to the new plan.
        day_records = {r['day']: r for r in _records(conn, 'days')}
        days = {j['day'] for j in [*old.values(), *jobs.values()] if j.get('origin') != 'pallet'}
        native_jobs = {}
        edited_rows = {}
        for day in days:
            validate_day(day)
            record = day_records.get(day)
            previous_plans = json.loads(record['plans']) if record else []
            by_id = {p['id']: p for p in previous_plans}
            plans = []
            for job in desired['jobs']:
                if job.get('origin') == 'pallet' or job['day'] != day:
                    continue
                prior = old.get(job['id'])
                if prior and (prior['day'] != day or prior.get('origin') == 'pallet'):
                    raise ValueError('A munka napja nem módosítható.')
                plan_id = prior['_planId'] if prior else job['id']
                native_jobs[job['id']] = (day, plan_id)
                plan = deepcopy(by_id.get(plan_id, dict(id=plan_id, material='Standard bútorlap', boardSize='2800 × 2070 mm')))
                plan['colour'] = job['colour']
                if not prior and job.get('blockId'):
                    if not any(t['blockId'] == job['blockId'] and t['cutName'] == job.get('cutName') for t in current['state']['templates']):
                        raise ValueError('A blokk vágási képe nem található.')
                    plan.update(block_id=job['blockId'], cutting_image_name=job['cutName'])
                    if 'evogloss' in job['colour'].casefold():
                        plan.update(material='Evogloss lap', boardSize='2800 × 1220 mm')
                rows = _rows(job)
                previous_view = _rows(prior) if prior else {}
                previous_shapes = {(g, r['id']): r for g, items in previous_view.items() for r in items}
                changed = {(g, r['id']) for g, items in rows.items() for r in items if previous_shapes.get((g, r['id'])) != r}
                if rows != previous_view:
                    for group, items in rows.items():
                        previous_rows = {r['id']: r for r in plan.get(group, [])}
                        plan[group] = [({**previous_rows.get(r['id'], {}), **r} if (group, r['id']) in changed else previous_rows[r['id']])
                                       for r in items]
                if prior and job['colour'] != prior['colour']:
                    changed.update(previous_shapes)
                edited_rows[job['id']] = changed
                if job.get('stage') not in ('plan', 'cut', 'cut_done'):
                    raise ValueError('Hibás szabászati állapot.')
                if job['stage'] == 'plan' and prior and prior['stage'] != 'plan' and any(r['cut'] for r in prior['rows']):
                    raise ValueError('A vágás már elkezdődött, a kiküldés nem vonható vissza.')
                plans.append(plan)
                _meta(conn, f'job:{day}:{plan_id}', dict(id=job['id'], name=str(job.get('name', ''))[:200], stage=job['stage'], events=job.get('events', [])[-100:]))
            removed = [j for j in old.values() if j.get('origin') != 'pallet' and j['day'] == day and j['id'] not in jobs]
            if any(j['stage'] != 'plan' for j in removed):
                raise ValueError('Csak ki nem küldött szín törölhető.')
            if plans != previous_plans:
                save_day(root, day, plans, record['revision'] if record else 0)
        for job in desired['jobs']:
            if job.get('origin') == 'pallet':
                continue
            prior = old.get(job['id'])
            day, plan_id = native_jobs[job['id']]
            old_rows = {(_row_group(r), r['_id']): r for r in prior['rows']} if prior else {}
            for row in job['rows']:
                group = _row_group(row)
                key = (group, row['_id'])
                before = old_rows.get(key)
                if before and row['actual'] == before['actual'] and row['cut'] == before['cut']:
                    continue
                if job['stage'] == 'plan':
                    if row['cut']:
                        raise ValueError('Előbb küldd ki a színt szabászatra.')
                    continue
                if key in edited_rows[job['id']] and not row['cut']:
                    continue  # Uncut plan edits supply the planned quantity, not cutter progress.
                actual = _integer(row['actual'])
                previous = conn.execute('SELECT revision FROM progress WHERE day=? AND plan_id=? AND row_group=? AND row_id=?', (day, plan_id, group, row['_id'])).fetchone()
                revision = conn.execute('SELECT revision FROM days WHERE day=?', (day,)).fetchone()[0]
                save_progress(root, day, plan_id, group, row['_id'], actual, row['cut'], previous[0] if previous else 0, revision)
        # Pallet changes use the existing capacity and allocation checks.
        for pallet_id, before in old_pallets.items():
            if pallet_id not in pallets:
                revision = conn.execute('SELECT revision FROM pallets WHERE id=?', (pallet_id,)).fetchone()[0]
                delete_pallet(root, before['day'], pallet_id, revision)
        for pallet_id, pallet in pallets.items():
            before = old_pallets.get(pallet_id)
            if before and all(pallet.get(k) == before.get(k) for k in ('day', 'name', 'status', 'allocations')):
                continue
            allocations = []
            for a in pallet['allocations']:
                source = jobs.get(a['jobId'])
                if not source or source.get('origin') == 'pallet' or source['day'] != pallet['day'] or type(a['rowIndex']) is not int or not 0 <= a['rowIndex'] < len(source['rows']):
                    raise ValueError('Hibás raklap-forrássor.')
                row = source['rows'][a['rowIndex']]
                if not row['cut']:
                    raise ValueError('Csak levágott tétel kerülhet raklapra.')
                allocations.append(dict(plan_id=native_jobs[source['id']][1], row_group='offcutRows' if row['group'] == 'offcut' else 'mainRows', row_id=row['_id'], quantity=a['quantity']))
            revision = conn.execute('SELECT revision FROM pallets WHERE id=?', (pallet_id,)).fetchone()
            save_pallet(root, pallet['day'], pallet_id, pallet['name'], pallet['status'], allocations, revision[0] if revision else 0)
            _meta(conn, 'pallet:' + pallet_id, dict(taskId=pallet.get('taskId', 'pallet::' + pallet_id), events=[]))
        expected_tasks = {p.get('taskId', 'pallet::' + p['id']): p for p in pallets.values() if p['status'] == 'ready'}
        for task in desired['jobs']:
            if task.get('origin') != 'pallet':
                continue
            pallet = expected_tasks.get(task['id'])
            if not pallet:
                raise ValueError('A raklapfeladat nem található.')
            prior = old.get(task['id'])
            if prior == task:
                continue
            record = conn.execute('SELECT * FROM pallets WHERE id=?', (pallet['id'],)).fetchone()
            allocations = json.loads(record['allocations'])
            if len(task['rows']) != len(allocations):
                raise ValueError('A raklap méretsorai nem módosíthatók.')
            items, quantities, putaway_quantities, putaway_items = {}, {}, {}, []
            for row, allocation in zip(task['rows'], allocations):
                key = wrapping_key(allocation)
                source = jobs.get(row.get('sourceJobId'))
                index = row.get('sourceRowIndex')
                if not source or type(index) is not int or not 0 <= index < len(source['rows']):
                    raise ValueError('Hibás raklaptétel.')
                original = source['rows'][index]
                if native_jobs[source['id']][1] != allocation['plan_id'] or original['_id'] != allocation['row_id'] or row['actual'] != allocation['quantity']:
                    raise ValueError('A raklap tartalma nem írható át a dolgozói nézetből.')
                items[key] = row['wrap']
                quantities[key] = _integer(row['actual']) - _integer(row['reject'])
                putaway_quantities[key] = _integer(row.get('storedActual', quantities[key]))
                if row['stored']:
                    putaway_items.append(key)
            wrapping = conn.execute('SELECT * FROM pallet_wrapping WHERE pallet_id=?', (pallet['id'],)).fetchone()
            if not wrapping or not wrapping['completed_at']:
                if task['stage'] not in ('wrap', 'store', 'done'):
                    raise ValueError('Hibás fóliázási állapot.')
                save_wrapping(root, pallet['id'], wrapping['revision'] if wrapping else 0, record['revision'], items, task['stage'] in ('store', 'done'), quantities)
            else:
                saved = conn.execute('SELECT quantities FROM pallet_wrapping_quantities WHERE pallet_id=?', (pallet['id'],)).fetchone()
                if task['stage'] == 'wrap' or items != json.loads(wrapping['items']) or quantities != json.loads(saved[0]):
                    raise ValueError('A fóliázás már le van zárva.')
            if task['stage'] in ('store', 'done'):
                old_stored = {r[0] for r in conn.execute('SELECT item_key FROM pallet_putaway_items WHERE pallet_id=?', (pallet['id'],))}
                if not old_stored <= set(putaway_items) or task['stage'] == 'done' and len(putaway_items) != len(allocations):
                    raise ValueError('Ellenőrizd az elpakolt méretsorokat.')
                save_putaway(root, pallet['id'], putaway_items, putaway_quantities)
            _meta(conn, 'pallet:' + pallet['id'], dict(taskId=task['id'], events=task.get('events', [])[-100:]))
        if {j['id'] for j in desired['jobs'] if j.get('origin') == 'pallet'} != set(expected_tasks):
            raise ValueError('A kész raklapfeladat nem törölhető.')
        known_templates = {t['_id'] for t in current['state']['templates']}
        for template in desired['templates']:
            if template.get('_id') in known_templates:
                continue
            plan = dict(id=uuid.uuid4().hex, name=template['name'], colour=template['name'], material='Standard bútorlap', boardSize='2800 × 2070 mm', **_rows(template))
            save_block(root, plan, 0)
        return _snapshot(conn)


def render_page(role='plan', *, can_manage=False):
    html = Path(__file__).with_name('preview.html').read_text(encoding='utf-8')
    # Live rendering has no sample data or localStorage state initialization.
    import re
    html = re.sub(r'^const SAMPLE199 = .*?;$', 'const SAMPLE199 = null;', html, flags=re.M)
    html = html.replace('<div class="trial">TABLETES PRÓBA · Mintaadatok, helyi mentés</div>', '')
    config = json.dumps(dict(role=role, canManage=can_manage,
                             endpoint='/apps/szabasterv/tablet-state' if can_manage else None,
                             manufacturingRoute=MANUFACTURING_ROUTE,
                             recut=dict(search=SEARCH_ROUTE, book=BOOK_ROUTE, colours=COLOURS_ROUTE,
                                        marked=MARKED_ROUTE, queue=QUEUE_ROUTE)))
    recut = Path(__file__).with_name('recut.js').read_text(encoding='utf-8')
    recut += "\n" + Path(__file__).with_name('recut_jobs.js').read_text(encoding='utf-8')
    html = html.replace('<script>', '<script>window.CUTTING_LIVE=' + config + ';</script><script>' + recut + '</script><script>', 1)
    return html.encode('utf-8')
