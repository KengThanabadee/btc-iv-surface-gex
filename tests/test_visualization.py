from datetime import datetime
import json
import subprocess
import sys

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import pytest

from options_analytics.surface_transforms import (
    atm_term_structure_frame,
    surface_to_long_frame,
)
from options_analytics.chain import DAYS_PER_YEAR
from options_analytics.visualization import (
    expiry_label,
    make_iv_heatmap,
    make_iv_surface_figure,
    make_smile_figure,
    make_atm_term_structure_figure,
)


def _stack(figure, attribute):
    """One array per Heatmap attribute, with the per-expiry traces as rows."""
    return np.concatenate([
        np.asarray(getattr(trace, attribute)) for trace in figure.data
    ])


def _long_frame():
    return surface_to_long_frame(
        np.array([[0.20, np.nan], [0.25, 0.30]]),
        expiries=[0.5, 0.25],
        strikes=[110, 90],
        spot_price=100,
        forward_prices=[100] * 2,
    )


def _with_filled_gap(frame, iv=0.40):
    """Mark the frame's one missing cell Interpolated at ``iv``, as a display frame."""
    frame = frame.copy()
    frame["observed_iv"] = frame["iv"]
    gap = frame["iv"].isna()
    frame["surface_value_type"] = np.where(gap, "Interpolated", "Observed")
    frame.loc[gap, "iv"] = iv
    frame["interpolation_method"] = pd.Series(None, index=frame.index, dtype=object)
    frame.loc[gap, "interpolation_method"] = "2D linear total variance"
    return frame


def test_surface_transforms_do_not_require_plotly():
    script = """
import importlib.abc
import sys

class BlockPlotly(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "plotly" or fullname.startswith("plotly."):
            raise ImportError("plotly intentionally unavailable")
        return None

sys.meta_path.insert(0, BlockPlotly())
from options_analytics.surface_transforms import (
    atm_term_structure_frame,
    interpolate_surface_2d,
    surface_to_long_frame,
)

frame = surface_to_long_frame([[0.2]], [0.25], [100], 100, forward_prices=[100])
interpolate_surface_2d(frame)
atm_term_structure_frame(frame)
"""
    subprocess.run([sys.executable, "-c", script], check=True)


def test_surface_to_long_frame_preserves_shape_order_and_nan():
    frame = _long_frame()

    assert len(frame) == 4
    assert {"tau", "strike", "iv", "spot_price", "moneyness"} <= set(
        frame.columns
    )
    assert frame[["tau", "strike"]].values.tolist() == [
        [0.5, 110.0],
        [0.5, 90.0],
        [0.25, 110.0],
        [0.25, 90.0],
    ]
    assert frame["moneyness"].tolist() == [1.1, 0.9, 1.1, 0.9]
    assert np.isnan(frame.loc[1, "iv"])


def test_moneyness_is_strike_over_its_expiry_forward_and_spot_is_kept():
    frame = surface_to_long_frame(
        [[0.2, 0.3], [0.4, 0.5], [0.6, 0.7]], [0.1, 0.5, 1.0], [80, 100], 100,
        forward_prices=[100, 125, np.nan],
    )
    assert frame["forward_price"].tolist()[:4] == [100, 100, 125, 125]
    assert frame["moneyness"].tolist()[:4] == [0.8, 1.0, 0.64, 0.8]
    assert (frame["spot_price"] == 100).all()
    # An expiry with no forward stays, without a moneyness.
    no_forward = frame[frame["tau"] == 1.0]
    assert len(no_forward) == 2
    assert no_forward[["forward_price", "moneyness"]].isna().all().all()
    assert no_forward["iv"].tolist() == [0.6, 0.7]


@pytest.mark.parametrize("forwards", [[100], [100, 0], [100, -1], [100, np.inf]])
def test_surface_to_long_frame_rejects_misaligned_or_unusable_forwards(forwards):
    with pytest.raises(ValueError, match="forward_prices"):
        surface_to_long_frame(
            np.ones((2, 1)), [0.25, 0.5], [100], 100, forward_prices=forwards
        )


def test_surface_to_long_frame_rejects_bad_shape_and_spot_price():
    with pytest.raises(ValueError, match="shape"):
        surface_to_long_frame(np.ones((1, 2)), [0.25, 0.5], [90, 100], 100, forward_prices=[100] * 2)

    for spot_price in [0, -1, np.nan, np.inf]:
        with pytest.raises(ValueError, match="spot_price"):
            surface_to_long_frame(
                np.ones((1, 1)), [0.25], [100], spot_price, forward_prices=[100]
            )


def test_source_grid_preserves_alignment_and_existing_output():
    args = ([[0.2, np.nan], [0.3, 0.4]], [0.5, 0.25], [110, 100], 100)
    metadata = ["2026-07-01", "2026-06-01"]
    baseline = surface_to_long_frame(
        *args, expiry_datetimes=metadata, forward_prices=[100, 100]
    )
    frame = surface_to_long_frame(
        *args, expiry_datetimes=metadata,
        source_grid=[["call", "missing"], ["put", "call"]],
        forward_prices=[100, 100],
    )
    assert frame.source.tolist() == [
        "call", "missing", "put", "call"
    ]
    pd.testing.assert_frame_equal(frame.drop(columns="source"), baseline)
    assert "source" not in baseline.columns


@pytest.mark.parametrize("sources", ["call", ["call", "put"], [["call"], ["put"]]])
def test_source_grid_rejects_mismatched_shape(sources):
    with pytest.raises(ValueError, match="source_grid shape"):
        surface_to_long_frame([[0.2, 0.3]], [0.25], [90, 110], 100,
                              source_grid=sources, forward_prices=[100] * 1)


def test_chart_sources_follow_sorted_cells_and_selected_expiry():
    frame = surface_to_long_frame(
        [[0.2, np.nan, 0.22], [0.3, 0.4, 0.35]],
        [0.5, 0.25], [110, 90, 100], 100,
        source_grid=[
            ["call", "missing", "call"],
            ["put", "put", "call"],
        ],
        forward_prices=[100] * 2,
    ).sample(frac=1, random_state=7)
    figure = make_iv_heatmap(frame)
    assert _stack(figure, "customdata").tolist() == [
        [[90.0, "Put", 0.9], [100.0, "Call", 1.0], [110.0, "Put", 1.1]],
        [[90.0, "No IV", 0.9], [100.0, "Call", 1.0], [110.0, "Call", 1.1]],
    ]
    z = _stack(figure, "z")
    assert np.isnan(z[1, 0])
    assert z[0].tolist() == [0.4, 0.35, 0.3]
    smile = make_smile_figure(frame, selected_expiries=[0.5]).data[0]
    assert smile.customdata.tolist() == [
        cell[:2] for cell in figure.data[1].customdata[0].tolist()
    ]
    assert np.isnan(smile.y[0])
    assert smile.y[1:].tolist() == [0.22, 0.2]
    for trace in [*figure.data, smile]:
        assert "IV from: %{customdata[1]}" in trace.hovertemplate
        assert "Strike: %{hovertext}" in trace.hovertemplate
        assert trace.connectgaps is False
    for figure in [make_iv_heatmap(_long_frame()), make_smile_figure(_long_frame())]:
        assert all("IV from:" not in trace.hovertemplate for trace in figure.data)


