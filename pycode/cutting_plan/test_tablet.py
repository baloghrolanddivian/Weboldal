"""Integration checks against an isolated SQLite database, never production."""
from copy import deepcopy
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

from . import tablet, store
from .pallet_store import load_pallets, list_putaway_pallets, save_wrapping


DAY = '2026-11-27'


class TabletTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.snapshot = tablet.load_state(self.root)

    def save(self):
        self.snapshot = tablet.save_state(self.root, self.snapshot['token'], deepcopy(self.snapshot['state']))
        return self.snapshot['state']

    def new_job(self):
        job = dict(id='VT-028', day=DAY, colour='Kasmír', name='', stage='plan', events=[],
                   rows=[dict(_id='r1', w=824, h=570, boards=4, pieces=24, actual=24, cut=False, wrap=False, reject=0, stored=False, group='main', strip100=False),
                         dict(_id='r2', w=874, h=570, boards='', pieces=12, actual=12, cut=False, wrap=False, reject=0, stored=False, group='main', strip100=False)])
        self.snapshot['state']['jobs'].append(job)
        self.save()
        return self.snapshot['state']['jobs'][0]

    def ready_pallet(self):
        job = self.new_job()
        job['stage'] = 'cut'
        self.save()
        job = self.snapshot['state']['jobs'][0]
        for r in job['rows']:
            r['cut'] = True
        self.save()
        state = self.snapshot['state']
        job = state['jobs'][0]
        state['pallets'].append(dict(id='RK-001', name='Raklap 1', day=DAY, status='draft',
                                     allocations=[dict(jobId=job['id'], rowIndex=i, quantity=r['actual']) for i, r in enumerate(job['rows'])]))
        self.save()
        state = self.snapshot['state']
        p = state['pallets'][0]
        p.update(status='ready', taskId='VT-029')
        source = state['jobs'][0]
        rows = [{**r, 'sourceColour': source['colour'], 'sourceJobId': source['id'], 'sourceRowIndex': i, 'boards': 0} for i, r in enumerate(source['rows'])]
        state['jobs'].append(dict(id='VT-029', origin='pallet', pallet=p['id'], name=p['name'], colour=source['colour'], day=DAY, stage='wrap', rows=rows, events=[]))
        self.save()
        return self.snapshot['state']['jobs'][1]

    def test_full_workflow_and_quantity_corrections_survive_reload(self):
        task = self.ready_pallet()
        self.assertEqual(self.snapshot['state']['jobs'][0]['stage'], 'cut_done')
        self.assertEqual(sum(a['quantity'] for a in load_pallets(self.root, DAY)['pallets'][0]['allocations']), 36)
        task['rows'][0].update(reject=2, wrap=True)
        self.save()
        task = self.snapshot['state']['jobs'][1]
        task['rows'][0]['reject'] = 1  # A completed row remains deliberately editable.
        task['rows'][1]['wrap'] = True
        task['stage'] = 'store'
        self.save()
        self.assertEqual(list_putaway_pallets(self.root)['pallets'][0]['wrapping_quantities']['["VT-028","mainRows","r1"]'], 23)
        task = self.snapshot['state']['jobs'][1]
        task['rows'][0].update(storedActual=21, stored=True)
        self.save()
        task = self.snapshot['state']['jobs'][1]
        task['rows'][0]['storedActual'] = 22
        self.save()
        task = self.snapshot['state']['jobs'][1]
        task['rows'][1]['stored'] = True
        task['stage'] = 'done'
        self.save()
        reopened = tablet.load_state(self.root)
        self.assertEqual(reopened['state']['jobs'][1]['stage'], 'done')
        self.assertEqual(reopened['state']['jobs'][1]['rows'][0]['storedActual'], 22)
        self.assertEqual(list_putaway_pallets(self.root)['pallets'], [])

    def test_invalid_quantity_rolls_back_every_change(self):
        task = self.ready_pallet()
        before = tablet.load_state(self.root)
        task['rows'][0]['reject'] = 100
        self.snapshot['state']['jobs'][0]['name'] = 'Should roll back'
        with self.assertRaises(ValueError):
            self.save()
        self.assertEqual(tablet.load_state(self.root), before)

    def test_conflicting_legacy_writer_is_detected(self):
        job = self.new_job()
        stale = deepcopy(self.snapshot)
        record = store.load_day(self.root, DAY)
        record['plans'][0]['colour'] = 'Canyon'
        store.save_day(self.root, DAY, record['plans'], record['revision'])
        with self.assertRaises(store.PlanConflict):
            tablet.save_state(self.root, stale['token'], stale['state'])
        self.assertEqual(store.load_day(self.root, DAY)['plans'][0]['colour'], 'Canyon')

    def test_cut_quantity_cannot_drop_below_allocations(self):
        self.ready_pallet()
        before = tablet.load_state(self.root)
        self.snapshot['state']['jobs'][0]['rows'][0]['actual'] = 23
        with self.assertRaises(ValueError):
            self.save()
        self.assertEqual(tablet.load_state(self.root), before)
        self.snapshot = before
        self.snapshot['state']['jobs'][0]['rows'][0]['actual'] = 25
        self.save()
        self.assertEqual(self.snapshot['state']['jobs'][0]['stage'], 'cut')

    def test_cut_mark_can_be_reversed_before_pallet_allocation(self):
        job = self.new_job()
        job['stage'] = 'cut'
        job['rows'][0].update(actual=23, cut=True)
        state = self.save()
        state['jobs'][0]['rows'][0]['cut'] = False
        self.save()
        row = tablet.load_state(self.root)['state']['jobs'][0]['rows'][0]
        self.assertFalse(row['cut'])
        self.assertEqual(row['actual'], 23)

        self.snapshot['state']['jobs'][0]['rows'][0]['cut'] = True
        state = self.save()
        state['pallets'].append(dict(id='RK-001', name='Raklap 1', day=DAY, status='draft',
                                     allocations=[dict(jobId=job['id'], rowIndex=0, quantity=23)]))
        self.save()
        before = tablet.load_state(self.root)
        self.snapshot['state']['jobs'][0]['rows'][0]['cut'] = False
        with self.assertRaisesRegex(ValueError, 'jelölés visszavonásához'):
            self.save()
        self.assertEqual(tablet.load_state(self.root), before)

    def test_sent_rows_can_be_edited_until_they_are_cut(self):
        job = self.new_job()
        job['stage'] = 'cut'
        state = self.save()
        job = state['jobs'][0]
        job.update(colour='Canyon', name='Új vágásnév')
        job['rows'][0].update(w=810, pieces=20, actual=20)
        state = self.save()
        job = state['jobs'][0]
        self.assertEqual((job['stage'], job['colour'], job['name']), ('cut', 'Canyon', 'Új vágásnév'))
        self.assertEqual((job['rows'][0]['w'], job['rows'][0]['actual']), (810, 20))

        job['rows'][0]['actual'] = 17
        state = self.save()
        self.assertEqual(state['jobs'][0]['rows'][0]['actual'], 17)
        stale = deepcopy(self.snapshot)
        state['jobs'][0]['rows'][1]['cut'] = True
        state = self.save()
        stale['state']['jobs'][0]['rows'][1]['w'] = 999
        with self.assertRaises(store.PlanConflict):
            tablet.save_state(self.root, stale['token'], stale['state'])

        state['jobs'][0]['rows'][0].update(pieces=10, actual=10)
        state = self.save()
        state['jobs'][0]['rows'][0].update(pieces=20, actual=20)
        self.save()
        before = tablet.load_state(self.root)
        self.assertEqual([(r['actual'], r['cut']) for r in before['state']['jobs'][0]['rows']], [(20, False), (12, True)])
        for field, value in (('w', 999), ('boards', 3), ('colour', 'Sonoma')):
            with self.subTest(field=field):
                desired = deepcopy(before['state'])
                job = desired['jobs'][0]
                target = job if field == 'colour' else job['rows'][1 if field == 'w' else 0]
                target[field] = value
                with self.assertRaisesRegex(ValueError, 'levágottnak'):
                    tablet.save_state(self.root, before['token'], desired)
                self.assertEqual(tablet.load_state(self.root), before)

    def test_putaway_cannot_exceed_wrapped_quantity(self):
        task = self.ready_pallet()
        for r in task['rows']:
            r['wrap'] = True
        task['stage'] = 'store'
        self.save()
        task = self.snapshot['state']['jobs'][1]
        task['rows'][0].update(storedActual=25, stored=True)
        with self.assertRaises(ValueError):
            self.save()

    def test_legacy_plan_and_progress_are_preserved(self):
        plans = json.loads(Path(__file__).with_name('preview_sample_199.json').read_text(encoding='utf-8'))['plans']
        store.save_day(self.root, DAY, plans, 0)
        plan = plans[0]
        row = plan['mainRows'][0]
        store.save_progress(self.root, DAY, plan['id'], 'mainRows', row['id'], 288, True, 0, 1)
        self.snapshot = tablet.load_state(self.root)
        self.save()
        self.assertEqual(store.load_day(self.root, DAY)['plans'], plans)
        self.assertEqual(store.load_day(self.root, DAY)['progress'][0]['actual'], 288)
        self.assertEqual(sum(int(r['boards'] or 0) for j in self.snapshot['state']['jobs'] for r in j['rows']), 199)

    def test_block_cutting_images_stay_separate_in_tablet(self):
        image = dict(id='first', colour='Blokk', material='Standard bútorlap', boardSize='2800 × 2070 mm',
                     cutting_image_name='Első vágás', mainRows=[dict(id='row', sizeMode='manual', width='600',
                         height='400', boards='2', pieces='12')], offcutRows=[])
        second = dict(deepcopy(image), id='second', cutting_image_name='Második vágás')
        block = dict(image, id='block', name='Polcok', cuttingImages=[image, second])
        store.save_block(self.root, block, 0)
        store.dispatch_block(self.root, 'block', 1, DAY, 'Sonoma', 0)
        self.snapshot = tablet.load_state(self.root)
        state = self.snapshot['state']
        self.assertEqual([j['cutName'] for j in state['jobs']], ['Első vágás', 'Második vágás'])
        for i, template in enumerate(state['templates']):
            self.assertEqual(template['blockId'], 'block')
            job = dict(deepcopy(state['jobs'][i]), id=f'copy-{i}', stage='plan')
            state['jobs'].append(job)
        saved = self.save()
        copies = [j for j in saved['jobs'] if j['stage'] == 'plan']
        self.assertEqual([(j['colour'], j['blockName'], j['cutName']) for j in copies],
                         [('Sonoma', 'Polcok', 'Első vágás'), ('Sonoma', 'Polcok', 'Második vágás')])

    def test_live_html_has_no_sample_data_and_all_roles_share_header(self):
        for role in ('plan', 'cut', 'wrap', 'store'):
            page = tablet.render_page(role).decode()
            self.assertIn('const SAMPLE199 = null;', page)
            self.assertIn('window.CUTTING_LIVE=', page)
            self.assertNotIn('TABLETES PRÓBA · Mintaadatok', page)
            self.assertIn('.heading h1,.operator-mode>.heading h1,.ledger-mode .sheet-day h1', page)

    def test_staff_can_open_recut_but_work_data_requires_admin(self):
        import app

        class Handler(app.InvoiceHandler):
            def current_user(self):
                if self.headers.get("X-Test-Admin") == "1":
                    return app.AuthUser("admin", "Admin", True)
                return app.AuthUser("manufacturer", "Manufacturer", False)

            def log_message(self, *_):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()

        def request(path, method="GET", admin=False):
            conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            try:
                body = "{}" if method == "POST" else None
                conn.request(method, path, body, {"X-Test-Admin": str(int(admin)), "X-Requested-With": "Divian-HUB"})
                response = conn.getresponse()
                return response.status, response.read().decode("utf-8")
            finally:
                conn.close()

        try:
            with (
                patch.object(app, "load_cutting_tablet_state", return_value={"token": "private-token"}),
                patch.object(Handler, "recut_inventory_session", return_value={"rows": [{"icg_code": "Fehér"}]}),
                patch.object(app.cutting_recut, "book", return_value={"quantity": 1}) as booking,
            ):
                for path, role in app.CUTTING_TABLET_ROLES.items():
                    status, page = request(path)
                    self.assertEqual(status, 200)
                    self.assertIn('"canManage": false', page)
                    self.assertIn('"endpoint": null', page)
                    self.assertIn(f'"role": "{role}"', page)
                for path in ("/tablet-state", "/tortenet?stage=szabasz", "/napok", "/blokkok", "/raklapok",
                             "/foliazasra-var", "/elpakolasra-var", "/raklap-nyomtatas", "/szabasz/tortenet"):
                    self.assertEqual(request(app.CUTTING_PLAN_ROUTE + path)[0], 403)
                self.assertEqual(request(app.MANUFACTURING_PART_HISTORY_ROUTE)[0], 403)
                self.assertEqual(request(app.CUTTING_PLAN_ROUTE + "/tablet-state", "POST")[0], 403)
                self.assertEqual(request(app.CUTTING_PLAN_ROUTE + "/raklapok", "POST")[0], 403)
                self.assertEqual(request(app.cutting_recut.COLOURS_ROUTE)[0], 200)
                self.assertEqual(request(app.cutting_recut.BOOK_ROUTE, "POST")[0], 200)
                booking.assert_called_once()
                admin_page = request(app.CUTTING_PLAN_ROUTE, admin=True)[1]
                self.assertIn('"canManage": true', admin_page)
                self.assertIn('"role": "recut"', admin_page)
                self.assertEqual(json.loads(request(app.CUTTING_PLAN_ROUTE + "/tablet-state", admin=True)[1])["token"], "private-token")
        finally:
            server.shutdown()
            server.server_close()
            worker.join()


if __name__ == '__main__':
    unittest.main()
