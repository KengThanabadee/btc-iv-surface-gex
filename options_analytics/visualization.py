from html import escape

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from options_analytics.chain import DAYS_PER_YEAR
from options_analytics.iv_source import observed_label
from options_analytics.positioning import GEX_MODES, strikes_in_range
from options_analytics.surface_transforms import MONEYNESS_RANGES


_LONG_FRAME_COLUMNS = {"tau", "strike", "iv", "forward_price", "moneyness"}
_ATM_FRAME_COLUMNS = {
    "tau",
    "forward_price",
    "lower_strike",
    "upper_strike",
    "lower_iv",
    "upper_iv",
    "bracket_width",
    "iv",
    "status",
}
# ATM IV status codes in reader words for hover.
_ATM_STATUS_LABELS = {
    "interpolated": "Interpolated at the forward",
    "at_strike": "Strike at the forward",
    "missing_side": "No finite IV on one side of the forward",
    "no_forward": "No forward",
}


MONEYNESS_AXIS_TITLE = "K / F (log scale)"
# K/F tick ladder for log moneyness axes. Reciprocal pairs (0.5 and 2,
# 0.8 and 1.25) sit at equal distances from 1, so each wing reads alike.
_MONEYNESS_TICKS = (
    (0.2, "0.2"), (0.25, "0.25"), (1 / 3, "0.33"), (0.5, "0.5"),
    (2 / 3, "0.67"), (0.8, "0.8"), (1.0, "1"), (1.25, "1.25"), (1.5, "1.5"),
    (2.0, "2"), (3.0, "3"), (4.0, "4"), (5.0, "5"),
)
# A narrow range such as Core, where the ladder alone leaves only 0.8 and 1,
# steps by 0.1 around 1 instead of 1.25, so Core's ends 0.8 and 1.2 are ticks.
_NARROW_MONEYNESS_TICKS = ((0.9, "0.9"), (1.1, "1.1"), (1.2, "1.2"))
_NARROW_LOG_SPAN = np.log(2.0)
# Moneyness axis of a figure with no K/F to show.
_EMPTY_MONEYNESS_RANGE = MONEYNESS_RANGES["Core"]


def _moneyness_ticks(lower, upper):
    """Ladder tick values and K/F labels that fall inside ``[lower, upper]``."""
    ladder = list(_MONEYNESS_TICKS)
    if np.log(upper / lower) < _NARROW_LOG_SPAN:
        ladder = sorted(
            [tick for tick in ladder if tick[0] != 1.25]
            + list(_NARROW_MONEYNESS_TICKS)
        )
    tolerance = 1e-9
    inside = [
        (value, label) for value, label in ladder
        if lower * (1 - tolerance) <= value <= upper * (1 + tolerance)
    ]
    return [value for value, _ in inside], [label for _, label in inside]


def _log_moneyness_axis(lower, upper):
    """Axis properties drawing K/F on a log axis with ladder ticks."""
    tickvals, ticktext = _moneyness_ticks(lower, upper)
    return {
        "type": "log",
        "title": {"text": MONEYNESS_AXIS_TITLE},
        "tickmode": "array",
        "tickvals": tickvals,
        "ticktext": ticktext,
    }


# Log half-width of a lone cell, which has no neighbour to size it.
_SINGLE_CELL_LOG_HALF_WIDTH = 0.05


def _log_cell_edges(moneyness):
    """Cell edges (one more than cells) around sorted K/F values on a log axis.

    Edges sit at log midpoints between neighbours; the end cells extend by
    half their neighbouring gap, so the edges reach past the lowest and
    highest K/F. Empty input gives no edges.
    """
    values = np.asarray(moneyness, dtype=float)
    if len(values) == 0:
        return values
    if len(values) == 1:
        half = np.exp(_SINGLE_CELL_LOG_HALF_WIDTH)
        return np.array([values[0] / half, values[0] * half])
    inner = np.sqrt(values[:-1] * values[1:])
    return np.concatenate([
        [values[0] / np.sqrt(values[1] / values[0])],
        inner,
        [values[-1] * np.sqrt(values[-1] / values[-2])],
    ])


def _row_edges(positions):
    """Edges (one more than rows) at midpoints, the end rows mirrored."""
    values = np.asarray(positions, dtype=float)
    if len(values) == 1:
        return np.array([values[0] * 0.5, values[0] * 1.5])
    inner = (values[:-1] + values[1:]) / 2
    return np.concatenate([
        [values[0] - (inner[0] - values[0])],
        inner,
        [values[-1] + (values[-1] - inner[-1])],
    ])


def _strike_grids(long_frame):
    """IV, strike and K/F grids (expiry rows by strike columns).

    Cells are placed by strike; each cell's K/F comes from its own row's
    forward. A cell the frame lacks has NaN IV and the K/F its strike has in
    that row. Rows of an expiry without a forward are left out.
    """
    frame = long_frame[np.isfinite(long_frame["forward_price"].to_numpy(dtype=float))]
    iv_grid = (
        frame.pivot(index="tau", columns="strike", values="iv")
        .sort_index(axis=0)
        .sort_index(axis=1)
    )
    moneyness_grid = (
        frame.pivot(index="tau", columns="strike", values="moneyness")
        .reindex(index=iv_grid.index, columns=iv_grid.columns)
    )
    strikes = iv_grid.columns.to_numpy(dtype=float)
    forwards = frame.groupby("tau")["forward_price"].first()
    forwards = forwards.reindex(iv_grid.index).to_numpy(dtype=float)
    moneyness_grid = moneyness_grid.fillna(
        pd.DataFrame(
            np.outer(1 / forwards, strikes),
            index=iv_grid.index, columns=iv_grid.columns,
        )
    )
    strike_grid = pd.DataFrame(
        np.tile(strikes, (len(iv_grid), 1)),
        index=iv_grid.index, columns=iv_grid.columns,
    )
    return frame, iv_grid, strike_grid, moneyness_grid


