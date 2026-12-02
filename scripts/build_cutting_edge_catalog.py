"""Rebuild the cutting edge catalogue from manufacturing XML (read-only sources).

Run: py scripts/build_cutting_edge_catalog.py [--root PATH] [--limit 1000]
Use --limit 0 to scan every production folder. The website reads the JSON output,
so loading a workstation never waits for the manufacturing network drive.
"""

import argparse
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import re
import xml.etree.ElementTree as ET


def collect(root, limit=1000):
    folders = sorted((p for p in root.iterdir() if p.is_dir() and p.name.isdigit()), key=lambda p: int(p.name), reverse=True)
    if limit:
        folders = folders[:limit]
    found = {}
    files = 0
    for folder in folders:
        for name in ('Osszekeszito.xml', 'CNC.xml', 'Alkatresz_kesz.xml', 'Front_osszekeszito.xml'):
            path = folder / name
            if not path.is_file():
                continue
            try:
                tree = ET.parse(path)
            except (OSError, ET.ParseError):
                continue
            files += 1
            for con in tree.iter():
                if con.tag.split('}')[-1].casefold() != 'con':
                    continue
                fields = {c.tag.split('}')[-1].casefold(): (c.text or '').strip() for c in con}
                edge = re.sub(r'\s+', '', fields.get('elzartip') or fields.get('elzaras') or '').upper()
                # Confirmed shop-floor convention: K means edging all four sides.
                source_edge = edge
                if edge == 'K':
                    edge = '2H2R'
                if not re.fullmatch(r'(?:[12]H(?:[12]R)?|[12]R|N|FE)', edge):
                    continue
                try:
                    dims = [Decimal(fields[k]) for k in ('hossz', 'szelleseg')]
                    if any(v != v.to_integral_value() or not 20 <= v <= 4000 for v in dims):
                        continue
                    width, height = sorted(map(int, dims))
                except (KeyError, InvalidOperation, ValueError):
                    continue
                colour = fields.get('szin', '')
                thickness = fields.get('vastag', '')
                key = width, height, colour, edge, thickness
                record = found.setdefault(key, {'width': width, 'height': height, 'colour': colour, 'edge': edge, 'thickness': thickness, 'source_edges': set(), 'descriptions': set(), 'sources': set()})
                record['source_edges'].add(source_edge)
                record['descriptions'].add(fields.get('leiras') or fields.get('itmdescription') or '')
                record['sources'].add(f'{folder.name}/{name}')
    records = []
    for record in found.values():
        records.append({**record, 'source_edges': sorted(record['source_edges']), 'descriptions': sorted(record['descriptions'] - {''}), 'source_count': len(record['sources']), 'sources': sorted(record['sources'], reverse=True)[:3]})
    return {'generated_at': datetime.now(timezone.utc).isoformat(), 'source_root': str(root), 'folder_count': len(folders), 'file_count': files, 'records': sorted(records, key=lambda r: (r['width'], r['height'], r['colour'], r['edge'], r['thickness']))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(os.getenv('DIVIAN_MANUFACTURING_ROOT', r'J:\inSightData\Output\Gyartasi_papirok')))
    parser.add_argument('--limit', type=int, default=1000)
    parser.add_argument('--output', type=Path, default=Path(__file__).resolve().parents[1] / 'data' / 'cutting-edge-catalog.json')
    args = parser.parse_args()
    if args.limit < 0:
        parser.error('--limit must be nonnegative')
    result = collect(args.root, args.limit)
    if not result['records']:
        raise SystemExit('No edge specifications found; existing catalogue was preserved.')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temporary.replace(args.output)
    print(f"Imported {len(result['records'])} specifications / {len({(r['width'],r['height']) for r in result['records']})} sizes from {result['file_count']} XML files.")


if __name__ == '__main__':
    main()