def test_surface_to_long_frame_aligns_and_normalizes_expiry_datetimes():
    surface = np.array([[0.20], [0.25], [np.nan]])
    expiries = [0.5, 0.25, 0.125]
    without_metadata = surface_to_long_frame(surface, expiries, [100], 100, forward_prices=[100] * len(expiries))

    with_metadata = surface_to_long_frame(
        surface,
        expiries,
        [100],
        100,
        expiry_datetimes=[
            "2026-06-30T20:00:00-04:00",
            datetime(2026, 7, 2, 8),
            None,
        ],
        forward_prices=[100] * len(expiries),
    )

    assert str(with_metadata["expiry_datetime"].dtype) == "datetime64[ns, UTC]"
    assert with_metadata["expiry_datetime"].tolist() == [
        pd.Timestamp("2026-07-01T00:00:00Z"),
        pd.Timestamp("2026-07-02T08:00:00Z"),
        pd.NaT,
    ]
    assert "expiry_datetime" not in without_metadata.columns
    pd.testing.assert_frame_equal(
        with_metadata.drop(columns="expiry_datetime"),
        without_metadata,
    )


def test_surface_to_long_frame_rejects_invalid_expiry_datetimes():
    with pytest.raises(ValueError, match=r"expiry_datetimes.*len\(expiries\)"):
        surface_to_long_frame(
            np.ones((2, 1)),
            [0.25, 0.5],
            [100],
            100,
            expiry_datetimes=["2026-07-01"],
            forward_prices=[100] * 2,
        )

    with pytest.raises(ValueError, match="expiry_datetimes.*valid"):
        surface_to_long_frame(
            np.ones((1, 1)),
            [0.25],
            [100],
            100,
            expiry_datetimes=["not-a-date"],
            forward_prices=[100] * 1,
        )


def test_surface_to_long_frame_accepts_mixed_valid_datetime_formats():
    frame = surface_to_long_frame(
        np.ones((2, 1)),
        [0.25, 0.5],
        [100],
        100,
        expiry_datetimes=["2026-07-01", "2026-07-02T08:00:00Z"],
        forward_prices=[100] * 2,
    )

    assert frame["expiry_datetime"].tolist() == [
        pd.Timestamp("2026-07-01T00:00:00Z"),
        pd.Timestamp("2026-07-02T08:00:00Z"),
    ]


_ATM_COLUMNS = [
    "tau", "forward_price", "lower_strike", "upper_strike", "lower_iv",
    "upper_iv", "bracket_width", "iv", "status",
]


def _atm_input(strikes, ivs, forward, tau=0.25, **extra):
    return pd.DataFrame({
        "tau": tau,
        "strike": strikes,
        "iv": ivs,
        "forward_price": forward,
        "moneyness": np.asarray(strikes, dtype=float) / forward,
        **extra,
    })


def test_atm_iv_interpolates_total_variance_in_log_moneyness_at_the_forward():
    # Forward 100 between strikes 95 (IV 30%) and 110 (IV 20%), tau 0.5.
    # Total variance 0.045 at ln(0.95) and 0.02 at ln(1.10); the weight on
    # the upper strike is -ln(0.95) / ln(110 / 95) = 0.349878, so
    # w(F) = 0.045 - 0.025 * 0.349878 = 0.0362530 and IV = sqrt(w / 0.5).
    frame = _atm_input(
        [90, 95, 110, 120], [0.35, 0.30, 0.20, 0.25], 100.0, tau=0.5,
        band_low=[0.33, 0.28, 0.18, 0.23], band_high=[0.37, 0.32, 0.22, 0.27],
    )

    result = atm_term_structure_frame(frame)

    assert list(result.columns) == [*_ATM_COLUMNS, "band_low", "band_high"]
    row = result.iloc[0]
    assert row["status"] == "interpolated"
    assert row[["lower_strike", "upper_strike"]].tolist() == [95.0, 110.0]
    assert row[["lower_iv", "upper_iv"]].tolist() == [0.30, 0.20]
    assert row["bracket_width"] == pytest.approx(np.log(110 / 95))
    assert row["iv"] == pytest.approx(0.2692696, abs=1e-7)
    # Band edges use the same two strikes: 0.28/0.18 and 0.32/0.22.
    assert row["band_low"] == pytest.approx(0.2496109, abs=1e-7)
    assert row["band_high"] == pytest.approx(0.2889751, abs=1e-7)


def test_atm_iv_skips_missing_strikes_to_the_nearest_finite_pair():
    frame = _atm_input([95, 99, 101, 110], [0.30, np.nan, np.nan, 0.20], 100.0)

    row = atm_term_structure_frame(frame).iloc[0]

    assert row[["lower_strike", "upper_strike"]].tolist() == [95.0, 110.0]
    assert row["status"] == "interpolated"


def test_atm_band_edge_is_missing_when_a_bracketing_strike_lacks_it():
    frame = _atm_input(
        [95, 110], [0.30, 0.20], 100.0,
        band_low=[np.nan, 0.18], band_high=[0.32, 0.22],
    )

    row = atm_term_structure_frame(frame).iloc[0]

    assert np.isnan(row["band_low"])
    assert np.isfinite(row["band_high"])


def test_a_strike_at_the_forward_gives_its_own_iv():
    frame = _atm_input(
        [95, 100, 110], [0.30, 0.27, 0.20], 100.0,
        band_low=[0.28, 0.25, 0.18], band_high=[0.32, 0.29, 0.22],
    )

    row = atm_term_structure_frame(frame).iloc[0]

    assert row["status"] == "at_strike"
    assert row[["lower_strike", "upper_strike"]].tolist() == [100.0, 100.0]
    assert row[["lower_iv", "upper_iv", "iv"]].tolist() == [0.27, 0.27, 0.27]
    assert row["bracket_width"] == 0
    assert row[["band_low", "band_high"]].tolist() == [0.25, 0.29]


@pytest.mark.parametrize(
    ("strikes", "filled", "blank"),
    [
        ([80, 90], "lower", "upper"),
        ([100.5, 120], "upper", "lower"),
    ],
)
def test_every_strike_on_one_side_leaves_atm_iv_missing(strikes, filled, blank):
    frame = _atm_input(
        strikes, [0.30, 0.25], 100.0,
        band_low=[0.28, 0.23], band_high=[0.32, 0.27],
    )

    row = atm_term_structure_frame(frame).iloc[0]

    assert row["status"] == "missing_side"
    assert row["forward_price"] == 100.0
    nearest_strike, nearest_iv = (90.0, 0.25) if filled == "lower" else (100.5, 0.30)
    assert row[f"{filled}_strike"] == nearest_strike
    assert row[f"{filled}_iv"] == nearest_iv
    assert row[[f"{blank}_strike", f"{blank}_iv", "bracket_width", "iv",
                "band_low", "band_high"]].isna().all()


def test_an_expiry_without_a_forward_is_no_forward():
    frame = pd.concat([
        _atm_input([95, 110], [0.30, 0.20], 100.0, tau=0.25),
        _atm_input([95, 110], [0.30, 0.20], np.nan, tau=0.5),
    ]).assign(expiry_datetime=pd.Timestamp("2026-07-01T08:00:00Z"))

    result = atm_term_structure_frame(frame)

    assert list(result.columns) == ["tau", "expiry_datetime", *_ATM_COLUMNS[1:]]
    row = result.iloc[1]
    assert row["status"] == "no_forward"
    assert row["tau"] == 0.5
    assert row["expiry_datetime"] == pd.Timestamp("2026-07-01T08:00:00Z")
    assert row[_ATM_COLUMNS[1:-1]].isna().all()


