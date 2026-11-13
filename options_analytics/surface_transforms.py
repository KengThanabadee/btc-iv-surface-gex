import numpy as np
import pandas as pd
from scipy.interpolate import LinearNDInterpolator
from scipy.spatial import QhullError


# Moneyness ranges by name, with (low, high) K/F bounds; All listed has none
# and spans the snapshot's lowest to highest listed K/F.
ALL_LISTED = "All listed"
MONEYNESS_RANGES = {
    "Core": (0.8, 1.2),
    "Wide": (0.5, 2.0),
    ALL_LISTED: None,
}
DEFAULT_MONEYNESS_RANGE = "Wide"
# Strike–time scale of the 2D fill: 1 year of tau counts as 8 moneyness units,
# for every range and snapshot. It was calibrated on K/S, where leave-one-out
# refill error on the frozen snapshot stops improving from 8 upward, and is
# kept on K/F without re-validation. At 8, moneyness 0.01 apart is as close as
# expiries about half a day apart, so gaps borrow from their own expiry first.
STRIKE_TIME_SCALE = 8.0
# IV chart view choices; the dashboard and saved analyses share them.
HEATMAP_VALUES = ("Interpolated", "Observed")
# Heatmap values a saved analysis stored under an earlier name.
LEGACY_HEATMAP_VALUES = {"Surface": "Interpolated"}
SURFACE_VIEWS = ("Heatmap", "3D")

_LONG_FRAME_COLUMNS = {"tau", "strike", "iv", "forward_price", "moneyness"}
_ATM_INPUT_COLUMNS = {"tau", "strike", "iv", "forward_price"}
_ATM_OUTPUT_COLUMNS = (
    "forward_price", "lower_strike", "upper_strike", "lower_iv", "upper_iv",
    "bracket_width", "iv", "status",
)
# A strike counts as at the forward when |ln(K / F)| is within this, so float
# noise in a forward that equals a strike does not force interpolation.
_ATM_TOLERANCE = 1e-12
_SURFACE_VALUE_TYPES = {
    "observed": "Observed",
    "missing": "Missing",
}


def _require_columns(frame: pd.DataFrame, required: set[str], name: str) -> None:
    if not isinstance(frame, pd.DataFrame):
        raise TypeError(f"{name} must be a pandas DataFrame")

    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"{name} is missing required columns: {missing}")


def _normalize_expiry_datetimes(
    expiry_datetimes, expiry_count: int
) -> pd.Series | None:
    if expiry_datetimes is None:
        return None

    try:
        values = list(expiry_datetimes)
    except TypeError as exc:
        raise ValueError(
            "expiry_datetimes must contain len(expiries) values"
        ) from exc
    if len(values) != expiry_count:
        raise ValueError("expiry_datetimes must contain len(expiries) values")

    try:
        normalized = pd.to_datetime(
            values, utc=True, errors="raise", format="mixed"
        )
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(
            "expiry_datetimes must contain valid datetime values"
        ) from exc
    return pd.Series(normalized, dtype="datetime64[ns, UTC]")


