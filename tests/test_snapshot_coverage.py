"""The coverage script, run as a command on the frozen snapshot.

AGENTS.md makes it the source of strike-coverage facts, so its cell counts
are pinned, as recomputed on the frozen snapshot with moneyness K / F.
"""
import re
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "snapshot_coverage.py"


def _run(*args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], capture_output=True, text=True, timeout=120,
    )


@pytest.mark.parametrize(
    "range_args, source, bounds, blank, total",
    [
        (["Core"], "Exchange mark", "0.80–1.20", 6, 503),
        (["Wide"], "Exchange mark", "0.50–2.00", 158, 938),
        (["All listed"], "Exchange mark", "0.24–3.01", 257, 1081),
        (["Core"], "Quote midpoint", "0.80–1.20", 67, 503),
        (["Wide"], "Quote midpoint", "0.50–2.00", 258, 938),
        (["All listed"], "Quote midpoint", "0.24–3.01", 360, 1081),
        (["0.5", "2.0"], "Exchange mark", "0.50–2.00", 158, 938),
    ],
)
def test_surface_blank_counts_match_the_dashboard(range_args, source, bounds, blank, total):
    result = _run("--range", *range_args, "--source", source)

    assert result.returncode == 0, result.stderr
    header = re.search(r"Surface cells by expiry, (.+), K / F (\S+) · (\d+) of (\d+)", result.stdout)
    assert header.groups() == (source, bounds, str(blank), str(total))


@pytest.mark.parametrize("range_args", [["1.2", "0.8"], ["Extended"], ["0", "1"]])
def test_invalid_range_exits_with_a_usage_message(range_args):
    result = _run("--range", *range_args)

    assert result.returncode == 2
    assert "Traceback" not in result.stderr
    assert "--range takes one of Core, Wide, All listed or LOW HIGH" in result.stderr


def test_otm_contracts_split_at_each_expiry_forward():
    import importlib.util

    spec = importlib.util.spec_from_file_location("snapshot_coverage", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    from options_analytics import deribit

    chain = deribit.parse_deribit_snapshot(
        deribit.load_deribit_snapshot(SCRIPT.parents[1] / "data/deribit_btc_options_snapshot.json")
    )
    otm = module.otm_contracts(chain)

    puts = otm[otm["flag"] == "put"]
    calls = otm[otm["flag"] == "call"]
    assert (puts["strike"] < puts["forward_price"]).all()
    assert (calls["strike"] >= calls["forward_price"]).all()
    # A strike between spot and its expiry's forward is a put.
    between = (chain["strike"] > chain["index_price"]) & (chain["strike"] < chain["forward_price"])
    assert between.any()
    assert set(chain.loc[between].index) & set(otm.index) == set(
        chain.loc[between & (chain["flag"] == "put")].index
    )