def test_atm_rows_follow_tau_order_and_keep_expiry_metadata():
    frame = pd.concat([
        _atm_input([95, 110], [0.30, 0.20], 100.0, tau=0.5),
        _atm_input([95, 110], [0.40, 0.35], 100.0, tau=0.25),
    ])
    with_metadata = frame.assign(expiry_datetime=pd.to_datetime(
        ["2026-07-01T08:00:00Z"] * 2 + ["2026-04-01T08:00:00Z"] * 2, utc=True,
    ))

    baseline = atm_term_structure_frame(frame)
    result = atm_term_structure_frame(with_metadata)

    assert result["tau"].tolist() == [0.25, 0.5]
    pd.testing.assert_frame_equal(result.drop(columns="expiry_datetime"), baseline)
    assert result["expiry_datetime"].tolist() == [
        pd.Timestamp("2026-04-01T08:00:00Z"), pd.Timestamp("2026-07-01T08:00:00Z"),
    ]


def test_atm_term_structure_needs_the_forward():
    with pytest.raises(ValueError, match="forward_price"):
        atm_term_structure_frame(pd.DataFrame(
            {"tau": [0.25], "strike": [100], "iv": [0.2], "moneyness": [1.0]}
        ))


def _atm_rows(**columns):
    rows = {
        "tau": [0.1, 0.2],
        "forward_price": [100.0, 100.0],
        "lower_strike": [95.0, np.nan],
        "upper_strike": [105.5, 105.5],
        "lower_iv": [0.52, np.nan],
        "upper_iv": [0.48, 0.44],
        "bracket_width": [np.log(105.5 / 95), np.nan],
        "iv": [0.50, np.nan],
        "status": ["interpolated", "missing_side"],
    }
    rows.update(columns)
    return pd.DataFrame(rows)


def test_atm_figure_shades_the_band_beneath_the_line_only_where_both_edges_exist():
    atm = _atm_rows(
        tau=[0.1, 0.2, 0.3, 0.4],
        forward_price=[100.0] * 4,
        lower_strike=[95.0] * 4, upper_strike=[105.0] * 4,
        lower_iv=[0.5] * 4, upper_iv=[0.5] * 4,
        bracket_width=[0.1] * 4,
        iv=[0.50, 0.45, 0.42, 0.40],
        status=["interpolated"] * 4,
        band_low=[0.48, 0.43, np.nan, 0.38],
        band_high=[0.52, 0.47, 0.44, 0.42],
    )

    figure = make_atm_term_structure_figure(atm)

    band, bars, line = figure.data
    assert band.fill == "toself" and band.showlegend
    assert line.mode == "lines+markers"
    shapes = [sorted({x for x, _ in segment}) for segment in _band_segments(band)]
    assert shapes == [[0.1, 0.2]]
    assert _band_segments(bars) == [[(0.4, 0.38), (0.4, 0.42)]]
    assert "bid–ask display band:" in line.hovertemplate


def test_atm_hover_shows_the_forward_and_each_bracketing_strike_with_its_iv():
    atm = _atm_rows(band_low=[0.48, np.nan], band_high=[0.52, np.nan])

    *_, line = make_atm_term_structure_figure(atm).data

    assert [text.split("<br>")[-1] for text in line.text] == ["Forward: $100.00"] * 2
    custom = np.asarray(line.customdata)
    assert custom[:, 0].tolist() == ["$95 at 52.00%", "None"]
    assert custom[:, 1].tolist() == ["$105.5 at 48.00%", "$105.5 at 44.00%"]
    assert custom[:, 2].tolist() == ["0.1048", "Unavailable"]
    assert custom[:, 3].tolist() == [
        "Interpolated at the forward", "No finite IV on one side of the forward",
    ]
    np.testing.assert_allclose(custom[:, 4:6].astype(float), [[.48, .52], [np.nan] * 2])
    for label in ["Below forward: %{customdata[0]}", "At or above forward: %{customdata[1]}",
                  "Bracket width ln(upper / lower): %{customdata[2]}",
                  "Status: %{customdata[3]}"]:
        assert label in line.hovertemplate
    assert "IV from" not in line.hovertemplate


def test_atm_figure_without_band_columns_has_only_the_line():
    (line,) = make_atm_term_structure_figure(_atm_rows()).data
    assert "display band" not in line.hovertemplate


def test_make_iv_heatmap_sorts_grid_keeps_nan_and_strike_hover():
    figure = make_iv_heatmap(_long_frame())

    assert isinstance(figure, go.Figure)
    trace = figure.data[0]
    assert isinstance(trace, go.Heatmap)
    assert [t.name for t in figure.data] == ["tau=0.25", "tau=0.5"]
    z = _stack(figure, "z")
    assert z.shape == (2, 2)
    assert z[0].tolist() == [0.30, 0.25]
    assert np.isnan(z[1, 0])
    assert z[1, 1] == 0.20
    custom = _stack(figure, "customdata")
    assert custom[:, :, 0].tolist() == [[90.0, 110.0], [90.0, 110.0]]
    np.testing.assert_allclose(custom[:, :, 1].astype(float), [[0.9, 1.1]] * 2)
    assert all(t.connectgaps is False for t in figure.data)
    assert "Strike" in trace.hovertemplate
    assert figure.layout.xaxis.title.text == "K / F (log scale)"
    assert figure.layout.yaxis.title.text == "tau (years)"


def test_surface_heatmap_uses_equal_expiry_rows_and_value_type_hover():
    frame = _with_filled_gap(
        surface_to_long_frame(
            [[0.30, np.nan, 0.50], [0.25, 0.35, 0.45]],
            [0.25, 0.5],
            [90, 100, 110],
            100,
            expiry_datetimes=["2026-06-01", "2026-09-01"],
            source_grid=[
                ["put", "missing", "call"],
                ["put", "put", "call"],
            ],
            forward_prices=[100] * 2,
        )
    )

    figure = make_iv_heatmap(frame, equal_expiry_spacing=True)
    trace = figure.data[0]
    assert [t.name for t in figure.data] == ["2026-06-01", "2026-09-01"]
    assert list(figure.layout.yaxis.ticktext) == ["2026-06-01", "2026-09-01"]
    assert figure.layout.yaxis.title.text == "Expiry (UTC)"
    assert np.asarray(trace.z)[0].tolist() == pytest.approx([0.30, 0.40, 0.50])
    assert trace.customdata[0][1].tolist() == [
        100.0, "2D linear total variance", "Interpolated", 1.0
    ]
    assert "Surface value: %{customdata[2]}" in trace.hovertemplate
    assert "Value source: %{customdata[1]}" in trace.hovertemplate
    surface = make_iv_surface_figure(frame).data[0]
    assert surface.customdata.tolist() == _stack(figure, "customdata").tolist()
    assert surface.hovertemplate is None
    assert surface.hoverinfo == "text"
    assert "Value source: 2D linear total variance" in surface.text[0][1]
    # Display provenance changes must not rewrite the original quote provenance.
    assert frame.loc[frame["surface_value_type"].eq("Interpolated"), "source"].tolist() == [
        "missing"
    ]
    assert trace.customdata[0][0].tolist() == [90.0, "Put", "Observed", 0.9]

    observed_frame = frame.copy()
    observed_frame["iv"] = observed_frame["observed_iv"]
    observed_frame["surface_value_type"] = np.where(
        np.isfinite(observed_frame["observed_iv"]), "Observed", "Missing"
    )
    observed_heatmap = make_iv_heatmap(observed_frame).data[0]
    assert observed_heatmap.customdata[0][1].tolist() == [
        100.0, "No IV", "Missing", 1.0
    ]