def surface_to_long_frame(
    iv_surface, expiries, strikes, spot_price, expiry_datetimes=None,
    source_grid=None, *, forward_prices,
) -> pd.DataFrame:
    """Convert an expiry-by-strike IV grid to chart-ready long-form data.

    ``forward_prices`` holds one forward per expiry, aligned with
    ``expiries``; ``moneyness`` is ``strike / forward_price``. An expiry whose
    forward is ``NaN`` stays in the frame with ``forward_price`` and
    ``moneyness`` ``NaN``. ``spot_price`` is kept as its own column.

    Optional source_grid labels must align with iv_surface and are preserved
    unchanged in a source column, including labels for missing IV cells.
    """
    try:
        surface = np.asarray(iv_surface, dtype=float)
        expiry_values = np.asarray(list(expiries), dtype=float)
        strike_values = np.asarray(list(strikes), dtype=float)
        spot_value = float(spot_price)
        forward_values = np.asarray(list(forward_prices), dtype=float)
    except (TypeError, ValueError) as exc:
        raise ValueError("surface inputs must be numeric") from exc

    expected_shape = (len(expiry_values), len(strike_values))
    if surface.ndim != 2 or surface.shape != expected_shape:
        raise ValueError(
            "iv_surface shape must equal (len(expiries), len(strikes))"
        )
    if not np.isfinite(spot_value) or spot_value <= 0:
        raise ValueError("spot_price must be finite and positive")
    if forward_values.shape != expiry_values.shape:
        raise ValueError("forward_prices must contain one value per expiry")
    given = ~np.isnan(forward_values)
    if not np.isfinite(forward_values[given]).all() or (forward_values[given] <= 0).any():
        raise ValueError("forward_prices must be finite and positive, or NaN")

    expiry_datetime_values = _normalize_expiry_datetimes(
        expiry_datetimes, len(expiry_values)
    )
    tau = np.repeat(expiry_values, len(strike_values))
    strike = np.tile(strike_values, len(expiry_values))
    forward = np.repeat(forward_values, len(strike_values))
    data = {"tau": tau}
    if expiry_datetime_values is not None:
        data["expiry_datetime"] = expiry_datetime_values.repeat(
            len(strike_values)
        ).reset_index(drop=True)
    data.update(
        {
            "strike": strike,
            "iv": surface.reshape(-1),
            "spot_price": spot_value,
            "forward_price": forward,
            "moneyness": strike / forward,
        }
    )
    if source_grid is not None:
        sources = np.asarray(source_grid, dtype=object)
        if sources.shape != surface.shape:
            raise ValueError("source_grid shape must equal iv_surface shape")
        data["source"] = sources.reshape(-1)
    return pd.DataFrame(data)


def interpolate_surface_2d(long_frame: pd.DataFrame) -> pd.DataFrame:
    """Fill every missing cell of the frame by piecewise-linear total variance.

    One surface per snapshot and IV source: every original finite IV
    (observed_iv when present) supports the fill, whatever range is viewed;
    ``moneyness_range_slice`` then picks a range. Interpolate w = IV**2 * tau
    on (K/F, tau * STRIKE_TIME_SCALE), then recover IV = sqrt(w/tau).

    Rows of an expiry with no forward (``forward_price`` NaN) have no
    position: they neither support nor receive a fill and keep their
    observed IV.

    Observations, quote provenance, metadata, row order and index are preserved.
    Outside the observed convex hull, or without non-collinear 2D support,
    missing cells remain NaN. This operation creates no additional grid cells.
    """
    _require_columns(long_frame, _LONG_FRAME_COLUMNS, "long_frame")
    placed = long_frame["forward_price"].notna().to_numpy()
    coordinates = long_frame[["moneyness", "tau"]].to_numpy(dtype=float)[placed]
    if not np.isfinite(coordinates).all() or (coordinates <= 0).any():
        raise ValueError("moneyness and tau must be finite and positive")
    if long_frame[placed].duplicated(["tau", "moneyness"]).any():
        raise ValueError("long_frame must have unique tau and moneyness cells")

    frame = long_frame.copy()
    original_index = frame.index
    frame = frame.reset_index(drop=True)
    observed_column = "observed_iv" if "observed_iv" in frame else "iv"
    observed = frame[observed_column].to_numpy(dtype=float)
    finite = np.isfinite(observed)
    if (observed[finite] < 0).any():
        raise ValueError("observed IV must be non-negative")
    observed = np.where(finite, observed, np.nan)
    frame["observed_iv"] = observed
    frame["iv"] = observed
    frame["surface_value_type"] = np.where(
        finite, _SURFACE_VALUE_TYPES["observed"], _SURFACE_VALUE_TYPES["missing"]
    )
    frame["interpolation_method"] = pd.Series(None, index=frame.index, dtype=object)

    def finish():
        frame.index = original_index
        return frame

    placed_finite = finite & placed
    if placed_finite.sum() < 3 or not (placed & ~finite).any():
        return finish()

    points = frame[["moneyness", "tau"]].to_numpy(dtype=float)
    scaled = points * [1.0, STRIKE_TIME_SCALE]
    support = scaled[placed_finite]
    if np.linalg.matrix_rank(support - support[0]) < 2:
        return finish()
    total_variance = observed[placed_finite] ** 2 * points[placed_finite, 1]
    if not np.isfinite(total_variance).all():
        raise ValueError("observed total variance must be finite")
    try:
        interpolator = LinearNDInterpolator(support, total_variance)
    except QhullError:
        # Degenerate support cannot define a stable 2D triangulation.
        return finish()
    targets = np.flatnonzero(placed & ~finite)
    variance = interpolator(scaled[targets])
    supported = np.isfinite(variance) & (variance >= 0)
    targets = targets[supported]
    recovered = np.sqrt(variance[supported] / points[targets, 1])
    valid = np.isfinite(recovered)
    targets = targets[valid]
    frame.loc[targets, "iv"] = recovered[valid]
    frame.loc[targets, "surface_value_type"] = "Interpolated"
    frame.loc[targets, "interpolation_method"] = "2D linear total variance"
    return finish()


