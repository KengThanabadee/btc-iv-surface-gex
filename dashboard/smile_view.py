"""IV smiles: observed OTM IV by strike for the chosen expiries."""

import numpy as np
import streamlit as st

from options_analytics import visualization

from dashboard.band_note import BAND_CAPTION, band_expander, otm_iv_name
from dashboard.settings import smile_key
from dashboard.state import widget_default


def smile_view(frame, snapshot_id, iv_source):
    expiry_labels = {
        row.tau: visualization.expiry_label(row.tau, row.expiry_datetime)
        for row in frame[["tau", "expiry_datetime"]]
        .dropna()
        .drop_duplicates("tau")
        .itertuples(index=False)
    }
    # An expiry without a forward has no K / F, so it has no smile to pick.
    available_expiries = sorted(frame.loc[frame["forward_price"].notna(), "tau"].unique())
    finite_expiries = [
        tau for tau in sorted(frame.loc[np.isfinite(frame["iv"]), "tau"].unique())
        if tau in available_expiries
    ]
    with st.popover("Select expiries"):
        st.caption("Expiry (UTC)")
        selected_expiries = [
            tau for tau in available_expiries
            if st.checkbox(
                expiry_labels.get(tau, visualization.expiry_label(tau)),
                value=widget_default(
                    smile_key(snapshot_id, tau),
                    tau in finite_expiries[:3],
                ) or False,
                key=smile_key(snapshot_id, tau),
            )
        ]
    if selected_expiries:
        st.plotly_chart(
            visualization.make_smile_figure(
                frame, selected_expiries=selected_expiries, iv_source=iv_source
            ),
            width="stretch",
        )
    else:
        st.info("Select an expiry to show its IV smile.")
    st.caption(
        f"{otm_iv_name(iv_source)} · all strikes · gaps preserved · "
        + BAND_CAPTION
    )
    band_expander()
