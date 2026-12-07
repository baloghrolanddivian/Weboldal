import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook

from inventory_analytics import engine
from inventory_analytics.page import render_inventory_analytics


def workbook_bytes(rows):
    book = Workbook()
    for row in rows:
        book.active.append(row)
    output = io.BytesIO()
    book.save(output)
    book.close()
    return output.getvalue()


class OrderingTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.previous_runtime = engine._runtime_dir
        self.connections = []
        original_connect = engine._connect
        def connect():
            connection = original_connect()
            self.connections.append(connection)
            return connection
        self.connection_patch = patch.object(engine, '_connect', connect)
        self.connection_patch.start()
        engine.configure_inventory_analytics(Path(self.directory.name))

    def tearDown(self):
        engine._runtime_dir = self.previous_runtime
        for connection in self.connections:
            connection.close()
        self.connection_patch.stop()
        self.directory.cleanup()

    def seed(self):
        with engine._connect() as conn:
            conn.execute("INSERT INTO erp_reports VALUES ('c90','2026-11-11','consumption.xlsx','consumption',90,6)")
            for sku, available, incoming, consumption in (
                ('urgent', 0, 0, 10), ('low', 20, 0, 10), ('covered', 20, 100, 10),
                ('healthy', 80, 0, 10), ('inactive', 20, 0, 0), ('discontinued', 0, 0, 10),
            ):
                conn.execute(
                    "INSERT INTO erp_stock VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (sku, 'Vasalat', 'Termék <'+sku+'>', available, available, 0, 0, incoming,
                     0, 0, '', '', '', '', '2026-11-11', 'stock'),
                )
                conn.execute("INSERT INTO erp_consumption VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                             ('c90', '2026-11-11', 90, sku, 'Vasalat', sku, consumption, available, 'db', 0, '', ''))
            conn.execute("INSERT INTO erp_item_settings VALUES ('discontinued',1,'2026-11-11')")

    def test_only_actionable_shortages_are_ordered_and_statistics_remain_complete(self):
        self.seed()
        rows = engine.erp_dashboard()['rows']
        self.assertEqual([row['sku'] for row in rows if row['needs_order']], ['urgent', 'low'])
        self.assertEqual(len(rows), 6)
        self.assertEqual(engine.erp_dashboard()['kpis']['sku_count'], 5)

    def test_mapping_is_persistent_and_scoped_to_dataset(self):
        payload = workbook_bytes([['Cikkszám', 'Szervezet'], ['urgent', 'Beszállító A'], ['low', 'Beszállító A']])
        result = engine.import_erp_exports({'organization_file': ('organizations.xlsx', payload)})
        self.assertEqual(result['reports'][0]['rows'], 2)
        engine.import_organizations('update.xlsx', workbook_bytes([['Alkatrész szám', 'Szervezet'], ['low', 'Beszállító B']]))
        engine.import_organizations('doors.xlsx', workbook_bytes([['SKU', 'Organization'], ['low', 'Ajtók']]), 'doors')
        engine.configure_inventory_analytics(Path(self.directory.name))
        with engine._connect() as conn:
            actual = dict(conn.execute("SELECT sku,organization FROM item_organizations WHERE dataset='parts'"))
        self.assertEqual(actual, {'urgent': 'Beszállító A', 'low': 'Beszállító B'})

    def test_conflicting_or_incomplete_import_leaves_existing_mapping_untouched(self):
        engine.import_organizations('first.xlsx', workbook_bytes([['Cikkszám', 'Szervezet'], ['urgent', 'Eredeti']]))
        for rows in (
            [['urgent', 'Új'], ['urgent', 'Másik']],
            [['urgent', 'Új'], [None, 'Beszállító']],
        ):
            with self.assertRaises(ValueError):
                engine.import_organizations('bad.xlsx', workbook_bytes([['Cikkszám', 'Szervezet'], *rows]))
            with engine._connect() as conn:
                self.assertEqual(conn.execute('SELECT organization FROM item_organizations').fetchone()[0], 'Eredeti')

    def test_erp_master_data_allows_unassigned_suppliers(self):
        count = engine.import_organizations('master.xlsx', workbook_bytes([
            ['Alkatr.-szám', 'Alkatr.-leírás', 'Elsődleges ME', 'Szervezet'],
            ['PG_EM501', 'Dekoranyag', 'M', None],
            ['PE_ERI403', 'Hűtőfolyadék', 'L', 'Hranipex HUF'],
        ]))
        self.assertEqual(count, 1)
        with engine._connect() as conn:
            self.assertEqual(dict(conn.execute('SELECT sku,organization FROM item_organizations')),
                             {'PE_ERI403': 'Hranipex HUF'})

    def test_render_escapes_imported_names_and_has_supplier_column(self):
        self.seed()
        engine.import_organizations('org.xlsx', workbook_bytes([['Cikkszám', 'Szervezet'], ['urgent', '</script><script>alert(1)</script>']]))
        page = render_inventory_analytics().decode()
        self.assertNotIn('</script><script>alert(1)</script>', page)
        self.assertIn('id="order-table"', page)
        self.assertIn('<th>Beszállító</th><th>Elérhető</th><th>Havi átlagfogyás</th>', page)
        self.assertNotIn('id="erp-table"', page)


if __name__ == '__main__':
    unittest.main()
