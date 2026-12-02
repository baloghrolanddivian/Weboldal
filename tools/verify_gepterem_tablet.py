"""Check the tablet adapter on a SQLite backup; never modify the source DB."""
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from contextlib import closing

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'pycode'))
from cutting_plan.tablet import load_state, save_state


def verify(source):
    with tempfile.TemporaryDirectory() as directory:
        target = Path(directory) / 'daily-plans.sqlite3'
        with closing(sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True)) as original:
            with closing(sqlite3.connect(target)) as copy:
                original.backup(copy)
        before = load_state(target.parent)
        after = save_state(target.parent, before['token'], before['state'])
        assert before['state'] == after['state'], 'An unchanged snapshot must round-trip unchanged'
        print(json.dumps({'ok': True, 'jobs': len(after['state']['jobs']),
                          'pallets': len(after['state']['pallets']),
                          'templates': len(after['state']['templates'])}))


if __name__ == '__main__':
    verify(Path(sys.argv[1]))
