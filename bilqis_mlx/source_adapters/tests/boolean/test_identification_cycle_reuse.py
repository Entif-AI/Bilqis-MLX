"""Pinned predecessor specimen parity and cycle-local graph validation."""
import hashlib
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from bilqis_mlx import boolean_identification as identification
from bilqis_mlx.grade_a_probe import read_sources


SOURCE = Path(__file__).resolve().parents[4] / "vendor" / "legacy-v16"


@pytest.mark.skipif(not (SOURCE / "bilqis_micro/kernel.py").is_file(),
                    reason="pinned legacy source unavailable")
def test_cycle_validates_graph_once_and_preserves_predecessor_rows():
    graph = read_sources(SOURCE)[2]
    with patch.object(identification, "_require_historical_graph",
                      wraps=identification._require_historical_graph) as verify:
        rows = identification.draw_identification(SOURCE, graph, seed=37129, each=12)
        assert verify.call_count == 1
        assert identification.encode_record(rows[0]["record"], SOURCE, graph) == rows[0]["tokens"]
        assert verify.call_count == 2
    digest = hashlib.sha256(json.dumps(
        rows, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        allow_nan=False).encode()).hexdigest()
    # Calculated from the pre-change feature-branch generator (fcebe007a).
    assert digest == "445048d4d8beedb277756228d69db4d5640ede34498b934653cabab4d42caad9"
