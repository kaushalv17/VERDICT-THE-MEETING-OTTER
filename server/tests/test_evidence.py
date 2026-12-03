import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from receipts.evidence import Citation, LineRevision, validate_citation


def test_exact_offsets_and_revision_are_required():
    line = LineRevision('L1', 1, 'Priya said “Friday”, not Monday.', 100, 200)
    quote = '“Friday”'
    start = line.text.index(quote)
    assert validate_citation(line, Citation('L1', 1, start, start + len(quote), quote))
    assert not validate_citation(line, Citation('L1', 2, start, start + len(quote), quote))
    assert not validate_citation(line, Citation('L1', 1, start, start + len(quote), 'Friday'))
    assert not validate_citation(line, Citation('L1', 1, start, start + len(quote), '“Monday”'))
    assert not validate_citation(line, Citation('L1', 1, -1, start, quote))
