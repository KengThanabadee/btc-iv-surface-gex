# 06: AGENTS.md, README and images on the forward basis

**What to build:** AGENTS.md defines the forward (median `underlying_price` per expiry), states that moneyness is `K / F`, says OTM IV and ATM IV follow the guide, and keeps spot's remaining roles. README highlights mention the forward basis; alt text and the module table use K/F, OTM IV and ATM IV. The README images in `docs/images/` are re-captured so their axes read "K / F (log scale)". The guide is checked end to end for any spot-moneyness, Combined or proxy wording left by tickets 02–05. See `../spec.md` (Implementation Decisions: Docs, Labels).

**Blocked by:** 02, 03, 04, 05

**Status:** ready-for-agent

- [ ] AGENTS.md, README and the guide describe moneyness as K/F, OTM IV and ATM IV, and spot's remaining roles.
- [ ] `docs/images/` re-captured in dark and light and viewed.
- [ ] Lint and tests pass.
