# MIRA Money — Fund & Market Dashboard

## What it shows
1. **Our Funds** — trailing returns (MTD, YTD, 1M, 3M, 6M, 1Y, 3Y, 5Y), grouped by category, for the funds you've selected.
2. **Indices** — same trailing return metrics for Nifty 50 TRI, Nifty 500 TRI, Smallcap 250 TRI, Midcap 150 TRI, Sensex TRI (same benchmarks as your existing dashboard).
3. **Watchlist** — same format as "Our Funds," for funds you're tracking but haven't selected yet.
4. **Macro Factors** — Current / 1M ago / 3M ago / 6M ago / 1Y ago levels + % change for:
   - Nifty 50 PE
   - India 10Y G-Sec yield
   - US 10Y Treasury yield
   - USD/INR
   - Gold (GOLDBEES ETF, ₹)
   - Silver (SILVERBEES ETF, ₹)
   - Nifty 50 — 50-day moving average
   - Nifty 50 — 200-day moving average

All tables use the same red→yellow→green heatmap coloring as your existing portfolio dashboard.

## Google Sheet setup
Create one Google Sheet with three tabs. Share it as **"Anyone with the link can view."**

**`Funds` tab**
| Scheme Code | Category |
|---|---|
| 120503 | Large Cap |
| 118989 | Flexi Cap |
| 125354 | Debt |

**`Watchlist` tab** — same two columns, any funds you're monitoring but haven't added yet.

**`Macro` tab** — this one you update manually (weekly is fine), since there's no reliable free public API for Nifty PE or the India 10Y G-Sec yield:
| Date | Nifty50 PE | India 10Y Gsec |
|---|---|---|
| 01/07/2026 | 22.4 | 6.85 |
| 24/06/2026 | 22.1 | 6.88 |

Everything else (fund NAVs, indices, US 10Y yield, USD/INR, gold, silver, Nifty 50 price for the moving averages) is pulled live — no manual updates needed.

## Running locally
```bash
pip install -r requirements.txt
streamlit run mira_dashboard.py
```
On first run, paste your Google Sheet ID into the sidebar (the long string in the sheet's URL, between `/d/` and `/edit`).

## Deploying (Streamlit Community Cloud)
1. Push `mira_dashboard.py` and `requirements.txt` to a GitHub repo.
2. On [share.streamlit.io](https://share.streamlit.io), create a new app pointing at that repo/file.
3. In the app's **Settings → Secrets**, add:
   ```toml
   GOOGLE_SHEET_ID = "your-sheet-id-here"
   ```
   This pre-fills the sidebar so you don't have to paste it every time — you can still override it in the sidebar if needed.

## Notes
- Gold/Silver use the GOLDBEES/SILVERBEES ETF NAVs (NSE, in ₹) as an India-relevant proxy — swap the tickers in `MACRO_FACTORS` if you'd rather use USD spot prices (`GC=F`, `SI=F`).
- `^TNX` (US 10Y Treasury) from Yahoo Finance is quoted at 10x the actual yield, so the script divides it by 10.
- Click **"🔄 Refresh Dashboard"** in the sidebar any time to clear the cache and pull fresh data (NAVs/macro data are otherwise cached for 1 hour).
