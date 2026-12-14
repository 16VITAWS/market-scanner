# 16VITAWS AI - universe upgrade (v2.9.0)

What was added to the existing project (nothing was removed):

* **All Sectors** (portal) - `engine/nse_lists.py`, `engine/sectors.py` -> `api/sectors.json`. Constituents are fetched from NSE every evening run (official sector index lists, else the Nifty 500 industry column); nothing is typed in by hand.
* **F&O Stock Master** (portal) - `engine/fno.py` -> `api/fno_master.json`, `api/fno_chain/<SYMBOL>.json`. Eligible stocks and lot sizes come from NSE's current lot list on every run; additions, removals and lot changes are listed.
* **Automatic paper trading**: equity (unchanged) and new F&O stock CALL/PUT account `IN-FNO-OPT` (`engine/fno_paper.py`). Entries only with real same-day NSE end-of-day option premiums. Separate accounts; no broker code is reachable from paper code.
* **Manual paper trading** (portal, `docs/universe.js`): chart, equity/CALL/PUT, expiry+strike, stop-loss line, RR 1:2/1:3/1:4/custom, saved next-session setups, replay (equity). Stored in this browser only.
* **Daily Performance** (portal): six separate reports (auto equity, auto options, manual equity, manual options, real equity, real options) with separate strategy rankings. Never combined.
* **Real-trading authorisation** (`runner/vision_live.py`, `LiveAuth`): EQUITY and OPTIONS are two separate switches, DISABLED by default, enabled only on the runner's own screen on your laptop, with typed confirmation, risk acknowledgement, strategy and limits; expire at midnight IST; re-checked on every order; kill switch revokes both, cancels pending real orders and lists positions still open at the broker (it does not close them).
* **Mode strip** on every portal screen: `PAPER MODE - ACTIVE. LIVE EQUITY - DISABLED. LIVE OPTIONS - DISABLED.`

Honest limits: NSE downloads could not be exercised from the build sandbox (tests use synthetic files in NSE's layout) - the first evening run reports each list as FETCHED / CACHED / UNAVAILABLE. Free data has no historical option premiums, so options replay is not offered. Costs in manual paper trading are estimates.