def moneyness_range_label(range_name: str) -> str:
    """The range's name with its fixed bounds, e.g. "Wide (0.5–2.0)"."""
    bounds = MONEYNESS_RANGES[range_name]
    if bounds is None:
        return range_name
    return f"{range_name} ({bounds[0]:.1f}–{bounds[1]:.1f})"


def resolve_moneyness_range(moneyness_range, frame: pd.DataFrame) -> tuple[float, float]:
    """The (low, high) K/F of a range name, or of a (low, high) pair.

    All listed spans the lowest to highest K/F of the listed cells, those
    the frame's ``listed`` column marks; without that column, of every cell.
    Cells without a forward have no K/F and are not counted.
    """
    if isinstance(moneyness_range, str):
        if moneyness_range not in MONEYNESS_RANGES:
            raise ValueError(f"Unknown moneyness range: {moneyness_range!r}")
        moneyness_range = MONEYNESS_RANGES[moneyness_range]
    if moneyness_range is None:
        _require_columns(frame, {"moneyness"}, "frame")
        moneyness = frame["moneyness"]
        if "listed" in frame.columns:
            moneyness = moneyness[frame["listed"].astype(bool)]
        return float(moneyness.min()), float(moneyness.max())
    low, high = moneyness_range
    return float(low), float(high)


def moneyness_range_surface(
    long_frame: pd.DataFrame, moneyness_range
) -> tuple[pd.DataFrame, tuple[float, float]]:
    """The surface filled from every observation, sliced to a range.

    ``moneyness_range`` is a range name or a (low, high) pair; the resolved
    bounds are returned with the slice.
    """
    surface = interpolate_surface_2d(long_frame)
    bounds = resolve_moneyness_range(moneyness_range, surface)
    return moneyness_range_slice(surface, *bounds), bounds


def moneyness_range_slice(
    surface_frame: pd.DataFrame, min_moneyness: float, max_moneyness: float
) -> pd.DataFrame:
    """Keep the cells whose K/F lies inside the inclusive bounds, unchanged.

    Cells without a forward have no K/F and are left out.
    """
    _require_columns(surface_frame, {"moneyness"}, "surface_frame")
    try:
        lower, upper = float(min_moneyness), float(max_moneyness)
    except (TypeError, ValueError) as exc:
        raise ValueError("moneyness bounds must be finite with min < max") from exc
    if not np.isfinite([lower, upper]).all() or lower >= upper:
        raise ValueError("moneyness bounds must be finite with min < max")
    return surface_frame[surface_frame.moneyness.between(lower, upper)].copy()


def observed_surface_frame(surface_frame: pd.DataFrame) -> pd.DataFrame:
    """Return a surface frame showing only observed IV, without interpolation.

    ``iv`` becomes ``observed_iv`` and each cell is Observed or Missing; every
    other column is kept. The input frame is not changed.
    """
    _require_columns(surface_frame, {"observed_iv"}, "surface_frame")
    frame = surface_frame.copy()
    frame["iv"] = frame["observed_iv"]
    frame["surface_value_type"] = np.where(
        np.isfinite(frame["observed_iv"]),
        _SURFACE_VALUE_TYPES["observed"],
        _SURFACE_VALUE_TYPES["missing"],
    )
    return frame


