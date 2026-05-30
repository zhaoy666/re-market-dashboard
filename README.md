# Institutional RE Market Dashboard

A live dashboard tracking the institutional real-estate market environment — the rate/spread
backdrop, REIT performance vs. broad equities, and commercial-real-estate bank credit — on free
public data: the U.S. Treasury (yields, keyless), the Federal Reserve / FRED (mortgage, credit),
and Stooq (REIT/equity ETFs, keyless) — refreshed automatically.

Built by **Yun Yue Zhao, CPA** · part of [zhaoy666.github.io](https://zhaoy666.github.io)

## Panels
- **Rates & Spreads** — 2Y/10Y Treasury yields and the 10Y–2Y curve (from the U.S. Treasury, no key); 30Y mortgage and the Baa–10Y credit spread (from FRED).
- **REIT Performance** — Vanguard Real Estate ETF (VNQ) vs. SPDR S&P 500 ETF (SPY), rebased, with trailing returns.
- **CRE Credit & Activity** — commercial real-estate loans at all U.S. banks (a financing-activity proxy).

## Data note
Sector-level cap rates (Green Street / CBRE), transaction volume (MSCI / RCA), and fund flows
(ICI / EPFR) are proprietary and have no free live feed. Treasury yields come from the U.S.
Treasury's keyless XML feed; the mortgage, Baa-credit, and CRE series come from FRED (free API
key); and the REIT/equity proxies come from Stooq (keyless) — FRED removed its Wilshire REIT
index data in June 2024, so VNQ (a broad US REIT ETF) stands in. Each panel is labeled with its
source. Figures are price-based and exclude dividends. **Not investment advice.**

---

## Deploy (free, ~5 minutes)

You've done this flow once for the reconciliation demo — same idea.

### 1. (Optional) Get a free FRED API key
The Treasury-rate and REIT panels work **without any key**, so you can deploy first and add this
later. The key unlocks three more series (30Y mortgage, Baa credit, CRE loans). Request one at
<https://fredaccount.stlouisfed.org/apikeys> (free, instant) — FRED enforces API keys as of Nov 2025.

### 2. Put these files in a new GitHub repo
Create a public repo (e.g. `re-market-dashboard`) and add, keeping the structure:
```
app.py
requirements.txt
.streamlit/config.toml
README.md
```
Commit and push with GitHub Desktop.

### 3. Deploy on Streamlit Community Cloud
- Go to <https://share.streamlit.io> and click **Create app** → **Deploy a public app from GitHub**.
- Pick your repo, branch `main`, main file `app.py`.
- (Optional) Open **Advanced settings → Secrets** and paste your key to unlock the FRED panels:
  ```toml
  FRED_API_KEY = "your_key_here"
  ```
  You can skip this and add it later under the app's **Settings → Secrets** — no redeploy needed, just **Rerun**.
- Click **Deploy**. First build takes a minute or two.

### 4. Copy the live URL
It'll look like `https://<something>.streamlit.app`. That's your dashboard.

### 5. Link it from your portfolio
Send me the URL and I'll flip **Project 4** on your site to "Available" with an
**Open Dashboard →** link — same as Projects 1–3.

## Run locally (optional)
```bash
pip install -r requirements.txt
export FRED_API_KEY="your_key_here"   # Windows: set FRED_API_KEY=your_key_here
streamlit run app.py
```