def test_3d_surface_uses_same_values_and_true_tau_axis_as_heatmap():
    frame = _with_filled_gap(
        surface_to_long_frame(
            [[0.30, np.nan, 0.50], [0.25, 0.35, 0.45]],
            [0.25, 0.5], [90, 100, 110], 100,
            expiry_datetimes=["2026-06-01", "2026-09-01"],
            forward_prices=[100] * 2,
        )
    )
    heatmap = make_iv_heatmap(frame, equal_expiry_spacing=True)
    surface = make_iv_surface_figure(frame)
    compact = make_iv_surface_figure(frame, compact_layout=True)
    np.testing.assert_allclose(compact.data[0].z, surface.data[0].z, equal_nan=True)
    np.testing.assert_array_equal(compact.data[0].y, surface.data[0].y)
    np.testing.assert_array_equal(compact.data[0].text, surface.data[0].text)
    assert compact.layout.height < surface.layout.height
    trace = surface.data[0]
    observed = surface.data[1]

    assert isinstance(trace, go.Surface)
    assert isinstance(observed, go.Scatter3d)
    assert trace.y.tolist() == [0.25, 0.5]
    assert np.asarray(trace.z).tolist() == _stack(heatmap, "z").tolist()
    assert trace.connectgaps is False
    assert list(surface.layout.scene.yaxis.ticktext) == [
        "2026<br>06-01", "2026<br>09-01"
    ]
    assert surface.layout.scene.aspectratio.to_plotly_json() == {
        "x": 2.0, "y": 1.2, "z": 0.72
    }
    assert compact.layout.scene.aspectratio == surface.layout.scene.aspectratio
    assert surface.layout.scene.dragmode == "turntable"
    assert surface.layout.height == 500
    assert compact.layout.height == 340
    assert surface.layout.scene.camera.eye.to_plotly_json() == {
        "x": 1.4, "y": 1.5, "z": 0.55
    }
    assert compact.layout.scene.camera.eye.to_plotly_json() == {
        "x": 1.6, "y": 1.7, "z": 0.62
    }
    assert surface.layout.scene.camera.center.to_plotly_json() == {
        "x": 0.05, "y": -0.05, "z": -0.45
    }
    assert compact.layout.scene.camera.center.to_plotly_json() == {
        "x": 0.15, "y": -0.15, "z": -0.45
    }
    assert surface.layout.scene.domain.x == (0, 0.93)
    assert compact.layout.scene.domain.x == (0, 0.9)
    assert (trace.colorbar.x, trace.colorbar.len) == (0.94, 0.8)
    assert (compact.data[0].colorbar.x, compact.data[0].colorbar.len) == (0.92, 0.8)
    assert (surface.layout.margin.t, surface.layout.margin.b) == (10, 10)
    assert (compact.layout.margin.l, compact.layout.margin.r) == (10, 10)
    assert surface.layout.uirevision == "iv-surface-camera-v20"
    assert trace.colorbar.thickness == 18
    assert trace.lighting.ambient == 0.78
    assert "Surface value: Interpolated" in trace.text[0][1]
    assert observed.name == "Observed IV"
    assert observed.z.tolist() != pytest.approx(
        [0.30, 0.50, 0.25, 0.35, 0.45]
    )
    assert np.asarray(observed.customdata)[:, 1].astype(float).tolist() == (
        pytest.approx([0.30, 0.50, 0.25, 0.35, 0.45])
    )
    assert np.all(
        np.asarray(observed.z, dtype=float)
        > np.asarray(observed.customdata)[:, 1].astype(float)
    )
    assert observed.marker.size == 3
    assert observed.marker.color == "#F97316"
    assert observed.hovertemplate is None
    assert observed.hoverinfo == "text"
    assert "Surface value: Observed" in observed.text[0]


def test_exchange_mark_cells_are_labelled_deribit_mark():
    frame = _with_filled_gap(
        surface_to_long_frame(
            [[0.30, np.nan, 0.50], [0.25, 0.35, 0.45]],
            [0.25, 0.5],
            [90, 100, 110],
            100,
            expiry_datetimes=["2026-06-01", "2026-09-01"],
            source_grid=[
                ["put", "missing", "call"],
                ["put", "put", "call"],
            ],
            forward_prices=[100] * 2,
        )
    )

    heatmap = make_iv_heatmap(frame, iv_source="Exchange mark").data[0]
    assert heatmap.customdata[0][0].tolist() == [90.0, "Put", "Deribit mark", 0.9]
    surface, markers = make_iv_surface_figure(frame, iv_source="Exchange mark").data
    assert markers.name == "Deribit mark IV"
    assert "Surface value: Deribit mark" in markers.text[0]
    assert "Surface value: Interpolated" in surface.text[0][1]

    quote = make_iv_surface_figure(frame, iv_source="Quote midpoint").data[1]
    assert quote.name == "Observed IV"
    assert "Surface value: Observed" in quote.text[0]


def test_surface_hover_text_is_aligned_on_a_nonsquare_grid():
    frame = surface_to_long_frame(
        [[.21, .22, .23, .24], [.31, .32, .33, .34]],
        [.5, .25], [110, 90, 100, 120], 100,
        source_grid=[["call", "put", "put", "call"],
                     ["call", "put", "put", "call"]],
        forward_prices=[100] * 2,
    ).sample(frac=1, random_state=4)
    trace = make_iv_surface_figure(frame).data[0]
    assert np.asarray(trace.text).shape == (2, 4)
    assert "Strike: $90<br>IV from: Put" in trace.text[0][0]
    assert "Strike: $120<br>IV from: Call" in trace.text[0][3]
    assert "Strike: $100<br>IV from: Put" in trace.text[1][1]
    assert "Time to expiry: 91.25 days" in trace.text[0][3]
    assert "IV: 34.00%" in trace.text[0][3]
    assert trace.hovertemplate is None
    assert trace.hoverinfo == "text"
    serialized = json.loads(trace.to_json())
    assert len(serialized["text"]) == 2
    assert len(serialized["text"][0]) == 4
    assert "Strike: $120" in serialized["text"][1][3]


def test_make_smile_figure_filters_and_sorts_without_changing_iv_values():
    figure = make_smile_figure(_long_frame(), selected_expiries=[0.5])

    assert isinstance(figure, go.Figure)
    assert len(figure.data) == 1
    trace = figure.data[0]
    assert trace.name == "tau=0.5"
    assert trace.x.tolist() == [0.9, 1.1]
    assert np.isnan(trace.y[0])
    assert trace.y[1] == 0.20
    assert trace.customdata.tolist() == [90.0, 110.0]
    assert trace.connectgaps is False
    assert figure.layout.yaxis.tickformat == ".0%"
    assert len(figure.layout.shapes) == 1
    assert figure.layout.shapes[0].x0 == 1.0
    assert figure.layout.shapes[0].x1 == 1.0