def _require_columns(frame: pd.DataFrame, required: set[str], name: str) -> None:
    if not isinstance(frame, pd.DataFrame):
        raise TypeError(f"{name} must be a pandas DataFrame")

    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"{name} is missing required columns: {missing}")


def is_sub_day(tau):
    """True where ``tau`` is under one day on the ACT/365 year."""
    return np.asarray(tau, dtype=float) < 1 / DAYS_PER_YEAR


def atm_status_label(status) -> str:
    """Reader words for one ATM IV status code."""
    return _ATM_STATUS_LABELS.get(status, str(status))


def expiry_label(tau, expiry_datetime=pd.NaT) -> str:
    """Label for one expiry: its UTC date, or ``tau=`` without metadata.

    A sub-day expiry (``tau`` under one day on ACT/365) carries ``<1d``.
    """
    if pd.isna(expiry_datetime):
        label = f"tau={tau:g}"
    else:
        timestamp = pd.Timestamp(expiry_datetime)
        if timestamp.tzinfo is None:
            timestamp = timestamp.tz_localize("UTC")
        else:
            timestamp = timestamp.tz_convert("UTC")
        label = timestamp.strftime("%Y-%m-%d")
    return f"{label} <1d" if is_sub_day(tau) else label


def _expiry_labels(frame: pd.DataFrame, taus) -> list[str]:
    labels = []
    has_metadata = "expiry_datetime" in frame.columns
    for tau in taus:
        expiry_datetime = pd.NaT
        if has_metadata:
            values = frame.loc[
                frame["tau"] == tau, "expiry_datetime"
            ].dropna()
            if not values.empty:
                expiry_datetime = values.iloc[0]
        labels.append(expiry_label(tau, expiry_datetime))
    return labels


def _spaced_tau_ticks(taus, minimum_spacing_fraction=0.08):
    values = np.asarray(taus, dtype=float)
    if len(values) <= 2:
        return values

    spacing = (values.max() - values.min()) * minimum_spacing_fraction
    visible = [0]
    for index in range(1, len(values)):
        if values[index] - values[visible[-1]] >= spacing:
            visible.append(index)
    if visible[-1] != len(values) - 1:
        visible.append(len(values) - 1)
    return values[visible]


def _maturity_hover(frame, taus):
    """Format source expiry, frozen maturity and, when the frame has it, the
    expiry's forward consistently across charts."""
    forwards = (
        frame.groupby("tau")["forward_price"].first()
        if "forward_price" in frame.columns else None
    )
    texts = []
    for tau, label in zip(taus, _expiry_labels(frame, taus)):
        text = (
            f"Expiry (UTC): {label if not label.startswith('tau=') else 'Unavailable'}<br>"
            f"Time to expiry: {float(tau) * DAYS_PER_YEAR:.2f} days"
        )
        if forwards is not None:
            forward = forwards.get(tau, np.nan)
            text += (
                f"<br>Forward: ${forward:,.2f}" if np.isfinite(forward)
                else "<br>Forward: Unavailable"
            )
        texts.append(text)
    return texts


def _format_strike(strike):
    """USD with thousands separators, keeping fractional strikes: '$83,500.5'."""
    if not np.isfinite(float(strike)):
        return "Unavailable"
    whole, _, fraction = np.format_float_positional(float(strike), trim="-").partition(".")
    return f"${int(whole):,}" + (f".{fraction}" if fraction else "")


# OTM IV source codes in reader words; other values (interpolation
# methods) already read as text and pass through.
SOURCE_LABELS = {
    "call": "Call",
    "put": "Put",
    "missing": "No IV",
}


def _source_label(source):
    """Plain-words label for an OTM IV source code."""
    return SOURCE_LABELS.get(source, source)


def _iv_label(iv_source=None):
    """Name the IV source in hover, e.g. 'Exchange mark IV'."""
    return "IV" if iv_source is None else f"{escape(str(iv_source))} IV"


def _surface_hover_text(
    maturity, moneyness, strike, iv, *,
    source_label=None, source=None, value_type=None, iv_label="IV",
):
    parts = [maturity, f"K / F: {moneyness:.4f}", f"Strike: {_format_strike(strike)}"]
    if source_label is not None:
        parts.append(f"{source_label}: {escape(str(_source_label(source)))}")
    if value_type is not None:
        parts.append(f"Surface value: {escape(str(value_type))}")
    parts.append(f"{iv_label}: {iv:.2%}")
    return "<br>".join(parts)


def _heatmap_customdata(
    long_frame, iv_grid, strike_grid, moneyness_grid, iv_source=None,
):
    """Per-cell hover fields: strike, [source], [value type], then K/F."""
    fields = [strike_grid.to_numpy(dtype=float)]
    strike_hover = "Strike: %{hovertext}<br>"
    source_hover = ""
    value_type_hover = ""

    has_source = (
        "source" in long_frame.columns or "interpolation_method" in long_frame.columns
    )
    has_value_type = "surface_value_type" in long_frame.columns
    if has_source:
        display_source = (
            long_frame["source"].copy()
            if "source" in long_frame.columns
            else pd.Series(
                f"{observed_label(iv_source)} IV", index=long_frame.index
            ).mask(
                long_frame["surface_value_type"].eq("Missing"), "missing"
            )
        )
        if has_value_type and "interpolation_method" in long_frame.columns:
            display_source = display_source.mask(
                long_frame["surface_value_type"].eq("Interpolated"),
                long_frame["interpolation_method"],
            )
        source_grid = long_frame.assign(source=display_source.map(_source_label)).pivot(
            index="tau", columns="strike", values="source"
        ).reindex(index=iv_grid.index, columns=iv_grid.columns)
        fields.append(source_grid.to_numpy())
    if has_value_type:
        value_type_grid = long_frame.assign(
            surface_value_type=long_frame["surface_value_type"].replace(
                "Observed", observed_label(iv_source)
            )
        ).pivot(
            index="tau", columns="strike", values="surface_value_type"
        ).reindex(index=iv_grid.index, columns=iv_grid.columns)
        fields.append(value_type_grid.to_numpy())
    fields.append(moneyness_grid.to_numpy(dtype=float))

    combined = np.empty(
        (*iv_grid.shape, len(fields)),
        dtype=object if len(fields) > 2 else float,
    )
    for index, values in enumerate(fields):
        combined[:, :, index] = values

    next_index = 1
    if has_source:
        source_label = "Value source" if has_value_type else "IV from"
        source_hover = f"{source_label}: %{{customdata[{next_index}]}}<br>"
        next_index += 1
    if has_value_type:
        value_type_hover = f"Surface value: %{{customdata[{next_index}]}}<br>"
    return combined, strike_hover, source_hover, value_type_hover


