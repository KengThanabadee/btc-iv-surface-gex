"""Per-contract IV for the dashboard's IV source selector.

Exchange mark IV is Deribit's reported ``mark_iv``. Quote midpoint IV is this
repository's solver on the bid/ask midpoint, used only where the bid and ask
also solve, and priced with Deribit's inverse
convention: the index ``X`` is spot and each contract's reported forward ``F``
sets ``R = ln(F / X) / T``, so no rate is chosen.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from options_analytics.solver import bs_price, solve_iv
from options_analytics.surface_transforms import surface_to_long_frame


EXCHANGE_MARK = "Exchange mark"
QUOTE_MIDPOINT = "Quote midpoint"
IV_SOURCES = (EXCHANGE_MARK, QUOTE_MIDPOINT)
DEFAULT_IV_SOURCE = EXCHANGE_MARK


def observed_label(iv_source) -> str:
    """Name a source's own IV values on screen.

    Exchange mark values come from Deribit's fitted surface, not from quotes,
    so they are called Deribit mark; every other source's values are Observed.
    """
    return "Deribit mark" if iv_source == EXCHANGE_MARK else "Observed"
# A solved IV must reprice its USD premium within one cent, else it is missing.
REPRICE_TOLERANCE_USD = 0.01


def _numeric(chain: pd.DataFrame, column: str) -> np.ndarray:
    return pd.to_numeric(chain[column], errors="coerce").to_numpy(dtype=float)


def solve_contract_iv(chain: pd.DataFrame, price_column: str) -> pd.Series:
    """Solve each contract's USD premium in ``price_column`` at its forward rate.

    Unusable inputs, failed solves and solves that do not reprice within
    ``REPRICE_TOLERANCE_USD`` stay ``NaN``.
    """
    price = _numeric(chain, price_column)
    spot = _numeric(chain, "index_price")
    forward = _numeric(chain, "underlying_price")
    strike = _numeric(chain, "strike")
    tau = _numeric(chain, "tau")
    flags = chain["flag"].to_numpy()

    iv = np.full(len(chain), np.nan)
    for i in range(len(chain)):
        inputs = (price[i], spot[i], forward[i], strike[i], tau[i])
        if not all(np.isfinite(inputs)) or min(inputs) <= 0:
            continue
        if flags[i] not in ("call", "put"):
            continue
        rate = np.log(forward[i] / spot[i]) / tau[i]
        try:
            sigma = solve_iv(price[i], spot[i], strike[i], tau[i], rate, flags[i])
        except ValueError:
            continue
        repriced = bs_price(spot[i], strike[i], tau[i], rate, sigma, flags[i])
        if abs(repriced - price[i]) <= REPRICE_TOLERANCE_USD:
            iv[i] = sigma
    return pd.Series(iv, index=chain.index, name="iv")


def contract_iv(
    chain: pd.DataFrame, iv_source: str, bid_ask_iv: pd.DataFrame | None = None,
) -> pd.Series:
    """Return each contract's IV from one source; unusable values are ``NaN``.

    A Quote midpoint IV counts only when the contract's bid and ask both
    solve to IV too: a bid below intrinsic value has no IV, and a midpoint
    taken from it does not reflect a two-sided market. ``bid_ask_iv`` is
    ``solve_bid_ask_iv(chain)``; pass it to reuse a solve already made.
    """
    if iv_source == EXCHANGE_MARK:
        mark = _numeric(chain, "mark_iv")
        usable = np.isfinite(mark) & (mark > 0)
        return pd.Series(np.where(usable, mark, np.nan), index=chain.index, name="iv")
    if iv_source == QUOTE_MIDPOINT:
        if bid_ask_iv is None:
            bid_ask_iv = solve_bid_ask_iv(chain)
        bid_ask_iv = bid_ask_iv.reindex(chain.index)
        usable = (
            chain["quote_source"].eq("mid")
            & np.isfinite(bid_ask_iv["bid"])
            & np.isfinite(bid_ask_iv["ask"])
        )
        return solve_contract_iv(chain, "mid_price").where(usable)
    raise ValueError(f"iv_source must be one of {IV_SOURCES}, got {iv_source!r}")


def combine_call_put_iv(call_iv, put_iv, strikes, spot_price):
    """Apply the spot-based Combined IV rule to aligned Call and Put IV grids.

    Within 2% of spot the Call and Put IV are averaged, or the one present is
    used; outside it only the out-of-the-money side counts, so a strike whose
    OTM side has no IV stays missing. Returns the Combined IV grid and a same-shaped grid of source labels.
    """
    call_iv = np.asarray(call_iv, dtype=float)
    put_iv = np.asarray(put_iv, dtype=float)
    combined_iv = np.full(call_iv.shape, np.nan)
    source_grid = np.full(call_iv.shape, "missing", dtype=object)
    for i in range(call_iv.shape[0]):
        for j, strike in enumerate(strikes):
            call_value = call_iv[i, j]
            put_value = put_iv[i, j]
            call_finite = np.isfinite(call_value)
            put_finite = np.isfinite(put_value)
            moneyness = strike / spot_price

            if 0.98 <= moneyness <= 1.02:
                if call_finite and put_finite:
                    combined_iv[i, j] = (call_value + put_value) / 2
                    source_grid[i, j] = "near_atm_average"
                elif call_finite:
                    combined_iv[i, j] = call_value
                    source_grid[i, j] = "near_atm_call_only"
                elif put_finite:
                    combined_iv[i, j] = put_value
                    source_grid[i, j] = "near_atm_put_only"
            # The wings use only the out-of-the-money side: an in-the-money
            # quote is mostly intrinsic value, so its IV is spread noise.
            elif moneyness < 0.98:
                if put_finite:
                    combined_iv[i, j] = put_value
                    source_grid[i, j] = "put"
            elif call_finite:
                combined_iv[i, j] = call_value
                source_grid[i, j] = "call"

    return combined_iv, source_grid


@dataclass(frozen=True)
class IVSourceResult:
    """Combined IV for one source, as expiry rows by strike columns."""

    iv_source: str
    iv_surface: np.ndarray
    source_grid: np.ndarray
    call_iv_surface: np.ndarray
    put_iv_surface: np.ndarray
    band_low: np.ndarray
    band_high: np.ndarray
    spot_price: float
    expiries: list[float]
    strikes: list[float]
    # One forward per expiry, aligned with ``expiries``; NaN when none.
    forward_prices: list[float]
    # True where the snapshot lists a Call or a Put at that expiry and strike.
    listed: np.ndarray


# Call/Put weights of each Combined IV label; the band reuses the line's weights.
_LINE_WEIGHTS = {
    "call": (1.0, 0.0),
    "near_atm_call_only": (1.0, 0.0),
    "put": (0.0, 1.0),
    "near_atm_put_only": (0.0, 1.0),
    "near_atm_average": (0.5, 0.5),
}


def _blend_with_line_weights(source_grid, call_grid, put_grid):
    """Blend side grids cell by cell with the line's Call/Put weights.

    A side with nonzero weight but no value leaves the cell ``NaN``.
    """
    blended = np.full(call_grid.shape, np.nan)
    for (i, j), label in np.ndenumerate(source_grid):
        weights = _LINE_WEIGHTS.get(label)
        if weights is None:
            continue
        call_weight, put_weight = weights
        value = 0.0
        for weight, side in ((call_weight, call_grid), (put_weight, put_grid)):
            if weight:
                value += weight * side[i, j]
        blended[i, j] = value
    return blended


def _contract_grid(chain, values, flag, expiries, strikes):
    grid = np.full((len(expiries), len(strikes)), np.nan)
    rows = {tau: i for i, tau in enumerate(expiries)}
    columns = {strike: j for j, strike in enumerate(strikes)}
    side = chain["flag"].to_numpy() == flag
    for tau, strike, value in zip(
        chain["tau"].to_numpy()[side],
        chain["strike"].to_numpy()[side],
        np.asarray(values, dtype=float)[side],
    ):
        grid[rows[tau], columns[strike]] = value
    return grid


def _listed_grid(chain, expiries, strikes):
    listed = np.zeros((len(expiries), len(strikes)), dtype=bool)
    rows = {tau: i for i, tau in enumerate(expiries)}
    columns = {strike: j for j, strike in enumerate(strikes)}
    for tau, strike in zip(chain["tau"], chain["strike"]):
        listed[rows[tau], columns[strike]] = True
    return listed


def _chain_axes(chain):
    tau = _numeric(chain, "tau")
    strike = _numeric(chain, "strike")
    spot = _numeric(chain, "index_price")
    valid = (
        chain["flag"].isin(["call", "put"]).to_numpy()
        & np.isfinite(tau) & (tau > 0) & np.isfinite(strike) & (strike > 0)
    )
    if not valid.any():
        raise ValueError("chain has no valid Call or Put expiry/strike rows")
    usable_spot = spot[np.isfinite(spot) & (spot > 0)]
    if usable_spot.size == 0:
        raise ValueError("chain has no finite positive index_price")
    data = chain[valid]
    if data.duplicated(["flag", "tau", "strike"]).any():
        raise ValueError("chain contains duplicate rows for the same flag, tau, and strike")
    return (
        data,
        sorted(data["tau"].unique().tolist()),
        sorted(data["strike"].unique().tolist()),
        float(np.median(usable_spot)),
    )


def _expiry_forwards(data, expiries):
    """Each expiry's forward from the parsed chain, aligned with ``expiries``."""
    forwards = data.groupby("tau")["forward_price"].first()
    return [float(value) for value in forwards.reindex(expiries)]


