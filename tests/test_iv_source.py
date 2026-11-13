from pathlib import Path

import numpy as np
import pytest

from options_analytics import deribit
from options_analytics.chain import DAYS_PER_YEAR
from options_analytics.iv_source import (
    build_iv_source_surface,
    contract_iv,
    select_otm_iv,
)
from options_analytics.solver import bs_price


SNAPSHOT_PATH = Path(__file__).resolve().parents[1] / "data/deribit_btc_options_snapshot.json"


@pytest.fixture(scope="module")
def chain():
    return deribit.parse_deribit_snapshot(deribit.load_deribit_snapshot(SNAPSHOT_PATH))


def _reprice(row, sigma):
    # Deribit inverse convention: R = ln(F / X) / T with the index X as spot.
    rate = np.log(row.underlying_price / row.index_price) / row.tau
    return bs_price(row.index_price, row.strike, row.tau, rate, sigma, row.flag)


def test_quote_midpoint_iv_prices_back_to_the_midpoint_within_one_cent(chain):
    iv = contract_iv(chain, "Quote midpoint")

    assert iv.index.equals(chain.index)
    solved = chain[np.isfinite(iv)]
    # The 2026-10-15 snapshot: 900 two-sided midpoints, 882 solve (research);
    # 148 of those, all in the money, have a bid that does not solve.
    assert len(solved) == 734
    residuals = [
        abs(_reprice(row, sigma) - row.mid_price)
        for row, sigma in zip(solved.itertuples(), iv[np.isfinite(iv)])
    ]
    assert max(residuals) <= 0.01


def test_unsolved_or_unquoted_midpoints_count_as_missing(chain):
    iv = contract_iv(chain, "Quote midpoint")

    no_quote = chain["quote_source"] != "mid"
    assert iv[no_quote].isna().all()
    assert np.isfinite(chain["mid_price"]).sum() - np.isfinite(iv).sum() == 18 + 148


def test_quote_midpoint_iv_needs_both_bid_and_ask_iv(chain):
    from options_analytics.iv_source import solve_bid_ask_iv

    iv = contract_iv(chain, "Quote midpoint")
    bid_ask = solve_bid_ask_iv(chain)
    used = np.isfinite(iv)
    assert np.isfinite(bid_ask.loc[used, "bid"]).all()
    assert np.isfinite(bid_ask.loc[used, "ask"]).all()
    # The 0.7-day 83,500 Put bids below intrinsic: its midpoint still solves
    # on its own, but it is not used. The strike is above the forward, so
    # the line takes the Call anyway.
    put = chain[
        (chain["symbol"] == "BTC-16OCT26-83500-P")
    ].index[0]
    assert np.isnan(bid_ask.loc[put, "bid"]) and np.isnan(iv[put])
    result = build_iv_source_surface(chain, "Quote midpoint")
    row = chain.loc[put]
    assert result.source_grid[_cell(result, row)] == "call"


def test_every_quote_midpoint_line_point_has_a_band(chain):
    result = build_iv_source_surface(chain, "Quote midpoint")
    line = np.isfinite(result.iv_surface)
    assert np.isfinite(result.band_low[line]).all()
    assert np.isfinite(result.band_high[line]).all()


def _cell(result, row):
    return result.expiries.index(row.tau), result.strikes.index(row.strike)