def make_iv_heatmap(
    long_frame: pd.DataFrame, *, equal_expiry_spacing: bool = False,
    iv_source=None, moneyness_range=None,
) -> go.Figure:
    """Create a moneyness-by-expiry heatmap without filling IV itself.

    Each expiry is its own trace, with cell edges at its own K/F, on one
    shared colour axis. ``moneyness_range`` (low, high) sets the K/F axis and
    its ticks; the axis reaches further only to show the end cells whole.
    Without it the axis follows the cells.
    """
    _require_columns(long_frame, _LONG_FRAME_COLUMNS, "long_frame")

    frame, iv_grid, strike_grid, moneyness_grid = _strike_grids(long_frame)
    customdata, strike_hover, source_hover, value_type_hover = (
        _heatmap_customdata(frame, iv_grid, strike_grid, moneyness_grid, iv_source)
    )
    moneyness_index = customdata.shape[2] - 1
    taus = iv_grid.index.to_numpy(dtype=float)
    expiry_labels = _expiry_labels(frame, iv_grid.index)
    maturity_text = _maturity_hover(frame, iv_grid.index)
    row_positions = np.arange(len(taus), dtype=float) if equal_expiry_spacing else taus
    row_edges = _row_edges(row_positions) if len(taus) else row_positions

    hovertemplate = (
        "%{text}<br>"
        f"K / F: %{{customdata[{moneyness_index}]:.4f}}<br>"
        + strike_hover
        + source_hover
        + value_type_hover
        + f"{_iv_label(iv_source)}: %{{z:.2%}}<extra></extra>"
    )
    traces = []
    lowest, highest = [], []
    for row, label in enumerate(expiry_labels):
        edges = _log_cell_edges(moneyness_grid.iloc[row].to_numpy(dtype=float))
        cells = moneyness_grid.iloc[row].to_numpy(dtype=float)
        shown = np.isfinite(cells)
        if moneyness_range is not None:
            shown &= (cells >= moneyness_range[0]) & (cells <= moneyness_range[1])
        if shown.any():
            # Only cells inside the range set the axis; blank cells beyond it
            # stay in the trace and fall outside the view.
            lowest.append(edges[:-1][shown].min())
            highest.append(edges[1:][shown].max())
        strikes = strike_grid.iloc[row].to_numpy(dtype=float)
        traces.append(go.Heatmap(
            x=edges,
            y=row_edges[row:row + 2],
            z=iv_grid.iloc[[row]].to_numpy(dtype=float),
            customdata=customdata[row:row + 1],
            text=np.full((1, len(strikes)), maturity_text[row], dtype=object),
            hovertext=np.asarray(
                [[_format_strike(strike) for strike in strikes]], dtype=object
            ),
            name=label,
            connectgaps=False,
            xgap=1,
            ygap=1,
            coloraxis="coloraxis",
            hovertemplate=hovertemplate,
        ))
    figure = go.Figure(data=traces)
    lower, upper = (
        (min(lowest), max(highest)) if lowest else _EMPTY_MONEYNESS_RANGE
    )
    ticks_over = (lower, upper) if moneyness_range is None else moneyness_range
    lower, upper = min(lower, ticks_over[0]), max(upper, ticks_over[1])
    figure.update_layout(
        xaxis={
            **_log_moneyness_axis(*ticks_over),
            "range": [np.log10(lower), np.log10(upper)],
        },
        coloraxis={
            "colorscale": "Viridis",
            "colorbar": {
                "title": {"text": "IV", "side": "top"},
                "tickformat": ".0%",
                "thickness": 14,
                "xpad": 8,
                "len": 0.9,
                "nticks": 10,
                "lenmode": "fraction",
            },
        },
        yaxis_title="Expiry (UTC)" if equal_expiry_spacing else "tau (years)",
        plot_bgcolor="rgba(128, 128, 128, 0.18)",
        height=430,
        margin={"l": 12, "r": 12, "t": 24, "b": 12},
    )
    figure.update_yaxes(
        tickmode="array", tickvals=row_positions, ticktext=expiry_labels,
    )
    return figure


