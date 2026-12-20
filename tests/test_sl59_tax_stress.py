import csv
import os
import subprocess
import sys
from pathlib import Path


def test_reproduce_pinned_sl59_panel(tmp_path):
    root = Path(__file__).resolve().parents[1]
    study = root / 'research/reports/sl59_payable'
    # Later Shadow snapshots can revise history. Verify the pinned analysis
    # against its own historical inputs rather than changing the benchmark.
    subprocess.run([sys.executable, str(study / 'study.py')], cwd=tmp_path,
                   env={**os.environ, 'STOCKLENS_REPO':str(root), 'PYTHONPATH':str(root)},
                   check=True)
    with (tmp_path / 'results.csv').open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 128
    assert (tmp_path / 'results.csv').read_bytes() == (study / 'results.csv').read_bytes()
