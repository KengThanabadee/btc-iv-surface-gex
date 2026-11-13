"""Caption pieces shared by the smile and ATM charts: the bid–ask shading and the IV name."""

import streamlit as st

from options_analytics import iv_source as iv_sources

BAND_CAPTION = "shading = bid–ask IV band, wider where quotes are wider"

BAND_NOTES = (
    "At each strike the band belongs to the same option the line uses, shown "
    "as \"IV from\" in the hover: the Put below the forward, the Call at or "
    "above it.",
    "The lower edge is the IV our solver implies from the best bid, the upper "
    "edge the IV from the best ask. Quote midpoint IV always sits between them.",
    "Width shows how far apart buyers and sellers are. A narrow band means the "
    "IV is well pinned by quotes; a wide band means the quotes leave the IV "
    "loose, so read the line there with caution.",
    "Where a strike's neighbours have no band, its band is a short vertical "
    "bar. Where the line continues with no shading, the bid or ask is missing "
    "or did not solve: short-dated far out-of-the-money contracts often have "
    "no bid, yet Exchange mark IV still exists there.",
    "Each edge is a single solved IV: the bid or ask of the option the line "
    "uses. It is a display band, not a tradable quote; Exchange mark IV comes "
    "from Deribit's own model and can sit outside it.",
)


def band_expander():
    with st.expander("Reading the bid–ask shading"):
        for note in BAND_NOTES:
            st.caption(note)


def otm_iv_name(iv_source):
    """Name the OTM IV a caption shows: Observed only for solved quotes."""
    name = f"{iv_source} OTM IV"
    if iv_sources.observed_label(iv_source) == "Observed":
        return f"Observed {name}"
    return name