def make_iv_surface_figure(
    long_frame: pd.DataFrame, *, compact_layout: bool = False, iv_source=None,
    moneyness_range=None,
) -> go.Figure:
    """Create a 3D IV surface from the same rectangular frame as the heatmap.

    ``moneyness_range`` (low, high) sets the K/F axis span and its ticks;
    without it the axis follows the grid.
    """
    _require_columns(long_frame, _LONG_FRAME_COLUMNS, "long_frame")

    long_frame, iv_grid, strike_grid, moneyness_grid = _strike_grids(long_frame)
    customdata, strike_hover, source_hover, value_type_hover = (
        _heatmap_customdata(long_frame, iv_grid, strike_grid, moneyness_grid, iv_source)
    )
    moneyness_matrix = moneyness_grid.to_numpy(dtype=float)
    visible_taus = _spaced_tau_ticks(
        iv_grid.index, minimum_spacing_fraction=0.30 if compact_layout else 0.18
    )
    maturity_text = _maturity_hover(long_frame, iv_grid.index)
    # Surface hover handles its native 2D text grid reliably. Keep customdata
    # for inspection, but avoid renderer-dependent compound-array indexing.
    hover_text = []
    for row_index, row in enumerate(customdata):
        text_row = []
        for column_index, cell in enumerate(row):
            values = cell
            field = 1
            source_label = None
            source = None
            if source_hover:
                source_label = "Value source" if value_type_hover else "IV from"
                source = values[field]
                field += 1
            text_row.append(_surface_hover_text(
                maturity_text[row_index], moneyness_matrix[row_index, column_index],
                values[0], iv_grid.iloc[row_index, column_index],
                source_label=source_label, source=source,
                value_type=values[field] if value_type_hover else None,
                iv_label=_iv_label(iv_source),
            ))
        hover_text.append(text_row)
    trace = go.Surface(
        x=moneyness_matrix,
        y=iv_grid.index.to_numpy(dtype=float),
        z=iv_grid.to_numpy(dtype=float),
        customdata=customdata,
        # Plotly's text validator stringifies nested Python lists row-by-row;
        # a 2D object array retains the per-cell shape through serialization.
        text=np.asarray(hover_text, dtype=object),
        hoverlabel={"align": "left"},
        connectgaps=False,
        colorscale="Viridis",
        colorbar={
            "title": {"text": "IV", "side": "top"},
            "tickformat": ".0%",
            "len": 0.8,
            "thickness": 18,
            "x": 0.92 if compact_layout else 0.94,
            "y": 0.52,
        },
        lighting={
            "ambient": 0.78,
            "diffuse": 0.88,
            "specular": 0.16,
            "roughness": 0.82,
            "fresnel": 0.08,
        },
        lightposition={"x": 80, "y": -120, "z": 180},
        opacity=0.98,
        name="Interpolated surface",
        showlegend=False,
        # Native surface text lookup is row/column aware; hovertemplate's generic
        # array lookup can invert these indices, including for the text token.
        hoverinfo="text",
    )
    figure = go.Figure(data=[trace])
    observed_column = (
        "observed_iv" if "observed_iv" in long_frame.columns else "iv"
    )
    observed_values = long_frame[observed_column].to_numpy(dtype=float)
    observed = long_frame.loc[np.isfinite(observed_values)].copy()
    if not observed.empty:
        original_observed_iv = observed[observed_column].to_numpy(dtype=float)
        finite_surface = iv_grid.to_numpy(dtype=float)
        finite_surface = finite_surface[np.isfinite(finite_surface)]
        surface_span = np.ptp(finite_surface) if finite_surface.size else 0.0
        marker_lift = max(float(surface_span) * 0.006, 0.0005)
        observed_customdata = observed[
            ["strike", observed_column]
        ].to_numpy(dtype=float)
        if "source" in observed.columns:
            observed_customdata = observed[
                ["strike", "source", observed_column]
            ].to_numpy(dtype=object)
        observed_text = [
            _surface_hover_text(
                maturity, row.moneyness, row.strike, iv,
                source_label=(
                    "Value source" if value_type_hover else "IV from"
                ) if source_hover else None,
                source=getattr(row, "source", f"{observed_label(iv_source)} IV"),
                value_type=observed_label(iv_source) if value_type_hover else None,
                iv_label=_iv_label(iv_source),
            )
            for maturity, row, iv in zip(
                _maturity_hover(observed, observed["tau"]),
                observed.itertuples(index=False), original_observed_iv,
            )
        ]
        figure.add_trace(
            go.Scatter3d(
                x=observed["moneyness"].to_numpy(dtype=float),
                y=observed["tau"].to_numpy(dtype=float),
                z=original_observed_iv + marker_lift,
                customdata=observed_customdata,
                text=observed_text,
                hoverlabel={"align": "left"},
                mode="markers",
                name=f"{observed_label(iv_source)} IV",
                marker={
                    "size": 3,
                    "color": "#F97316",
                    "opacity": 1,
                    "line": {
                        "color": "rgba(15, 23, 42, 0.85)",
                        "width": 0.4,
                    },
                },
                hoverinfo="text",
            )
        )
    axis_style = {
        "showbackground": False,
        "gridcolor": "rgba(148, 163, 184, 0.18)",
        "zeroline": False,
        "showspikes": False,
        # WebGL draws 3D axis text thinner than 2D axes; 13px keeps the
        # theme's grey tick colour readable on a light background.
        "tickfont": {"size": 13},
    }
    moneyness_axis = (
        (np.nanmin(moneyness_matrix), np.nanmax(moneyness_matrix))
        if moneyness_range is None else moneyness_range
    )
    figure.update_layout(
        scene={
            # The scene stops short of the colorbar so the mesh can fill the
            # width; its axis labels are clipped at the scene's edges.
            "domain": {"x": [0, 0.9] if compact_layout else [0, 0.93]},
            "bgcolor": "rgba(0, 0, 0, 0)",
            "xaxis": {
                **_log_moneyness_axis(*moneyness_axis),
                "range": list(np.log10(moneyness_axis)),
                "title": {"text": MONEYNESS_AXIS_TITLE, "font": {"size": 14}},
                **axis_style,
            },
            "yaxis": {
                "title": {
                    "text": "" if compact_layout else "Expiry (UTC)",
                    "font": {"size": 14},
                },
                "tickmode": "array",
                "tickvals": visible_taus,
                "ticktext": [
                    label.replace("-", "<br>", 1)
                    for label in _expiry_labels(long_frame, visible_taus)
                ],
                **axis_style,
            },
            "zaxis": {
                # The IV colorbar and percentage ticks identify this axis;
                # omitting the duplicate title avoids edge clipping on rotation.
                "title": "",
                "tickformat": ".0%",
                **axis_style,
            },
            # Lowering the look-at point lifts the box in the frame, so the
            # near corner's expiry ticks clear the bottom edge; moving it
            # along +x/-y shifts the box right, clear of the left edge.
            "camera": (
                {
                    "eye": {"x": 1.6, "y": 1.7, "z": 0.62},
                    "center": {"x": 0.15, "y": -0.15, "z": -0.45},
                }
                if compact_layout else {
                    "eye": {"x": 1.4, "y": 1.5, "z": 0.55},
                    "center": {"x": 0.05, "y": -0.05, "z": -0.45},
                }
            ),
            "aspectmode": "manual",
            "aspectratio": {"x": 2.0, "y": 1.2, "z": 0.72},
            "dragmode": "turntable",
        },
        autosize=True,
        height=340 if compact_layout else 500,
        margin={
            "l": 10 if compact_layout else 20,
            "r": 10 if compact_layout else 12,
            "t": 10,
            "b": 10,
        },
        paper_bgcolor="rgba(0, 0, 0, 0)",
        legend={
            "orientation": "h",
            "x": 0.02,
            "y": 0.98,
            "xanchor": "left",
            "yanchor": "top",
            "bgcolor": "rgba(0, 0, 0, 0)",
        },
        uirevision="iv-surface-camera-v20",
    )
    return figure