def test_make_smile_figure_orders_all_expiries_ascending():
    figure = make_smile_figure(_long_frame())

    assert [trace.name for trace in figure.data] == ["tau=0.25", "tau=0.5"]
    assert all(trace.connectgaps is False for trace in figure.data)


def test_smile_axis_fits_selected_observations_without_removing_gaps():
    frame = surface_to_long_frame(
        [[np.nan, .4, np.nan, .5, np.nan], [.6, np.nan, np.nan, np.nan, .7]],
        [.25, .5], [10, 90, 100, 110, 400], 100,
        forward_prices=[100] * 2,
    )
    figure = make_smile_figure(frame, selected_expiries=[.25])
    shown = 10 ** np.asarray(figure.layout.xaxis.range)
    assert shown.tolist() == pytest.approx([.891, 1.111], abs=1e-3)
    assert len(figure.data[0].x) == 5
    np.testing.assert_allclose(figure.data[0].y, frame.iloc[:5]["iv"], equal_nan=True)
    assert figure.data[0].connectgaps is False
    assert figure.layout.legend.orientation == "h"
    assert figure.layout.height == 430
    all_expiries = make_smile_figure(frame)
    selected_later = make_smile_figure(frame, selected_expiries=[.5])
    assert selected_later.data[0].line.color == all_expiries.data[1].line.color


@pytest.mark.parametrize("values", [[np.nan, np.nan], [.4, np.nan]])
def test_smile_axis_handles_missing_or_single_observation(values):
    frame = surface_to_long_frame([values], [.25], [100, 400], 100, forward_prices=[100] * 1)
    figure = make_smile_figure(frame)
    expected = [.8, 1.2] if np.isnan(values).all() else [1 / 1.01, 1.01]
    shown = 10 ** np.asarray(figure.layout.xaxis.range)
    assert shown.tolist() == pytest.approx(expected)


def test_make_atm_term_structure_figure_keeps_gap_and_hover_fields():
    atm_frame = atm_term_structure_frame(
        pd.DataFrame(
            {
                "tau": [0.5, 0.25],
                "strike": [120, 100],
                "iv": [0.30, np.nan],
                "forward_price": [100.0, 100.0],
                "moneyness": [1.20, 1.0],
            }
        )
    )

    figure = make_atm_term_structure_figure(atm_frame)

    assert isinstance(figure, go.Figure)
    trace = figure.data[0]
    assert trace.x.tolist() == [0.25, 0.5]
    assert np.isnan(trace.y).all()
    assert trace.connectgaps is False
    assert np.asarray(trace.customdata).shape == (2, 4)
    assert "Time to expiry: 91.25 days" in trace.text[0]
    for label in ["ATM IV", "Below forward", "At or above forward",
                  "Bracket width", "Status"]:
        assert label in trace.hovertemplate
    assert figure.layout.yaxis.tickformat == ".0%"


def test_figures_use_date_labels_and_tau_fallback_without_moving_coordinates():
    long_frame = surface_to_long_frame(
        np.array([[0.20, np.nan], [0.25, 0.30]]),
        expiries=[0.5, 0.25],
        strikes=[110, 90],
        spot_price=100,
        expiry_datetimes=["2026-07-01T08:00:00Z", None],
        forward_prices=[100] * 2,
    )

    heatmap = make_iv_heatmap(long_frame)
    heatmap_trace = heatmap.data[0]
    assert list(heatmap.layout.yaxis.tickvals) == [0.25, 0.5]
    assert list(heatmap.layout.yaxis.ticktext) == ["tau=0.25", "2026-07-01"]
    assert np.isnan(_stack(heatmap, "z")[1, 0])
    assert heatmap_trace.connectgaps is False

    smiles = make_smile_figure(long_frame)
    assert [trace.name for trace in smiles.data] == [
        "tau=0.25",
        "2026-07-01",
    ]
    assert [trace.meta for trace in smiles.data] == [0.25, 0.5]
    assert all("Time to expiry" in trace.text[0] for trace in smiles.data)
    assert all(trace.connectgaps is False for trace in smiles.data)

    selected = make_smile_figure(long_frame, selected_expiries=[0.5])
    assert len(selected.data) == 1
    assert selected.data[0].name == "2026-07-01"
    assert selected.data[0].x.tolist() == [0.9, 1.1]
    assert np.isnan(selected.data[0].y[0])
    assert selected.data[0].y[1] == 0.20

    atm = make_atm_term_structure_figure(atm_term_structure_frame(long_frame))
    atm_trace = atm.data[0]
    assert atm_trace.x.tolist() == [0.25, 0.5]
    assert list(atm.layout.xaxis.tickvals) == [0.25, 0.5]
    assert list(atm.layout.xaxis.ticktext) == ["tau=0.25", "2026-07-01"]
    assert np.isfinite(atm_trace.y[0]) and np.isnan(atm_trace.y[1])
    assert atm_trace.connectgaps is False


def test_all_views_share_source_expiry_and_frozen_maturity_hover():
    frame = surface_to_long_frame(
        [[.21, .22, np.nan], [.31, .32, .33]],
        [.5, .25], [90, 100, 110], 100,
        expiry_datetimes=['2027-03-26T01:00:00-07:00', None],
        forward_prices=[100] * 2,
    ).sample(frac=1, random_state=7)
    maturities = [
        'Expiry (UTC): Unavailable<br>Time to expiry: 91.25 days',
        'Expiry (UTC): 2027-03-26<br>Time to expiry: 182.50 days',
    ]
    expected = [maturity + '<br>Forward: $100.00' for maturity in maturities]
    for categorical in [False, True]:
        figure = make_iv_heatmap(frame, equal_expiry_spacing=categorical)
        text = _stack(figure, "text")
        assert text.shape == (2, 3)
        assert text[:, 0].tolist() == expected
        assert all('%{text}' in trace.hovertemplate for trace in figure.data)
    surface = make_iv_surface_figure(frame)
    for index, maturity in enumerate(expected):
        assert all(text.startswith(maturity + '<br>') for text in surface.data[0].text[index])
    points = frame.loc[np.isfinite(frame['iv'])]
    assert all(
        text.startswith(expected[int(tau == .5)] + '<br>')
        for text, tau in zip(surface.data[1].text, points['tau'])
    )
    for trace, maturity in zip(make_smile_figure(frame).data, expected):
        assert list(trace.text) == [maturity] * 3
    atm = make_atm_term_structure_figure(atm_term_structure_frame(frame)).data[0]
    assert list(atm.text) == expected
    assert list(atm.x) == [.25, .5]