def solve_bid_ask_iv(chain: pd.DataFrame) -> pd.DataFrame:
    """Solve every contract's bid and ask IV once, as ``bid``/``ask`` columns.

    The bid-ask display band does not depend on the IV source, so one solve
    serves both sources' surfaces.
    """
    return pd.DataFrame(
        {side: solve_contract_iv(chain, f"{side}_price") for side in ("bid", "ask")},
        index=chain.index,
    )


def build_iv_source_surface(
    chain: pd.DataFrame, iv_source: str, bid_ask_iv: pd.DataFrame | None = None,
) -> IVSourceResult:
    """Build the Combined IV surface from one IV source, never mixing sources.

    ``bid_ask_iv`` is ``solve_bid_ask_iv(chain)`` for the same chain; pass it
    to reuse one bid/ask solve across sources, or leave it out to solve here.
    """
    data, expiries, strikes, spot_price = _chain_axes(chain)
    if bid_ask_iv is None:
        bid_ask_iv = solve_bid_ask_iv(data)
    iv = contract_iv(data, iv_source, bid_ask_iv=bid_ask_iv)
    call_iv = _contract_grid(data, iv, "call", expiries, strikes)
    put_iv = _contract_grid(data, iv, "put", expiries, strikes)
    combined, source_grid = combine_call_put_iv(call_iv, put_iv, strikes, spot_price)
    # The bid-ask band is a display band from our solver in both modes.
    band = {}
    for side in ("bid", "ask"):
        side_iv = bid_ask_iv[side].reindex(data.index)
        band[side] = _blend_with_line_weights(
            source_grid,
            _contract_grid(data, side_iv, "call", expiries, strikes),
            _contract_grid(data, side_iv, "put", expiries, strikes),
        )
    return IVSourceResult(
        iv_source=iv_source,
        iv_surface=combined,
        source_grid=source_grid,
        call_iv_surface=call_iv,
        put_iv_surface=put_iv,
        band_low=band["bid"],
        band_high=band["ask"],
        spot_price=spot_price,
        expiries=expiries,
        strikes=strikes,
        forward_prices=_expiry_forwards(data, expiries),
        listed=_listed_grid(data, expiries, strikes),
    )


def iv_source_long_frame(result: IVSourceResult, expiry_datetimes=None) -> pd.DataFrame:
    """Chart-ready long frame with Combined IV, its source labels and the band.

    A ``listed`` column marks the cells where the snapshot lists a contract.
    """
    frame = surface_to_long_frame(
        result.iv_surface,
        result.expiries,
        result.strikes,
        result.spot_price,
        expiry_datetimes=expiry_datetimes,
        source_grid=result.source_grid,
        forward_prices=result.forward_prices,
    )
    frame["band_low"] = result.band_low.reshape(-1)
    frame["band_high"] = result.band_high.reshape(-1)
    frame["listed"] = result.listed.reshape(-1)
    frame["iv_source"] = result.iv_source
    return frame
