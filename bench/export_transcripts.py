"""Export saved versions for human-labelled comparisons without changing the journal."""
import argparse
import sqlite3
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('session_id')
parser.add_argument('--database', type=Path, default=Path('data/receipts.db'))
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args()
if not args.database.is_file():
    parser.error('Database does not exist')
args.output.mkdir(parents=True, exist_ok=True)
db = sqlite3.connect(args.database.resolve().as_uri() + '?mode=ro', uri=True)
try:
    versions = db.execute('SELECT id, source FROM transcript_versions WHERE session_id=? ORDER BY rowid', (args.session_id,)).fetchall()
    if not versions:
        raise SystemExit('No transcript versions found; open the stopped session in the library first.')
    for version, source in versions:
        rows = db.execute('SELECT text FROM revision_lines WHERE version_id=? ORDER BY t_start_ms,id', (version,)).fetchall()
        path = args.output / f'{version}.txt'
        with path.open('x', encoding='utf-8') as out:
            out.write('\n'.join(row[0] for row in rows) + '\n')
        print(f'{source}: {path}')
finally:
    db.close()