def _band_runs(low, high):
    """(start, stop) of each run of points where both band edges exist."""
    both = np.isfinite(low) & np.isfinite(high)
    runs, start = [], None
    for index in range(len(both) + 1):
        if index < len(both) and both[index]:
            if start is None:
                start = index
        elif start is not None:
            runs.append((start, index))
            start = None
    return runs


def _band_polygons(x, low, high):
    """One closed shape per run of two or more points with both band edges.

    Shapes are separated by None, so a point missing either edge is a gap.
    """
    xs, ys = [], []
    for start, stop in _band_runs(low, high):
        if stop - start < 2:
            continue
        run = slice(start, stop)
        xs.extend([*x[run], *x[run][::-1], None])
        ys.extend([*high[run], *low[run][::-1], None])
    return xs[:-1], ys[:-1]


def _band_bars(x, low, high):
    """Vertical low-to-high segments for points whose neighbours lack a band."""
    xs, ys = [], []
    for start, stop in _band_runs(low, high):
        if stop - start == 1:
            xs.extend([x[start], x[start], None])
            ys.extend([low[start], high[start], None])
    return xs[:-1], ys[:-1]


def _band_fill(color, alpha=0.18):
    red, green, blue = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return f"rgba({red}, {green}, {blue}, {alpha})"


def _add_band_trace(figure, x, low, high, color, name, legendgroup, showlegend):
    """Shade the bid-ask IV display band only where both edges exist.

    A run of one point has no width to shade, so it is drawn as a short
    vertical bar from the low to the high edge.
    """
    x = np.asarray(x, dtype=float)
    low = np.asarray(low, dtype=float)
    high = np.asarray(high, dtype=float)
    shape_x, shape_y = _band_polygons(x, low, high)
    figure.add_trace(go.Scatter(
        x=shape_x, y=shape_y, mode="lines", fill="toself",
        fillcolor=_band_fill(color),
        line=dict(width=0, color=color), connectgaps=False,
        hoverinfo="skip", legendgroup=legendgroup, showlegend=showlegend,
        name=name,
    ))
    bar_x, bar_y = _band_bars(x, low, high)
    if bar_x:
        figure.add_trace(go.Scatter(
            x=bar_x, y=bar_y, mode="lines",
            line=dict(width=6, color=_band_fill(color, 0.35)), connectgaps=False,
            hoverinfo="skip", legendgroup=legendgroup, showlegend=False,
            name=f"{name} · single points",
        ))


