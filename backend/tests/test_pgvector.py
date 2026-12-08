"""Optional: exercises the Supabase/pgvector store on a real Postgres.

Skipped unless `pgserver` is installed (pip install pgserver), which bundles Postgres + pgvector.
"""
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("pgserver")


def test_pgvector_store_end_to_end(tmp_path):
    script = Path(__file__).with_name("pgvector_smoke.py")
    r = subprocess.run([sys.executable, str(script), str(tmp_path)], capture_output=True, text=True, timeout=300)
    assert "PGVECTOR_OK" in r.stdout, r.stdout[-2000:] + r.stderr[-4000:]