def _contract(chain, flag, moneyness_test):
    spot = chain["index_price"].iloc[0]
    candidates = chain[
        (chain["flag"] == flag)
        & np.isfinite(chain["mark_iv"])
        & moneyness_test(chain["strike"] / spot)
    ]
    return candidates.iloc[len(candidates) // 2]


@pytest.mark.parametrize("iv_source", ["Exchange mark", "Quote midpoint"])
def test_both_sources_follow_the_otm_iv_rule(chain, iv_source):
    result = build_iv_source_surface(chain, iv_source)
    iv = contract_iv(chain, iv_source)
    keyed = {
        (row.flag, row.tau, row.strike): value
        for row, value in zip(chain.itertuples(), iv)
    }
    spot = chain["index_price"].iloc[0]
    assert result.spot_price == spot
    assert result.iv_source == iv_source
    checked = {"put": 0, "call": 0, "missing": 0}
    for i, tau in enumerate(result.expiries):
        forward = result.forward_prices[i]
        for j, strike in enumerate(result.strikes):
            flag = "put" if strike < forward else "call"
            value = keyed.get((flag, tau, strike), np.nan)
            if np.isfinite(value):
                assert result.source_grid[i, j] == flag
                assert result.iv_surface[i, j] == pytest.approx(value)
                checked[flag] += 1
            else:
                assert result.source_grid[i, j] == "missing"
                assert np.isnan(result.iv_surface[i, j])
                checked["missing"] += 1
    assert min(checked.values()) > 0


def test_exchange_mark_surface_uses_mark_iv_as_reported(chain):
    put = _contract(chain, "put", lambda m: m < 0.9)
    result = build_iv_source_surface(chain, "Exchange mark")
    i, j = _cell(result, put)
    assert result.iv_surface[i, j] == put.mark_iv
    assert result.source_grid[i, j] == "put"


def test_unusable_selected_source_iv_is_missing_and_never_filled_from_the_other(chain):
    midpoint = contract_iv(chain, "Quote midpoint")
    both_solve = chain.assign(mid_iv=midpoint).groupby(["tau", "strike"]).filter(
        lambda group: len(group) == 2 and np.isfinite(group["mid_iv"]).all()
    )
    target = both_solve.iloc[0]
    damaged = chain.copy()
    same_cell = (damaged["tau"] == target.tau) & (damaged["strike"] == target.strike)
    damaged.loc[same_cell, "mark_iv"] = [np.nan, -0.1]

    result = build_iv_source_surface(damaged, "Exchange mark")
    i, j = _cell(result, target)
    assert np.isnan(result.iv_surface[i, j])
    assert result.source_grid[i, j] == "missing"


def _side_iv(row, price):
    from options_analytics.solver import solve_iv

    rate = np.log(row.underlying_price / row.index_price) / row.tau
    return solve_iv(price, row.index_price, row.strike, row.tau, rate, row.flag)


def _two_sided_pair(chain, moneyness_test):
    spot = chain["index_price"].iloc[0]
    quoted = chain[
        (chain["quote_source"] == "mid") & moneyness_test(chain["strike"] / spot)
    ]
    for _, group in quoted.groupby(["tau", "strike"]):
        if len(group) == 2:
            call = group[group["flag"] == "call"].iloc[0]
            put = group[group["flag"] == "put"].iloc[0]
            try:
                sides = [_side_iv(row, row[p]) for row in (call, put)
                         for p in ("bid_price", "ask_price")]
            except ValueError:
                continue
            return call, put, sides
    raise AssertionError("no two-sided pair solved")


@pytest.mark.parametrize("iv_source", ["Exchange mark", "Quote midpoint"])
def test_call_band_uses_the_call_bid_and_ask(chain, iv_source):
    call, put, (call_bid, call_ask, _, _) = _two_sided_pair(chain, lambda m: m > 1.1)
    result = build_iv_source_surface(chain, iv_source)
    i, j = _cell(result, call)
    assert result.source_grid[i, j] == "call"
    assert result.band_low[i, j] == pytest.approx(call_bid, abs=1e-4)
    assert result.band_high[i, j] == pytest.approx(call_ask, abs=1e-4)


def test_wing_band_uses_the_line_side_bid_and_ask(chain):
    call, put, (_, _, put_bid, put_ask) = _two_sided_pair(chain, lambda m: m < 0.95)
    result = build_iv_source_surface(chain, "Exchange mark")
    i, j = _cell(result, put)
    assert result.source_grid[i, j] == "put"
    assert result.band_low[i, j] == pytest.approx(put_bid, abs=1e-4)
    assert result.band_high[i, j] == pytest.approx(put_ask, abs=1e-4)


def test_band_is_missing_where_the_line_side_has_no_quote(chain):
    call, put, _ = _two_sided_pair(chain, lambda m: m > 1.1)
    damaged = chain.copy()
    damaged.loc[damaged["symbol"] == call.symbol, "bid_price"] = np.nan
    result = build_iv_source_surface(damaged, "Exchange mark")
    i, j = _cell(result, call)
    assert result.source_grid[i, j] == "call"
    assert np.isnan(result.band_low[i, j])
    assert np.isfinite(result.band_high[i, j])


@pytest.fixture(scope="module")
def midpoint_frame(chain):
    from options_analytics.iv_source import iv_source_long_frame

    result = build_iv_source_surface(chain, "Quote midpoint")
    dates = chain.drop_duplicates("tau").set_index("tau")["expiry_dt"]
    return result, iv_source_long_frame(
        result, expiry_datetimes=dates.reindex(result.expiries).tolist()
    )


def test_each_expiry_carries_its_forward_and_moneyness_is_strike_over_it(
    midpoint_frame,
):
    result, frame = midpoint_frame
    assert len(result.forward_prices) == len(result.expiries)
    # The frozen snapshot: the forward runs from 1.0006 x spot at 0.7 days to
    # 1.0507 x spot at 343.7 days.
    ratio = np.asarray(result.forward_prices) / result.spot_price
    assert ratio[0] == pytest.approx(1.0006, abs=5e-5)
    assert ratio[-1] == pytest.approx(1.0507, abs=5e-5)
    expected = np.repeat(result.forward_prices, len(result.strikes))
    np.testing.assert_array_equal(frame["forward_price"], expected)
    np.testing.assert_allclose(frame["moneyness"], frame["strike"] / expected)
    assert (frame["spot_price"] == result.spot_price).all()


def test_all_listed_spans_the_listed_contracts_k_over_f(chain, midpoint_frame):
    from options_analytics.surface_transforms import resolve_moneyness_range

    _, frame = midpoint_frame
    listed = set(zip(chain["tau"], chain["strike"]))
    assert frame["listed"].tolist() == [
        (tau, strike) in listed for tau, strike in zip(frame["tau"], frame["strike"])
    ]
    # Listed contracts span K/F 0.2405-3.0063; the unlisted corners of the
    # expiry x strike grid reach 0.2315-3.0384.
    low, high = resolve_moneyness_range("All listed", frame)
    assert low == pytest.approx(0.2405, abs=5e-5)
    assert high == pytest.approx(3.0063, abs=5e-5)


def test_long_frame_carries_line_band_and_source(midpoint_frame):
    result, frame = midpoint_frame
    np.testing.assert_array_equal(frame["iv"], result.iv_surface.reshape(-1))
    np.testing.assert_array_equal(frame["band_low"], result.band_low.reshape(-1))
    np.testing.assert_array_equal(frame["band_high"], result.band_high.reshape(-1))
    np.testing.assert_array_equal(frame["source"], result.source_grid.reshape(-1))
    assert set(frame["iv_source"]) == {"Quote midpoint"}


def test_smile_draws_a_labelled_display_band_and_names_the_source(midpoint_frame):
    from options_analytics.visualization import make_smile_figure

    result, frame = midpoint_frame
    tau = result.expiries[-1]
    figure = make_smile_figure(frame, selected_expiries=[tau], iv_source="Quote midpoint")
    lines = [trace for trace in figure.data if trace.mode == "lines+markers"]
    band, *bars = [trace for trace in figure.data if trace.mode != "lines+markers"]
    assert len(lines) == 1
    assert "Quote midpoint IV: %{y:.2%}" in lines[0].hovertemplate
    assert "display band" in lines[0].hovertemplate
    # The band names the option it belongs to, the same one as "IV from".
    assert "IV from: %{customdata[1]}" in lines[0].hovertemplate
    assert "bid–ask display band of %{customdata[1]}:" in lines[0].hovertemplate
    row = result.expiries.index(tau)
    order = np.argsort(result.strikes)
    moneyness = np.asarray(result.strikes)[order] / result.forward_prices[row]
    low, high = result.band_low[row, order], result.band_high[row, order]
    both = np.isfinite(low) & np.isfinite(high)
    expected = sorted(
        [(m, v) for m, v in zip(moneyness[both], high[both])]
        + [(m, v) for m, v in zip(moneyness[both], low[both])]
    )
    drawn = sorted(
        (x, y)
        for trace in [band, *bars]
        for x, y in zip(trace.x, trace.y)
        if x is not None
    )
    np.testing.assert_allclose(drawn, expected)
    assert all(trace.connectgaps is False for trace in figure.data)
    assert "display band" in band.name


@pytest.mark.parametrize("builder", ["make_iv_heatmap", "make_iv_surface_figure"])
def test_surface_hover_names_the_iv_source(midpoint_frame, builder):
    from options_analytics import visualization

    _, frame = midpoint_frame
    figure = getattr(visualization, builder)(frame, iv_source="Exchange mark")
    trace = figure.data[0]
    hover = trace.hovertemplate or " ".join(np.asarray(trace.text).reshape(-1)[:5])
    assert "Exchange mark IV:" in hover


def test_atm_hover_names_the_iv_source(midpoint_frame):
    from options_analytics.surface_transforms import atm_term_structure_frame
    from options_analytics.visualization import make_atm_term_structure_figure

    _, frame = midpoint_frame
    figure = make_atm_term_structure_figure(
        atm_term_structure_frame(frame), iv_source="Quote midpoint"
    )
    (line,) = [trace for trace in figure.data if trace.mode == "lines+markers"]
    assert "Quote midpoint IV: %{y:.2%}" in line.hovertemplate


@pytest.mark.parametrize("source", ["Exchange mark", "Quote midpoint"])
def test_a_shared_bid_ask_solve_gives_the_same_surface(chain, source):
    from options_analytics.iv_source import solve_bid_ask_iv

    shared = build_iv_source_surface(chain, source, bid_ask_iv=solve_bid_ask_iv(chain))
    own = build_iv_source_surface(chain, source)
    np.testing.assert_array_equal(shared.band_low, own.band_low)
    np.testing.assert_array_equal(shared.band_high, own.band_high)
    np.testing.assert_array_equal(shared.iv_surface, own.iv_surface)


def test_otm_iv_splits_at_the_forward_not_at_spot():
    # Spot 100, forward 103: 101 and 102 sit between them, so they are puts.
    strikes = [102.9, 103, 103.1, 101]
    call_iv = [[0.21, 0.22, 0.23, 0.24]]
    put_iv = [[0.31, 0.32, 0.33, 0.34]]

    otm, source_grid = select_otm_iv(call_iv, put_iv, strikes, [103.0])

    assert source_grid.tolist() == [["put", "call", "call", "put"]]
    np.testing.assert_allclose(otm[0], [0.31, 0.22, 0.23, 0.34])


def test_otm_iv_missing_side_stays_blank_even_when_the_other_side_has_iv():
    strikes = [95, 100, 105, 110]
    # The only IV at 95 is a Call and at 105 a Put: both in the money.
    call_iv = [[0.20, np.nan, np.nan, np.nan]]
    put_iv = [[np.nan, 0.30, 0.40, np.nan]]

    otm, source_grid = select_otm_iv(call_iv, put_iv, strikes, [102.0])

    assert source_grid.tolist() == [["missing", "put", "missing", "missing"]]
    np.testing.assert_allclose(otm[0], [np.nan, 0.30, np.nan, np.nan])


def test_otm_iv_row_without_a_forward_is_all_missing():
    call_iv = [[0.2, 0.2], [0.2, 0.2]]
    put_iv = [[0.3, 0.3], [0.3, 0.3]]

    otm, source_grid = select_otm_iv(call_iv, put_iv, [95, 105], [100.0, np.nan])

    assert source_grid.tolist() == [["put", "call"], ["missing", "missing"]]
    assert np.isnan(otm[1]).all()


def test_quote_midpoint_otm_side_follows_each_expiry_forward(chain):
    result = build_iv_source_surface(chain, "Quote midpoint")
    strikes = np.asarray(result.strikes)
    for i, forward in enumerate(result.forward_prices):
        below = set(result.source_grid[i, strikes < forward])
        above = set(result.source_grid[i, strikes >= forward])
        assert below <= {"put", "missing"}
        assert above <= {"call", "missing"}



@pytest.mark.parametrize(
    ("source", "short_iv", "long_iv"),
    [("Exchange mark", 0.35087, 0.39674), ("Quote midpoint", 0.35112, 0.39678)],
)
def test_atm_iv_on_the_frozen_snapshot(chain, source, short_iv, long_iv):
    from options_analytics.iv_source import iv_source_long_frame
    from options_analytics.surface_transforms import atm_term_structure_frame

    atm = atm_term_structure_frame(
        iv_source_long_frame(build_iv_source_surface(chain, source))
    )
    days = atm["tau"] * DAYS_PER_YEAR
    short = atm.loc[np.isclose(days, 0.70, atol=0.01)].iloc[0]
    long = atm.loc[np.isclose(days, 343.7, atol=0.05)].iloc[0]

    assert short[["lower_strike", "upper_strike"]].tolist() == [82_000, 82_500]
    assert short["iv"] == pytest.approx(short_iv, abs=1e-4)
    assert long[["lower_strike", "upper_strike"]].tolist() == [86_000, 88_000]
    assert long["iv"] == pytest.approx(long_iv, abs=1e-4)
    assert (atm["status"] == "interpolated").all()