def make_smile_figure(
    long_frame: pd.DataFrame, selected_expiries=None, iv_source=None,
) -> go.Figure:
    """Create one IV smile trace per selected expiry, against its K/F.

    Expiries without a forward are left out.

    When the frame has band_low/band_high columns, each smile also gets a
    shaded bid-ask IV display band, drawn beneath its line.
    """
    _require_columns(long_frame, _LONG_FRAME_COLUMNS, "long_frame")

    selected = None if selected_expiries is None else set(selected_expiries)
    figure = go.Figure()
    observed_moneyness = []
    colors = [
        "#38BDF8", "#FB923C", "#C084FC", "#34D399", "#F472B6",
        "#FACC15", "#818CF8", "#2DD4BF", "#F87171", "#A3E635",
    ]
    # An expiry without a forward has no K/F and draws no smile.
    placed = long_frame[np.isfinite(long_frame["forward_price"].to_numpy(dtype=float))]
    for expiry_index, tau in enumerate(sorted(placed["tau"].dropna().unique())):
        if selected is not None and tau not in selected:
            continue
        smile = long_frame[long_frame["tau"] == tau].sort_values("moneyness")
        observed_moneyness.extend(
            smile.loc[np.isfinite(smile["iv"]), "moneyness"].to_numpy(dtype=float)
        )
        expiry_label = _expiry_labels(long_frame, [tau])[0]
        color = colors[expiry_index % len(colors)]
        customdata = smile["strike"].to_numpy(dtype=float)
        strike_hover = "Strike: %{hovertext}<br>"
        source_hover = ""
        band_hover = ""
        if "source" in smile.columns:
            customdata = np.column_stack([
                smile["strike"].to_numpy(dtype=object),
                smile["source"].map(_source_label).to_numpy(dtype=object),
            ])
            source_hover = "IV from: %{customdata[1]}<br>"
        if {"band_low", "band_high"} <= set(smile.columns):
            customdata = np.column_stack([
                customdata.reshape(len(smile), -1).astype(object),
                smile["band_low"].to_numpy(dtype=float),
                smile["band_high"].to_numpy(dtype=float),
            ])
            low_index = customdata.shape[1] - 2
            band_of = " of %{customdata[1]}" if source_hover else ""
            band_hover = (
                f"<br>bid–ask display band{band_of}: %{{customdata[{low_index}]:.2%}}"
                f" – %{{customdata[{low_index + 1}]:.2%}}"
            )
            _add_band_trace(
                figure, smile["moneyness"], smile["band_low"], smile["band_high"],
                color, name=f"{expiry_label} bid–ask IV (display band)",
                legendgroup=expiry_label, showlegend=False,
            )
        figure.add_trace(
            go.Scatter(
                x=smile["moneyness"].to_numpy(dtype=float),
                y=smile["iv"].to_numpy(dtype=float),
                customdata=customdata,
                text=[_maturity_hover(smile, [tau])[0]] * len(smile),
                hovertext=[_format_strike(strike) for strike in smile["strike"]],
                mode="lines+markers",
                line=dict(width=2, color=color),
                marker=dict(size=5),
                name=expiry_label,
                meta=tau,
                connectgaps=False,
                hovertemplate=(
                    "%{text}<br>"
                    "K / F: %{x:.4f}<br>"
                    + strike_hover
                    + source_hover
                    + f"{_iv_label(iv_source)}: %{{y:.2%}}"
                    + band_hover
                    + "<extra>%{fullData.name}</extra>"
                ),
            )
        )

    if observed_moneyness:
        lower = np.log10(min(observed_moneyness))
        upper = np.log10(max(observed_moneyness))
        # Pad by 5% of the log span, and at least 1% in K/F.
        padding = max((upper - lower) * 0.05, np.log10(1.01))
        x_range = [lower - padding, upper + padding]
    else:
        x_range = list(np.log10(_EMPTY_MONEYNESS_RANGE))
    figure.add_vline(x=1.0, line_dash="dot", line_color="gray", line_width=1)
    figure.update_layout(
        xaxis=_log_moneyness_axis(10 ** x_range[0], 10 ** x_range[1]),
        yaxis_title="IV",
        height=430,
        margin=dict(l=12, r=12, t=65, b=12),
        legend=dict(orientation="h", x=0, y=1.02, xanchor="left", yanchor="bottom"),
        hovermode="closest",
    )
    figure.update_xaxes(range=x_range, zeroline=False)
    figure.update_yaxes(tickformat=".0%", zeroline=False)
    return figure


def _bracket_label(strike, iv) -> str:
    """'$82,000 at 35.10%' for a bracketing strike, 'None' when absent."""
    if not np.isfinite(float(strike)):
        return "None"
    return f"{_format_strike(strike)} at {float(iv):.2%}"


def make_atm_term_structure_figure(
    atm_frame: pd.DataFrame, iv_source=None
) -> go.Figure:
    """Create the ATM IV term structure, keeping missing expiries as gaps.

    Hover shows the forward, each bracketing strike with its IV, the bracket
    width and the status. When the frame has band_low/band_high columns, a
    shaded bid-ask IV display band is drawn beneath the line.
    """
    _require_columns(atm_frame, _ATM_FRAME_COLUMNS, "atm_frame")

    data = atm_frame.sort_values("tau")
    color = "#38BDF8"
    has_band = {"band_low", "band_high"} <= set(data.columns)
    customdata = np.column_stack([
        [_bracket_label(k, v) for k, v in zip(data["lower_strike"], data["lower_iv"])],
        [_bracket_label(k, v) for k, v in zip(data["upper_strike"], data["upper_iv"])],
        [
            f"{width:.4f}" if np.isfinite(width) else "Unavailable"
            for width in data["bracket_width"].to_numpy(dtype=float)
        ],
        [escape(atm_status_label(status)) for status in data["status"]],
    ]).astype(object)
    band_hover = ""
    if has_band:
        low_index = customdata.shape[1]
        customdata = np.column_stack([
            customdata,
            data["band_low"].to_numpy(dtype=float),
            data["band_high"].to_numpy(dtype=float),
        ])
        band_hover = (
            f"<br>bid–ask display band: %{{customdata[{low_index}]:.2%}}"
            f" – %{{customdata[{low_index + 1}]:.2%}}"
        )
    sub_day = is_sub_day(data["tau"].to_numpy(dtype=float))
    trace = go.Scatter(
        x=data["tau"].to_numpy(dtype=float),
        y=data["iv"].to_numpy(dtype=float),
        text=_maturity_hover(data, data["tau"]),
        customdata=customdata,
        mode="lines+markers",
        line=dict(width=2, color=color),
        # Sub-day points are redrawn hollow below; the line's own marker for
        # them is hidden, so the legend icon and every other marker stay as is.
        marker=dict(color=color, opacity=(~sub_day).astype(float)),
        name=f"ATM {_iv_label(iv_source)}",
        connectgaps=False,
        hovertemplate=(
            "%{text}<br>"
            f"ATM {_iv_label(iv_source)}: %{{y:.2%}}<br>"
            "Below forward: %{customdata[0]}<br>"
            "At or above forward: %{customdata[1]}<br>"
            "Bracket width ln(upper / lower): %{customdata[2]}<br>"
            "Status: %{customdata[3]}"
            + band_hover
            + "<extra></extra>"
        ),
    )
    figure = go.Figure()
    if has_band:
        _add_band_trace(
            figure, data["tau"], data["band_low"], data["band_high"], color,
            name="bid–ask IV (display band)", legendgroup="band", showlegend=True,
        )
    if sub_day.any():
        # Sub-day expiries are hollow: their vol is noisy, so read with care.
        figure.add_trace(go.Scatter(
            x=data["tau"].to_numpy(dtype=float)[sub_day],
            y=data["iv"].to_numpy(dtype=float)[sub_day],
            mode="markers",
            marker=dict(symbol="circle-open", color=color, line=dict(width=2)),
            showlegend=False,
            hoverinfo="skip",
            connectgaps=False,
        ))
    figure.add_trace(trace)
    figure.update_layout(
        height=430,
        margin=dict(l=12, r=12, t=48, b=12),
        legend=dict(orientation="h", x=0, y=1.02, xanchor="left", yanchor="bottom"),
        showlegend=has_band,
        xaxis_title=(
            "Expiry (UTC) · spaced by maturity"
            if "expiry_datetime" in data.columns else "tau (years)"
        ),
        yaxis_title="IV",
    )
    ticks = _spaced_tau_ticks(data["tau"], minimum_spacing_fraction=0.18)
    figure.update_xaxes(
        tickmode="array",
        tickvals=ticks,
        ticktext=_expiry_labels(data, ticks),
        automargin=True,
    )
    figure.update_yaxes(tickformat=".0%")
    return figure


