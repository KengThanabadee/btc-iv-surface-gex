"""ATM term structure: ATM IV, the IV at each expiry's forward, across expiries."""

import pandas as pd
import streamlit as st

from options_analytics import visualization
from options_analytics.surface_transforms import atm_term_structure_frame

from dashboard.band_note import BAND_CAPTION, band_expander, otm_iv_name


def term_structure_view(frame, iv_source):
    atm_frame = atm_term_structure_frame(frame)
    st.caption(
        f"ATM IV at each expiry's forward, from {otm_iv_name(iv_source)} · "
        "all expiries · "
        + (
            "sub-day expiries (<1d) draw as hollow markers · "
            if visualization.is_sub_day(atm_frame["tau"]).any() else ""
        )
        + BAND_CAPTION
    )
    st.plotly_chart(
        visualization.make_atm_term_structure_figure(atm_frame, iv_source=iv_source),
        width="stretch",
    )
    missing_count = int(atm_frame["iv"].isna().sum())
    if missing_count:
        st.info(
            f"{missing_count} expiries have no ATM IV and remain gaps. "
            "See ATM selection details below."
        )
    band_expander()
    with st.expander("ATM selection details"):
        st.caption(
            "ATM IV is the IV at the forward: total variance interpolated "
            "linearly in ln(K / F) between the nearest finite OTM IV strike "
            "below the forward and the nearest at or above it. Without a "
            "finite strike on both sides it stays missing. Bracket width is "
            "ln(upper / lower). Maturity spacing uses tau in years."
        )
        details = atm_frame.assign(expiry=[
            visualization.expiry_label(row.tau, getattr(row, "expiry_datetime", pd.NaT))
            for row in atm_frame.itertuples(index=False)
        ])
        details["status"] = details["status"].map(visualization.atm_status_label)
        st.dataframe(
            details.rename(columns={"expiry_datetime": "Expiry (UTC)"}),
            hide_index=True,
            width="stretch",
        )