def test_surface_mesh_and_observed_markers_share_identical_hover_for_same_quote():
    frame = _with_filled_gap(surface_to_long_frame(
        [[.30, np.nan, .50], [.25, .35, .45]],
        [.25, .5], [90, 100, 110], 100,
        expiry_datetimes=['2026-06-01', '2026-09-01'],
        source_grid=[['put', 'missing', 'call'], ['put', 'put', 'call']],
        forward_prices=[100] * 2,
    )).sample(frac=1, random_state=6)
    surface, markers = make_iv_surface_figure(frame).data
    taus, moneyness = list(surface.y), np.asarray(surface.x)
    for x, tau, text, lifted_iv, custom in zip(
        markers.x, markers.y, markers.text, markers.z, markers.customdata,
    ):
        assert text == surface.text[taus.index(tau)][
            list(moneyness[taus.index(tau)]).index(x)
        ]
        assert f'IV: {float(custom[2]):.2%}' in text
        assert lifted_iv > float(custom[2])
    assert 'Surface value: Interpolated' in surface.text[0][1]
    assert 'Value source: 2D linear total variance' in surface.text[0][1]


@pytest.mark.parametrize("with_source", [False, True])
def test_all_chart_strike_labels_preserve_fractions_and_numeric_data(with_source):
    frame = surface_to_long_frame(
        [[.20, .21], [np.nan, .22]], [.25, .5], [82000, 82000.25], 82000,
        source_grid=(
            [["put", "call"], ["missing", "call"]]
            if with_source else None
        ),
        forward_prices=[82000] * 2,
    ).sample(frac=1, random_state=9)
    original = frame.copy(deep=True)
    labels = ["$82,000", "$82,000.25"]
    figure = make_iv_heatmap(frame)
    assert _stack(figure, "hovertext").tolist() == [labels, labels]
    assert [json.loads(t.to_json())["hovertext"] for t in figure.data] == [
        [labels], [labels]
    ]
    strikes = _stack(figure, "customdata")[:, :, 0]
    np.testing.assert_array_equal(strikes.astype(float), [[82000, 82000.25]] * 2)
    assert "Strike: %{hovertext}" in figure.data[0].hovertemplate
    for trace in make_smile_figure(frame).data:
        assert list(trace.hovertext) == labels
        assert "Strike: %{hovertext}" in trace.hovertemplate
        numeric = np.asarray(trace.customdata)
        if with_source:
            numeric = numeric[:, 0]
        np.testing.assert_array_equal(numeric.astype(float), [82000, 82000.25])
    surface, markers = make_iv_surface_figure(frame).data
    for row in surface.text:
        for label, text in zip(labels, row):
            assert f"Strike: {label}<br>" in text
    for custom, text in zip(markers.customdata, markers.text):
        label = labels[int(float(custom[0]) == 82000.25)]
        assert f"Strike: {label}<br>" in text
    atm = make_atm_term_structure_figure(atm_term_structure_frame(frame)).data[0]
    assert np.asarray(atm.customdata)[:, 1].tolist() == [
        "$82,000 at 20.00%", "$82,000.25 at 22.00%",
    ]
    assert np.isnan(_stack(figure, "z")[1, 0])
    pd.testing.assert_frame_equal(frame, original)


def test_iv_hovers_use_reader_words():
    frame = surface_to_long_frame(
        [[.21, .22, .23], [.31, .32, .33]],
        [.5, .25], [81_000, 82_000, 83_500.5], 82_000,
        source_grid=[["put", "put", "call"],
                     ["put", "call", "missing"]],
        expiry_datetimes=["2027-03-26T08:00:00Z", "2026-12-25T08:00:00Z"],
        forward_prices=[82_000] * 2,
    )
    smile = make_smile_figure(frame, selected_expiries=[.25]).data[0]
    assert list(smile.hovertext) == ["$81,000", "$82,000", "$83,500.5"]
    assert "Strike: %{hovertext}" in smile.hovertemplate
    assert smile.customdata[:, 1].tolist() == [
        "Put", "Call", "No IV",
    ]
    assert smile.text[0] == (
        "Expiry (UTC): 2026-12-25<br>Time to expiry: 91.25 days<br>Forward: $82,000.00"
    )
    heatmap = _stack(make_iv_heatmap(frame), "customdata")
    assert heatmap[1, :, 1].tolist() == [
        "Put", "Put", "Call",
    ]
    surface = make_iv_surface_figure(frame).data[0]
    texts = " ".join(np.asarray(surface.text).reshape(-1))
    for code in ["fallback", "tau"]:
        assert code not in texts
    assert "Strike: $83,500.5" in texts
    atm = make_atm_term_structure_figure(atm_term_structure_frame(frame)).data[0]
    assert "tau" not in " ".join(atm.text)


def _band_segments(trace):
    """Split a band polygon trace into its closed shapes at the gaps."""
    segments, current = [], []
    for x, y in zip(trace.x, trace.y):
        if x is None or y is None or not np.isfinite(x) or not np.isfinite(y):
            if current:
                segments.append(current)
            current = []
        else:
            current.append((x, y))
    if current:
        segments.append(current)
    return segments


def test_smile_band_shades_only_strikes_with_both_edges():
    # Ask edges at every strike; bid edges missing at 1.0 and 1.3 (the 2026-10-16 case).
    frame = surface_to_long_frame(
        [[.50, .45, .40, .42, .44]], [.25], [90, 100, 110, 120, 130], 100,
        forward_prices=[100] * 1,
    ).assign(
        band_low=[.48, np.nan, .38, .40, np.nan],
        band_high=[.52, .47, .42, .44, .46],
    )
    figure = make_smile_figure(frame)
    band, bars = [trace for trace in figure.data if trace.mode != "lines+markers"]
    assert band.fill == "toself"
    shapes = [sorted({x for x, _ in segment}) for segment in _band_segments(band)]
    assert shapes == [[pytest.approx(1.1), pytest.approx(1.2)]]
    upper_and_lower = sorted(y for _, y in _band_segments(band)[0])
    assert upper_and_lower == pytest.approx([.38, .40, .42, .44])
    # 0.9 has both edges but no neighbour with them: a bar, not a zero-width shape.
    assert _band_segments(bars) == [
        [(pytest.approx(0.9), .48), (pytest.approx(0.9), .52)]
    ]
    assert bars.fill != "toself" and bars.legendgroup == band.legendgroup


def _wide_frame():
    """Two expiries listed from K/S 0.5 to 2.0, as in the Wide range."""
    return surface_to_long_frame(
        [[0.60, 0.50, 0.45, 0.40, 0.42, 0.48, 0.55],
         [0.55, 0.47, 0.43, 0.39, 0.41, 0.45, 0.50]],
        [0.25, 0.5], [50, 70, 85, 100, 120, 150, 200], 100,
        forward_prices=[100] * 2,
    )


def _log_position(value):
    return np.log10(value)


def test_heatmap_draws_moneyness_on_a_log_axis_with_ks_ticks():
    frame = _wide_frame()
    figure = make_iv_heatmap(frame)
    xaxis = figure.layout.xaxis

    assert xaxis.type == "log"
    assert xaxis.title.text == "K / F (log scale)"
    assert list(xaxis.tickvals) == pytest.approx([0.5, 2 / 3, 0.8, 1, 1.25, 1.5, 2])
    assert list(xaxis.ticktext) == ["0.5", "0.67", "0.8", "1", "1.25", "1.5", "2"]
    centres = _stack(figure, "customdata")[:, :, -1].astype(float)
    assert centres[0].tolist() == [0.5, 0.7, 0.85, 1.0, 1.2, 1.5, 2.0]
    assert "K / F: %{customdata[1]:.4f}" in figure.data[0].hovertemplate
    assert "Strike" in figure.data[0].hovertemplate