def _strike_axis_range(shown: pd.DataFrame, strike_range) -> list[float]:
    """Strike axis for both panels: pad by half a strike step so end bars are whole."""
    low, high = strike_range
    strikes = shown["strike"].to_numpy(dtype=float)
    step = np.diff(strikes).min() if len(strikes) > 1 else (high - low) * 0.05
    return [low - step / 2, high + step / 2]


def _open_interest_bars(shown: pd.DataFrame, scope: str) -> list[go.Bar]:
    customdata = shown[["call_oi", "put_oi"]].to_numpy(dtype=float)
    hovertemplate = (
        "Strike: $%{x:,.0f}<br>"
        "Call OI: %{customdata[0]:,.1f} BTC<br>"
        "Put OI: %{customdata[1]:,.1f} BTC<br>"
        f"Expiries: {escape(scope)}<extra></extra>"
    )
    return [
        go.Bar(
            x=shown["strike"].to_numpy(dtype=float),
            y=shown[column].to_numpy(dtype=float),
            customdata=customdata,
            name=name,
            marker_color=color,
            hovertemplate=hovertemplate,
        )
        for name, column, color in [
            ("Call", "call_oi", "#60A5FA"), ("Put", "put_oi", "#FBBF24"),
        ]
    ]


_GEX_DETAIL_COLUMNS = ["call_gex", "put_gex", "call_oi", "put_oi", "contracts"]


def index_label(index_price: float) -> str:
    """The BTC index as every chart and caption shows it, e.g. 'Index $82,227.73'."""
    return f"Index ${index_price:,.2f}"


GROSS_GEX_COLOR = "#A78BFA"


def _gex_bar(shown: pd.DataFrame, scope: str, scenario: str, mode: str) -> go.Bar:
    values = shown[f"{mode.lower()}_gex"].to_numpy(dtype=float)
    details = shown[_GEX_DETAIL_COLUMNS].to_numpy(dtype=float)
    if mode == "Gross":
        # Each type has one sign, so its Gross share is the magnitude of its subtotal.
        details[:, :2] = np.abs(details[:, :2])
        colors = GROSS_GEX_COLOR
        scenario_line = ""
    else:
        colors = np.where(values >= 0, "#34D399", "#F87171")
        scenario_line = f"{scenario}<br>"
    hovertemplate = (
        "Strike: $%{x:,.0f}<br>"
        f"{mode} GEX: %{{y:$,.0f}} per 1% BTC move<br>"
        "Call GEX: %{customdata[0]:$,.0f}<br>"
        "Put GEX: %{customdata[1]:$,.0f}<br>"
        "Call OI: %{customdata[2]:,.1f} BTC<br>"
        "Put OI: %{customdata[3]:,.1f} BTC<br>"
        "Contracts: %{customdata[4]:,.0f}<br>"
        f"{scenario_line}"
        f"Expiries: {escape(scope)}<extra></extra>"
    )
    return go.Bar(
        x=shown["strike"].to_numpy(dtype=float),
        y=values,
        customdata=details,
        name=f"{mode} GEX",
        showlegend=False,
        marker_color=colors,
        hovertemplate=hovertemplate,
    )


# Incomplete/Insufficient markers sit in a strip near the top of the GEX panel
# on their own 0..1 axis, so they never read as a GEX value or a zero bar.
_STATUS_STRIP_Y = 0.94


def _incomplete_text(row, scope: str, mode: str) -> str:
    oi_share = (
        f"{row.oi_share:.1%} of strike OI computable"
        if np.isfinite(row.oi_share) else "Computable OI share unknown (OI missing)"
    )
    return (
        f"<b>Incomplete data</b><br>Strike: ${row.strike:,.0f}<br>"
        f"Partial {mode} GEX (computable contracts only): "
        f"${getattr(row, f'partial_{mode.lower()}_gex'):,.0f} "
        f"per 1% BTC move<br>"
        f"{row.usable} of {row.contracts} contracts usable<br>{oi_share}<br>"
        f"Reason: {escape(row.reason)}<br>Expiries: {escape(scope)}"
    )


def _insufficient_text(row, scope: str, mode: str) -> str:
    return (
        f"<b>Insufficient data</b><br>Strike: ${row.strike:,.0f}<br>"
        f"0 of {row.contracts} contracts usable<br>"
        f"Reason: {escape(row.reason)}<br>Expiries: {escape(scope)}"
    )


