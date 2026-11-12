# Crypto options analytics

Analytics on a Deribit BTC options snapshot: open interest, gamma exposure and
implied volatility.

## Language

**Spot**:
The Deribit BTC index price at capture. It converts BTC amounts to USD and
anchors gamma exposure and the open-interest strike window.
_Avoid_: underlying price

**Forward**:
The price for BTC delivered at an expiry, one value per expiry. A 1-year
forward sits about 5% above spot.
_Avoid_: underlying price, futures price

**Moneyness**:
A strike's position relative to its expiry's forward, `K / F`. A moneyness of
1.25 is a strike 25% above the forward.
_Avoid_: spot moneyness, strike ratio

**Log-moneyness**:
The natural log of moneyness, `ln(K / F)`. A strike at half the forward and
one at twice the forward are the same distance from it in log-moneyness.
_Avoid_: log-strike

**Moneyness range**:
The named moneyness window the IV surface shows: Core (0.8–1.2), Wide
(0.5–2.0) or All listed (every strike listed in the snapshot).
_Avoid_: strike range (that is the open-interest chart's USD window)

**OTM IV**:
The implied volatility of the out-of-the-money option at each strike: the put
below the forward, the call at or above it.
_Avoid_: Combined IV

**ATM IV**:
The implied volatility at the forward (`K = F`) of an expiry.
_Avoid_: ATM proxy, nearest-strike IV

**Sub-day expiry**:
An expiry less than one day from capture. It stays on every chart with a
`<1d` mark.
_Avoid_: 0DTE