def test_3d_surface_draws_moneyness_on_a_log_axis_with_ks_ticks():
    frame = _wide_frame()
    for figure in (
        make_iv_surface_figure(frame),
        make_iv_surface_figure(frame, compact_layout=True),
    ):
        xaxis = figure.layout.scene.xaxis
        assert xaxis.type == "log"
        assert xaxis.title.text == "K / F (log scale)"
        assert list(xaxis.tickvals) == pytest.approx(
            [0.5, 2 / 3, 0.8, 1, 1.25, 1.5, 2]
        )
        assert list(xaxis.ticktext) == ["0.5", "0.67", "0.8", "1", "1.25", "1.5", "2"]
        assert np.asarray(figure.data[0].x)[0].tolist() == [
            0.5, 0.7, 0.85, 1.0, 1.2, 1.5, 2.0
        ]
        assert figure.data[1].x.tolist() == frame["moneyness"].tolist()
        assert "K / F: 0.5000" in figure.data[0].text[0][0]
        assert "Strike: $50" in figure.data[0].text[0][0]


def test_smile_draws_moneyness_on_a_log_axis_with_equal_wings():
    figure = make_smile_figure(_wide_frame(), selected_expiries=[0.25])
    xaxis = figure.layout.xaxis

    assert xaxis.type == "log"
    assert xaxis.title.text == "K / F (log scale)"
    # A log axis range is in log10 units; observations 0.5 to 2.0 are padded
    # equally on both sides, so 0.5 and 2 sit at equal distances from 1.
    lower, upper = xaxis.range
    assert lower < _log_position(0.5) and upper > _log_position(2.0)
    assert lower == pytest.approx(-upper)
    assert list(xaxis.tickvals) == pytest.approx([0.5, 2 / 3, 0.8, 1, 1.25, 1.5, 2])
    assert list(xaxis.ticktext) == ["0.5", "0.67", "0.8", "1", "1.25", "1.5", "2"]
    assert figure.data[0].x.tolist() == [0.5, 0.7, 0.85, 1.0, 1.2, 1.5, 2.0]
    assert "K / F: %{x:.4f}" in figure.data[0].hovertemplate
    # Shapes take K/S positions on a log axis, unlike the log10 axis range.
    spot_line = figure.layout.shapes[0]
    assert spot_line.x0 == spot_line.x1 == 1.0


@pytest.mark.parametrize(
    ("strikes", "expected_labels"),
    [
        # Core (0.8–1.2): a narrow range steps by 0.1 around 1.
        ([80, 90, 100, 110, 120], ["0.8", "0.9", "1", "1.1", "1.2"]),
        # All listed on the frozen snapshot spans about K/S 0.243–3.04.
        (
            [24.3, 50, 100, 200, 304],
            ["0.25", "0.33", "0.5", "0.67", "0.8", "1", "1.25", "1.5", "2", "3"],
        ),
    ],
)
def test_3d_ticks_stay_inside_core_and_all_listed_ranges(
    strikes, expected_labels,
):
    frame = surface_to_long_frame([[0.4] * len(strikes)], [0.25], strikes, 100, forward_prices=[100] * 1)
    xaxis = make_iv_surface_figure(frame).layout.scene.xaxis

    assert list(xaxis.ticktext) == expected_labels
    assert min(xaxis.tickvals) >= min(strikes) / 100
    assert max(xaxis.tickvals) <= max(strikes) / 100


def test_heatmap_axis_reaches_past_its_range_only_to_show_end_cells_whole():
    # Core's lowest and highest grid columns sit just inside 0.8 and 1.2,
    # but their cells reach past them. Plotly centres cells in log space.
    frame = surface_to_long_frame(
        [[0.4] * 5], [0.25], [80.5, 90, 100, 110, 119.5], 100,
        forward_prices=[100] * 1,
    )
    xaxis = make_iv_heatmap(frame, moneyness_range=(0.8, 1.2)).layout.xaxis

    lower_edge = 0.805 / np.sqrt(0.90 / 0.805)
    upper_edge = 1.195 * np.sqrt(1.195 / 1.10)
    assert list(xaxis.range) == pytest.approx(
        [_log_position(lower_edge), _log_position(upper_edge)]
    )
    assert list(xaxis.ticktext) == ["0.8", "0.9", "1", "1.1", "1.2"]


def test_heatmap_axis_ignores_blank_cells_beyond_its_range():
    # Blank cells at 0.70 and 1.30 stay in the trace but must not widen the
    # axis; only the cells inside 0.8-1.2 set its outer edges.
    frame = surface_to_long_frame(
        [[np.nan, 0.4, 0.4, 0.4, 0.4, 0.4, np.nan]], [0.25],
        [70, 80.5, 90, 100, 110, 119.5, 130], 100,
        forward_prices=[100],
    )
    xaxis = make_iv_heatmap(frame, moneyness_range=(0.8, 1.2)).layout.xaxis

    lower_edge = np.sqrt(0.70 * 0.805)
    upper_edge = np.sqrt(1.195 * 1.30)
    low, high = 10 ** xaxis.range[0], 10 ** xaxis.range[1]
    assert low >= lower_edge - 1e-9 and high <= upper_edge + 1e-9
    assert low == pytest.approx(lower_edge)
    assert high == pytest.approx(upper_edge)


def test_heatmap_and_3d_span_a_range_wider_than_their_cells_with_its_ticks():
    # Wide's grid on the frozen snapshot runs from about 0.55 to 1.95.
    frame = surface_to_long_frame(
        [[0.4] * 5], [0.25], [55, 58, 100, 190, 195], 100,
        forward_prices=[100] * 1,
    )
    heatmap = make_iv_heatmap(frame, moneyness_range=(0.5, 2.0)).layout.xaxis
    scene = make_iv_surface_figure(
        frame, moneyness_range=(0.5, 2.0)
    ).layout.scene.xaxis

    wide = [_log_position(0.5), _log_position(2.0)]
    assert list(heatmap.range) == pytest.approx(wide)
    assert list(scene.range) == pytest.approx(wide)
    labels = ["0.5", "0.67", "0.8", "1", "1.25", "1.5", "2"]
    assert list(heatmap.ticktext) == list(scene.ticktext) == labels


def _ragged_frame():
    """Two expiries with forwards 100 and 104, so the same strikes sit at
    different K/F."""
    return surface_to_long_frame(
        [[0.30, 0.25, 0.28], [0.35, 0.33, np.nan]],
        [0.25, 0.5], [90, 100, 110], 100,
        forward_prices=[100, 104],
    )


def test_every_iv_chart_hover_reports_k_over_f_and_the_forward():
    frame = _ragged_frame()
    heatmap = make_iv_heatmap(frame)
    for trace, forward in zip(heatmap.data, ["$100.00", "$104.00"]):
        assert "K / F: %{customdata[" in trace.hovertemplate
        assert all(f"<br>Forward: {forward}" in text for text in trace.text[0])
    customdata = _stack(heatmap, "customdata")
    np.testing.assert_allclose(
        customdata[:, :, -1].astype(float),
        customdata[:, :, 0].astype(float) / np.array([[100.0], [104.0]]),
    )
    surface, markers = make_iv_surface_figure(frame).data
    assert "K / F: 0.8654<br>" in surface.text[1][0]
    assert "Forward: $104.00" in surface.text[1][0]
    assert all("Forward: $" in text for text in markers.text)
    for trace, forward in zip(make_smile_figure(frame).data, ["$100.00", "$104.00"]):
        assert "K / F: %{x:.4f}" in trace.hovertemplate
        assert all(text.endswith(f"<br>Forward: {forward}") for text in trace.text)