def _gex_status_markers(shown: pd.DataFrame, scope: str, mode: str) -> list[go.Scatter]:
    styles = [
        ("incomplete", "Incomplete data", "diamond-open", "#F59E0B", _incomplete_text),
        ("insufficient", "Insufficient data", "x-thin-open", "#9CA3AF", _insufficient_text),
    ]
    markers = []
    for status, name, symbol, color, describe in styles:
        rows = shown[shown["status"] == status]
        if rows.empty:
            continue
        markers.append(go.Scatter(
            x=rows["strike"].to_numpy(dtype=float),
            y=np.full(len(rows), _STATUS_STRIP_Y),
            xaxis="x2",
            yaxis="y3",
            legend="legend2",
            mode="markers",
            name=name,
            marker=dict(symbol=symbol, size=11, color=color, line=dict(width=2, color=color)),
            hovertext=[describe(row, scope, mode) for row in rows.itertuples()],
            hoverinfo="text",
        ))
    return markers


def _panel_title(name: str, text: str, yaxis) -> dict:
    """A left-aligned title just above a panel's plot area."""
    return dict(
        name=name, text=text, showarrow=False, font=dict(size=16), align="left",
        xref="paper", x=0, xanchor="left",
        yref="paper", y=yaxis.domain[1], yanchor="bottom", yshift=8,
    )


def make_positioning_figure(
    oi_table: pd.DataFrame, gex_table: pd.DataFrame, index_price: float,
    strike_range, scope: str, assumption: str, oi_share: float, mode: str = "Net",
    title_scope: str | None = None,
) -> go.Figure:
    """Open interest (top) and gamma exposure (bottom) by strike in one figure.

    Both panels share one strike axis (``xaxis`` matches ``xaxis2``), so a
    strike sits at the same x in both and one zoom covers both.
    ``oi_table`` comes from ``open_interest_by_strike`` and ``gex_table`` from
    ``net_gex_by_strike``; ``strike_range`` only zooms the display. OI bars
    are Call and Put BTC. GEX bars are USD per 1% BTC move: ``mode`` picks
    ``net_gex`` (signed) or ``gross_gex`` (magnitudes), and the GEX title
    states ``assumption`` as a scenario, not observed dealer inventory. The
    panel titles are annotations named ``oi_title`` and ``gex_title``; they
    name the expiries with ``title_scope`` (default ``scope``), and the hover
    text with ``scope``.
    Dragging selects a band of strikes (``dragmode="select"``, horizontal),
    which the dashboard turns into the strike range.
    """
    if mode not in GEX_MODES:
        raise ValueError(f"mode must be one of {GEX_MODES}, got {mode!r}")
    _require_columns(oi_table, {"strike", "call_oi", "put_oi"}, "oi_table")
    value_column = f"{mode.lower()}_gex"
    _require_columns(
        gex_table,
        {"strike", value_column, *_GEX_DETAIL_COLUMNS, "status",
         f"partial_{value_column}", "usable", "oi_share", "reason"},
        "gex_table",
    )
    oi_shown = strikes_in_range(oi_table, strike_range).sort_values("strike")
    gex_shown = strikes_in_range(gex_table, strike_range).sort_values("strike")
    scenario = f"Scenario: {escape(assumption)}"
    title_scope = escape(scope if title_scope is None else title_scope)

    figure = make_subplots(
        rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.16, row_heights=[0.45, 0.55],
    )
    for bar in _open_interest_bars(oi_shown, scope):
        figure.add_trace(bar, row=1, col=1)
    figure.add_trace(_gex_bar(gex_shown, scope, scenario, mode), row=2, col=1)
    markers = _gex_status_markers(gex_shown, scope, mode)
    figure.add_traces(markers)
    # One index line per panel; only the top one is labelled, inside the OI
    # panel so it stays clear of the panel titles.
    index_line = dict(x=index_price, col=1, line_dash="dash", line_color="gray", line_width=1)
    figure.add_vline(
        row=1, annotation_text=index_label(index_price), annotation_position="top right",
        annotation_yanchor="top", annotation_font_size=12, **index_line,
    )
    figure.add_vline(row=2, **index_line)

    share = "unknown share" if not np.isfinite(oi_share) else f"{oi_share:.0%}"
    complete = int((gex_table["status"] == "complete").sum())
    layout = figure.layout
    figure.add_annotation(_panel_title(
        "oi_title", f"Open interest · {title_scope}", layout.yaxis,
    ))
    figure.add_annotation(_panel_title(
        "gex_title",
        f"{mode} gamma exposure · {title_scope}<br><sup>"
        f"USD per 1% BTC move · Exchange mark IV · "
        f"{share} of OI computable · {complete} of {len(gex_table)} strikes "
        f"complete (every strike in {title_scope})"
        + (f"<br>{scenario}, not observed dealer inventory" if mode == "Net" else "")
        + "</sup>",
        layout.yaxis2,
    ))
    figure.update_layout(
        barmode="group",
        dragmode="select",
        selectdirection="h",
        height=900,
        margin=dict(l=12, r=12, t=45, b=12),
        legend=dict(orientation="h", x=1, y=1, xanchor="right", yanchor="bottom"),
        hovermode="closest",
        yaxis=dict(title="OI · BTC", rangemode="tozero"),
        yaxis2=dict(
            title=f"{mode} GEX · USD per 1% BTC move", zeroline=True, tickformat="$,.3s",
        ),
    )
    if markers:
        figure.update_layout(
            yaxis3=dict(
                overlaying="y2", anchor="x2", range=[0, 1], visible=False, fixedrange=True,
            ),
            legend2=dict(
                orientation="h", x=0.01, y=layout.yaxis2.domain[1] - 0.02,
                yanchor="top", bgcolor="rgba(0,0,0,0)",
            ),
        )
    figure.update_xaxes(
        range=_strike_axis_range(gex_shown, strike_range), tickformat=",.0f",
        showticklabels=True,
    )
    figure.update_xaxes(title="Strike · USD", row=2, col=1)
    return figure