def atm_term_structure_frame(long_frame: pd.DataFrame) -> pd.DataFrame:
    """ATM IV of each expiry: the IV at the forward, ``K = F``.

    Per expiry, total variance ``iv**2 * tau`` is interpolated linearly in
    ``ln(K / F)`` to ``ln(K / F) = 0`` between the nearest finite OTM IV
    strike strictly below the forward and the nearest at or above it, then
    converted back to IV. A strike at the forward gives its IV directly.
    Without a finite strike on both sides the IV is missing; nothing is
    extrapolated.

    ``status`` is ``interpolated``, ``at_strike`` (both bracketing columns
    are that strike, ``bracket_width`` 0), ``missing_side`` (only the side
    that exists is filled) or ``no_forward`` (only ``tau`` and
    ``expiry_datetime`` are filled). ``bracket_width`` is
    ``ln(upper_strike / lower_strike)``. When the frame has
    band_low/band_high, each edge is interpolated at the same two strikes
    and is missing when either strike lacks it.
    """
    _require_columns(long_frame, _ATM_INPUT_COLUMNS, "long_frame")
    band_columns = [
        column for column in ("band_low", "band_high")
        if column in long_frame.columns
    ]
    has_expiry_metadata = "expiry_datetime" in long_frame.columns
    rows = []
    for tau, expiry_frame in long_frame.groupby("tau", sort=True, dropna=False):
        row = {"tau": tau}
        if has_expiry_metadata:
            row["expiry_datetime"] = expiry_frame["expiry_datetime"].iloc[0]
        row.update(_atm_at_forward(float(tau), expiry_frame, band_columns))
        rows.append(row)

    columns = ["tau"]
    if has_expiry_metadata:
        columns.append("expiry_datetime")
    columns.extend([*_ATM_OUTPUT_COLUMNS, *band_columns])
    return pd.DataFrame(rows, columns=columns)


def _atm_at_forward(tau, expiry_frame, band_columns) -> dict:
    empty = {
        column: np.nan
        for column in (*_ATM_OUTPUT_COLUMNS, *band_columns)
        if column != "status"
    }
    forwards = expiry_frame["forward_price"].to_numpy(dtype=float)
    forwards = forwards[np.isfinite(forwards)]
    if not len(forwards):
        return {**empty, "status": "no_forward"}

    forward = float(forwards[0])
    strikes = expiry_frame["strike"].to_numpy(dtype=float)
    iv = expiry_frame["iv"].to_numpy(dtype=float)
    finite = np.isfinite(iv) & np.isfinite(strikes) & (strikes > 0)
    log_moneyness = np.full(len(strikes), np.nan)
    log_moneyness[finite] = np.log(strikes[finite] / forward)
    at_forward = finite & (np.abs(log_moneyness) <= _ATM_TOLERANCE)
    below = finite & ~at_forward & (log_moneyness < 0)
    # An at-forward strike returns below, so `above` holds only strikes over F.
    above = finite & ~below
    result = {**empty, "forward_price": forward}

    if at_forward.any():
        index = int(np.flatnonzero(at_forward)[0])
        return {
            **result,
            "lower_strike": strikes[index],
            "upper_strike": strikes[index],
            "lower_iv": iv[index],
            "upper_iv": iv[index],
            "bracket_width": 0.0,
            "iv": iv[index],
            **{
                column: float(expiry_frame[column].iloc[index])
                for column in band_columns
            },
            "status": "at_strike",
        }

    lower = (
        int(np.flatnonzero(below)[np.argmax(strikes[below])]) if below.any() else None
    )
    upper = (
        int(np.flatnonzero(above)[np.argmin(strikes[above])]) if above.any() else None
    )
    for side, index in (("lower", lower), ("upper", upper)):
        if index is not None:
            result[f"{side}_strike"] = strikes[index]
            result[f"{side}_iv"] = iv[index]
    if lower is None or upper is None:
        return {**result, "status": "missing_side"}

    # Weight on the upper strike for ln(K / F) = 0.
    weight = -log_moneyness[lower] / (log_moneyness[upper] - log_moneyness[lower])

    def at_forward_iv(values):
        variance = values * values * tau
        total = variance[lower] + (variance[upper] - variance[lower]) * weight
        return float(np.sqrt(total / tau))

    return {
        **result,
        "bracket_width": float(np.log(strikes[upper] / strikes[lower])),
        "iv": at_forward_iv(iv),
        **{
            column: at_forward_iv(expiry_frame[column].to_numpy(dtype=float))
            for column in band_columns
        },
        "status": "interpolated",
    }