def test_an_expiry_without_a_forward_is_left_off_every_moneyness_chart():
    frame = surface_to_long_frame(
        [[0.30, 0.25, 0.28], [0.40, 0.40, 0.40], [0.35, 0.33, np.nan]],
        [0.25, 0.4, 0.5], [90, 100, 110], 100,
        forward_prices=[100, np.nan, 104],
    )
    heatmap = make_iv_heatmap(frame, equal_expiry_spacing=True)
    assert len(heatmap.data) == 2
    assert len(heatmap.layout.yaxis.tickvals) == 2
    surface, markers = make_iv_surface_figure(frame).data
    assert list(surface.y) == [0.25, 0.5]
    assert 0.4 not in list(markers.y)
    smiles = make_smile_figure(frame)
    assert [trace.meta for trace in smiles.data] == [0.25, 0.5]
    assert make_smile_figure(frame, selected_expiries=[0.4]).data == ()


@pytest.mark.parametrize("equal_spacing", [False, True])
def test_heatmap_draws_one_trace_per_expiry_on_one_colour_axis(equal_spacing):
    figure = make_iv_heatmap(_ragged_frame(), equal_expiry_spacing=equal_spacing)

    assert len(figure.data) == 2
    assert {trace.coloraxis for trace in figure.data} == {"coloraxis"}
    assert all(trace.showscale is not True for trace in figure.data)
    assert figure.layout.coloraxis.colorbar.title.text == "IV"
    for trace, forward in zip(figure.data, [100.0, 104.0]):
        assert np.asarray(trace.z).shape == (1, 3)
        edges = np.asarray(trace.x, dtype=float)
        centres = np.asarray(trace.customdata)[0, :, -1].astype(float)
        np.testing.assert_allclose(centres, np.array([90, 100, 110]) / forward)
        assert len(edges) == 4
        # Inner edges sit at log midpoints between neighbouring centres.
        assert edges[0] < centres[0] and edges[-1] > centres[-1]
        np.testing.assert_allclose(edges[1:-1], np.sqrt(centres[:-1] * centres[1:]))
        assert len(trace.y) == 2
        assert "K / F: %{customdata[" in trace.hovertemplate
        assert "%{x" not in trace.hovertemplate


def test_heatmap_row_edges_are_tau_midpoints_or_integer_positions():
    taus = make_iv_heatmap(_ragged_frame())
    np.testing.assert_allclose(taus.data[0].y, [0.125, 0.375])
    np.testing.assert_allclose(taus.data[1].y, [0.375, 0.625])
    assert list(taus.layout.yaxis.tickvals) == [0.25, 0.5]

    equal = make_iv_heatmap(_ragged_frame(), equal_expiry_spacing=True)
    np.testing.assert_allclose(equal.data[0].y, [-0.5, 0.5])
    np.testing.assert_allclose(equal.data[1].y, [0.5, 1.5])
    assert equal.layout.yaxis.type != "category"
    assert list(equal.layout.yaxis.tickvals) == [0, 1]
    assert len(equal.layout.yaxis.ticktext) == 2


def test_3d_surface_x_is_a_per_cell_moneyness_matrix():
    figure = make_iv_surface_figure(_ragged_frame())
    surface, markers = figure.data
    x = np.asarray(surface.x, dtype=float)

    assert x.shape == (2, 3) and np.isfinite(x).all()
    np.testing.assert_allclose(x[0], np.array([90, 100, 110]) / 100.0)
    np.testing.assert_allclose(x[1], np.array([90, 100, 110]) / 104.0)
    expected = sorted(x[0].tolist() + x[1][:2].tolist())
    assert sorted(np.asarray(markers.x, dtype=float).tolist()) == pytest.approx(
        expected
    )


def test_a_cell_missing_from_a_row_keeps_its_own_moneyness_position():
    frame = _ragged_frame()
    frame = frame[~((frame["tau"] == 0.5) & (frame["strike"] == 110))]
    x = np.asarray(make_iv_surface_figure(frame).data[0].x, dtype=float)

    assert np.isfinite(x).all()
    assert x[1, 2] == pytest.approx(110 / 104.0)


def test_expiry_label_marks_only_expiries_under_one_day():
    stamp = "2026-10-16T08:00:00Z"
    one_day = 1 / DAYS_PER_YEAR
    assert expiry_label(one_day, stamp) == "2026-10-16"
    assert expiry_label(np.nextafter(one_day, 0), stamp) == "2026-10-16 <1d"
    assert expiry_label(0.002) == "tau=0.002 <1d"
    assert expiry_label(0.25) == "tau=0.25"


def _sub_day_frame():
    return surface_to_long_frame(
        [[0.30, 0.25, 0.28], [0.35, 0.33, 0.34]],
        [0.5 / DAYS_PER_YEAR, 0.25], [90, 100, 110], 100,
        expiry_datetimes=["2026-10-16T08:00:00Z", "2027-01-29T08:00:00Z"],
        forward_prices=[100, 101],
    )


def test_a_sub_day_expiry_carries_the_mark_in_ticks_legend_and_hover():
    frame = _sub_day_frame()
    heatmap = make_iv_heatmap(frame)
    assert list(heatmap.layout.yaxis.ticktext) == ["2026-10-16 <1d", "2027-01-29"]
    assert "Expiry (UTC): 2026-10-16 <1d<br>" in heatmap.data[0].text[0][0]
    assert "<1d" not in heatmap.data[1].text[0][0]
    smiles = make_smile_figure(frame)
    assert [trace.name for trace in smiles.data] == ["2026-10-16 <1d", "2027-01-29"]
    assert "Expiry (UTC): 2026-10-16 <1d<br>" in smiles.data[0].text[0]
    surface = make_iv_surface_figure(frame)
    assert "<1d" in surface.layout.scene.yaxis.ticktext[0]
    atm = make_atm_term_structure_figure(atm_term_structure_frame(frame))
    assert list(atm.layout.xaxis.ticktext) == ["2026-10-16 <1d", "2027-01-29"]
    assert "Expiry (UTC): 2026-10-16 <1d<br>" in atm.data[-1].text[0]


def test_a_sub_day_expiry_is_a_hollow_marker_on_the_atm_term_structure():
    figure = make_atm_term_structure_figure(atm_term_structure_frame(_sub_day_frame()))
    hollow, line = figure.data[-2:]
    assert hollow.marker.symbol == "circle-open"
    assert hollow.x.tolist() == [0.5 / DAYS_PER_YEAR]
    assert hollow.hoverinfo == "skip" and hollow.showlegend is False
    # The line keeps one filled marker style; its sub-day point is hidden
    # under the hollow one so the legend icon stays filled.
    assert line.marker.symbol is None
    assert list(line.marker.opacity) == [0.0, 1.0]
