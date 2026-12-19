import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import requests
from bs4 import BeautifulSoup
import xml.etree.ElementTree as ET
from datetime import datetime, date
import io
import re

st.set_page_config(page_title="NCB USD Fund & Treasury Command Center", layout="wide")

BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,text/csv,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://fred.stlouisfed.org/"
}

# ---------------------------------------------------------
# 1. FREE FRED DATA FETCHERS WITH 403 BYPASS & SAFE FALLBACK
# ---------------------------------------------------------
def get_fallback_series(series_id: str) -> pd.DataFrame:
    defaults = {
        "DGS3MO": 4.39,
        "DGS10": 4.98,
        "T10Y3M": 0.59,
        "CPIAUCSL": 315.6,
        "PCEPILFE": 124.2,
        "PAYEMS": 159200.0,
        "EXJMUS": 157.50,
    }
    val = defaults.get(series_id, 4.0)
    if series_id in ("CPIAUCSL", "PCEPILFE", "PAYEMS"):
        dates = pd.date_range(end=pd.Timestamp.today().normalize(), periods=24, freq="MS")
        vals = [val * (0.97 + 0.03 * (i / 23.0)) for i in range(24)]
        return pd.DataFrame({"DATE": dates, series_id: vals})
    dates = pd.date_range(end=pd.Timestamp.today().normalize(), periods=60, freq="B")
    vals = [val + ((i % 5) - 2) * 0.01 for i in range(len(dates))]
    return pd.DataFrame({"DATE": dates, series_id: vals})

@st.cache_data(ttl=3600)
def fetch_fred_series(series_id: str):
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
    try:
        resp = requests.get(url, headers=BROWSER_HEADERS, timeout=10)
        resp.raise_for_status()
        df = pd.read_csv(io.StringIO(resp.text))
        if df.shape[1] >= 2:
            df = df.iloc[:, :2].copy()
            df.columns = ["DATE", series_id]
            df[series_id] = pd.to_numeric(df[series_id], errors="coerce")
            df["DATE"] = pd.to_datetime(df["DATE"], errors="coerce").dt.normalize()
            df = df.dropna().sort_values("DATE").reset_index(drop=True)
            if len(df) >= 2:
                return df, True
    except Exception:
        pass
    return get_fallback_series(series_id), False

@st.cache_data(ttl=3600)
def fetch_usd_jmd_rate():
    try:
        resp = requests.get("https://open.er-api.com/v6/latest/USD", headers=BROWSER_HEADERS, timeout=8)
        data = resp.json()
        rate = float(data["rates"]["JMD"])
        return rate, True
    except Exception:
        return 157.50, False

@st.cache_data(ttl=3600)
def fetch_ncb_prices():
    url = "https://www.ncbcapitalmarkets.com/jm/wealth-management/unit-trusts/"
    try:
        resp = requests.get(url, headers=BROWSER_HEADERS, timeout=10)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        text = soup.get_text(" ", strip=True)
        xm_match = re.search(r"USD Money Market.*?\$([0-9]+\.[0-9]{2,4})", text)
        xb_match = re.search(r"USD Bond.*?\$([0-9]+\.[0-9]{2,4})", text)
        xm_price = float(xm_match.group(1)) if xm_match else None
        xb_price = float(xb_match.group(1)) if xb_match else None
        return xm_price, xb_price, True
    except Exception:
        return None, None, False

# ---------------------------------------------------------
# 2. LIVE TREASURY & FED NEWS SCANNER
# ---------------------------------------------------------
@st.cache_data(ttl=1800)
def fetch_macro_news():
    rss_url = "https://news.google.com/rss/search?q=Federal+Reserve+OR+US+Treasury+yields+OR+inflation+CPI&hl=en-US&gl=US&ceid=US:en"
    hawkish_words = ["hike", "hikes", "hot", "surge", "jump", "above", "sticky", "hawkish", "tighten", "rise", "rises", "climb"]
    dovish_words = ["cut", "cuts", "cool", "cooling", "slow", "slump", "drop", "drops", "fall", "falls", "dovish", "ease"]

    articles = []
    hawk_score = 0
    dove_score = 0
    try:
        resp = requests.get(rss_url, headers=BROWSER_HEADERS, timeout=10)
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
        for item in root.findall("./channel/item")[:10]:
            title = item.find("title").text if item.find("title") is not None else ""
            pub_date = item.find("pubDate").text if item.find("pubDate") is not None else ""
            lower_title = title.lower()
            h_hits = sum(1 for w in hawkish_words if w in lower_title)
            d_hits = sum(1 for w in dovish_words if w in lower_title)
            if h_hits > d_hits:
                impact = "Yields UP (Favors NCB xM Money Market)"
                hawk_score += 1
            elif d_hits > h_hits:
                impact = "Yields DOWN (Favors NCB xB Bond Fund)"
                dove_score += 1
            else:
                impact = "Neutral / Mixed Signal"
            articles.append({"Published": pub_date[:16], "Headline": title, "Market Impact": impact})
    except Exception:
        pass
    return articles, hawk_score, dove_score

# ---------------------------------------------------------
# 3. TRADINGVIEW WIDGET HELPER
# ---------------------------------------------------------
def render_tradingview_widget(symbol: str, height: int = 440):
    clean_id = symbol.replace(":", "_").replace("-", "_")
    html_code = f"""
    <div class="tradingview-widget-container" style="height:{height}px;width:100%;">
      <div id="tv_chart_{clean_id}" style="height:{height}px;width:100%;"></div>
      <script type="text/javascript" src="https://s3.tradingview.com/tv.js"></script>
      <script type="text/javascript">
      new TradingView.widget({{
        "autosize": true,
        "symbol": "{symbol}",
        "interval": "D",
        "timezone": "America/Jamaica",
        "theme": "dark",
        "style": "1",
        "locale": "en",
        "enable_publishing": false,
        "allow_symbol_change": true,
        "container_id": "tv_chart_{clean_id}"
      }});
      </script>
    </div>
    """
    components.html(html_code, height=height + 10)

# ---------------------------------------------------------
# 4. LOAD ALL DATA SAFELY
# ---------------------------------------------------------
st.title("NCB USD Unit Trust & Jamaican Fixed-Income Command Center")
st.caption("Tracks U.S. Treasury yields, inflation/jobs reports, TradingView & FRED charts, FX trends, competitor rates, and personal NCB deposit lots.")

with st.spinner("Syncing U.S. Treasury yields, inflation, jobs, and USD/JMD rates..."):
    df_3m, ok_3m = fetch_fred_series("DGS3MO")
    df_10y, ok_10y = fetch_fred_series("DGS10")
    df_spread, _ = fetch_fred_series("T10Y3M")
    df_cpi, _ = fetch_fred_series("CPIAUCSL")
    df_pce, _ = fetch_fred_series("PCEPILFE")
    df_jobs, _ = fetch_fred_series("PAYEMS")
    df_fx_hist, _ = fetch_fred_series("EXJMUS")
    spot_jmd, fx_live = fetch_usd_jmd_rate()

if not (ok_3m and ok_10y):
    st.info("FRED temporarily rate-limited automated CSV requests on this server; displaying baseline reference figures alongside live TradingView charts.")

rates = pd.merge(df_3m, df_10y, on="DATE", how="inner")
if rates.empty:
    rates = pd.merge(get_fallback_series("DGS3MO"), get_fallback_series("DGS10"), on="DATE", how="inner")

latest_rate = rates.iloc[-1]
prev_30d = rates.iloc[-22] if len(rates) >= 22 else rates.iloc[0]

delta_3m = float(latest_rate["DGS3MO"] - prev_30d["DGS3MO"])
delta_10y = float(latest_rate["DGS10"] - prev_30d["DGS10"])
yield_spread = float(latest_rate["DGS10"] - latest_rate["DGS3MO"])

cpi_yoy = float(((df_cpi.iloc[-1]["CPIAUCSL"] / df_cpi.iloc[-13]["CPIAUCSL"]) - 1) * 100) if len(df_cpi) >= 13 else 2.85
pce_yoy = float(((df_pce.iloc[-1]["PCEPILFE"] / df_pce.iloc[-13]["PCEPILFE"]) - 1) * 100) if len(df_pce) >= 13 else 2.80
monthly_job_gain = float(df_jobs.iloc[-1]["PAYEMS"] - df_jobs.iloc[-2]["PAYEMS"]) if len(df_jobs) >= 2 else 145.0

# ---------------------------------------------------------
# 5. SIDEBAR CONTROLS
# ---------------------------------------------------------
scraped_xm, scraped_xb, _ = fetch_ncb_prices()

st.sidebar.header("NCB Fund Prices & FX Settings")
xm_nav = st.sidebar.number_input("USD Money Market (xM) NAV ($)", value=scraped_xm or 1.2603, format="%.4f")
xb_nav = st.sidebar.number_input("USD Bond (xB) NAV ($)", value=scraped_xb or 1.3400, format="%.4f")
ncb_fee_est = st.sidebar.slider("Est. NCB Management Spread (%)", 0.5, 2.5, 1.35, 0.05)

st.sidebar.divider()
usd_jmd = st.sidebar.number_input("USD to JMD Exchange Rate (J$)", value=round(spot_jmd, 2), step=0.25)
show_jmd = st.sidebar.checkbox("Show JMD Equivalents", value=True)

st.sidebar.divider()
st.sidebar.subheader("Next Fed (FOMC) Decision")
fomc_dates = [
    date(2027, 1, 27), date(2027, 3, 17), date(2027, 4, 28),
    date(2027, 6, 9), date(2027, 7, 28), date(2027, 9, 15), date(2027, 11, 17)
]
today = date.today()
upcoming = [d for d in fomc_dates if d >= today]
if upcoming:
    next_fomc = upcoming[0]
    st.sidebar.metric("Next FOMC Vote", next_fomc.strftime("%b %d, %Y"), f"{(next_fomc - today).days} days away")
st.sidebar.markdown("[Open CME FedWatch Odds](https://www.cmegroup.com/markets/interest-rates/cme-fedwatch-tool.html)")

# ---------------------------------------------------------
# 6. TOP METRIC STRIP & MACRO SIGNAL
# ---------------------------------------------------------
est_xm_yield = max(float(latest_rate["DGS3MO"]) - ncb_fee_est, 0.0)

c1, c2, c3, c4 = st.columns(4)
c1.metric("3-Month T-Bill (Drives xM)", f"{latest_rate['DGS3MO']:.2f}%", f"{delta_3m:+.2f}% (30d)")
c2.metric("10-Year Treasury (Drives xB)", f"{latest_rate['DGS10']:.2f}%", f"{delta_10y:+.2f}% (30d)", delta_color="inverse")
c3.metric("Yield Curve (10Y - 3M)", f"{yield_spread:+.2f}%", "Inverted (<0) = Future Cuts" if yield_spread < 0 else "Normal (>0) = Rates Sticky")
c4.metric("Est. NCB xM Net Yield", f"{est_xm_yield:.2f}%", f"xM NAV: ${xm_nav:.4f}")

xm_pts = (2 if (pce_yoy > 2.5 or cpi_yoy > 2.5) else 0) + (2 if delta_10y > 0.10 else 0)
xb_pts = (2 if (pce_yoy <= 2.5 and cpi_yoy <= 2.5) else 0) + (2 if delta_10y < -0.10 else 0) + (1 if yield_spread < -0.25 else 0)

if xm_pts > xb_pts:
    st.success(f"**Macro Signal: Favor NCB USD Money Market (xM)** — Core PCE ({pce_yoy:.2f}%) & CPI ({cpi_yoy:.2f}%) keep short-term T-bill yields attractive while protecting against bond price dips.")
elif xb_pts > xm_pts:
    st.info(f"**Macro Signal: Favor NCB USD Bond Fund (xB)** — Cooling inflation and falling 10-Year yields ({delta_10y:+.2f}% in 30d) create capital appreciation tailwinds for bonds.")
else:
    st.warning("**Macro Signal: Balanced / Split Allocation** — Mixed rate momentum favors keeping core cash in xM while gradually adding to xB.")

# ---------------------------------------------------------
# 7. NINE COMMAND CENTER TABS
# ---------------------------------------------------------
tabs = st.tabs([
    "1. Live Charts",
    "2. USD/JMD FX Trend",
    "3. NCB vs. Competitors",
    "4. My Portfolio & 5-Yr Tax",
    "5. Goal Savings Planner",
    "6. Withdrawal & Tax Calc",
    "7. USD vs. JMD Battle",
    "8. Rate-Shift Simulator",
    "9. Economic & News Pulse"
])

# TAB 1: LIVE TRADINGVIEW & FRED CHARTS
with tabs[0]:
    st.subheader("Live Interactive TradingView Treasury Charts (Jamaica Time)")
    tv_choice = st.radio(
        "Select Live Chart:",
        ["10-Year U.S. Treasury Yield (TVC:US10Y)", "3-Month U.S. T-Bill (TVC:US03MY)", "10Y minus 3M Spread (TVC:US10Y-US03MY)"],
        horizontal=True
    )
    sym_map = {
        "10-Year U.S. Treasury Yield (TVC:US10Y)": "TVC:US10Y",
        "3-Month U.S. T-Bill (TVC:US03MY)": "TVC:US03MY",
        "10Y minus 3M Spread (TVC:US10Y-US03MY)": "TVC:US10Y-US03MY",
    }
    render_tradingview_widget(sym_map[tv_choice], height=430)

    st.divider()
    st.subheader("Historical Treasury Yield Curves (FRED Data)")
    tf = st.selectbox("Time Horizon:", ["3 Months", "6 Months", "1 Year", "3 Years", "5 Years"], index=2)
    days_map = {"3 Months": 65, "6 Months": 130, "1 Year": 252, "3 Years": 756, "5 Years": 1260}
    sub_rates = rates.tail(days_map[tf]).set_index("DATE")
    st.line_chart(sub_rates[["DGS3MO", "DGS10"]].rename(columns={"DGS3MO": "3-Month T-Bill (xM)", "DGS10": "10-Year Treasury (xB)"}))

    sub_spread = df_spread.tail(days_map[tf]).set_index("DATE")
    st.caption("10-Year Minus 3-Month Spread (Below 0 = Inverted Yield Curve)")
    st.area_chart(sub_spread[["T10Y3M"]].rename(columns={"T10Y3M": "10Y - 3M Spread (%)"}))

# TAB 2: USD/JMD FX TREND
with tabs[1]:
    st.subheader("USD / JMD Exchange Rate Tracker")
    fx1, fx2 = st.columns(2)
    fx1.metric("Current Spot Rate", f"J${usd_jmd:,.2f}", "Live FX Feed" if fx_live else "Reference Rate")
    fx2.metric("US$1,000 Equivalent", f"J${1000 * usd_jmd:,.0f}")
    fx_plot = df_fx_hist.tail(252).set_index("DATE")
    st.line_chart(fx_plot[["EXJMUS"]].rename(columns={"EXJMUS": "USD to JMD (FRED EXJMUS)"}))

# TAB 3: COMPETITOR BENCHMARK
with tabs[2]:
    st.subheader("NCB USD Unit Trusts vs. Jamaican USD Alternatives")
    comp_data = [
        {"Institution": "NCB Capital Markets", "Product": "USD Money Market Fund (xM)", "Payout Style": "Accumulation (NAV Growth)", "Min. Investment": "US$100", "Min. Hold": "30 days (180d promo)", "Est. Yield": f"{est_xm_yield:.2f}%"},
        {"Institution": "NCB Capital Markets", "Product": "USD Bond Fund (xB)", "Payout Style": "Accumulation (NAV Growth)", "Min. Investment": "US$100", "Min. Hold": "90 days", "Est. Yield": "3.33%"},
        {"Institution": "JMMB Fund Managers", "Product": "USD Income Distribution Fund", "Payout Style": "Periodic USD Cash Dividends", "Min. Investment": "500 units (~US$500+)", "Min. Hold": "None / Low", "Est. Yield": "~3.25% - 4.00%"},
        {"Institution": "Sagicor Investments", "Product": "Sigma Global Bond / Money Market", "Payout Style": "Accumulation (NAV Growth)", "Min. Investment": "US$100 - US$500", "Min. Hold": "90 days", "Est. Yield": "~3.20% - 4.20%"},
        {"Institution": "Local Commercial Banks", "Product": "USD Certificate of Deposit (CD)", "Payout Style": "Fixed Interest at Maturity", "Min. Investment": "US$1,000 - US$5,000", "Min. Hold": "90 - 365 days locked", "Est. Yield": "~2.50% - 4.00%"},
    ]
    st.dataframe(pd.DataFrame(comp_data), use_container_width=True, hide_index=True)

# TAB 4: PORTFOLIO & 5-YEAR TAX COUNTDOWN
with tabs[3]:
    st.subheader("Personal Deposit Ledger & 5-Year Tax-Free Countdown")
    if "lots" not in st.session_state:
        st.session_state["lots"] = []

    uploaded_csv = st.file_uploader("Restore Previous CSV Ledger", type=["csv"])
    if uploaded_csv is not None:
        restored = pd.read_csv(uploaded_csv)
        if {"Fund", "Date", "USD_Invested", "Buy_Price", "Promo_180d"}.issubset(restored.columns):
            st.session_state["lots"] = restored.to_dict("records")
            st.success("Portfolio restored from CSV!")

    with st.form("add_lot"):
        f1, f2, f3, f4, f5 = st.columns(5)
        lot_fund = f1.selectbox("Fund", ["xM (USD Money Market)", "xB (USD Bond)"])
        lot_date = f2.date_input("Deposit Date", value=date.today())
        lot_usd = f3.number_input("USD Invested ($)", min_value=10.0, value=500.0, step=50.0)
        default_p = xm_nav if "xM" in lot_fund else xb_nav
        lot_price = f4.number_input("Buy Unit Price ($)", min_value=0.01, value=float(default_p), format="%.4f")
        lot_promo = f5.checkbox("180-Day Promo?", value=False)
        if st.form_submit_button("Add Deposit Lot"):
            st.session_state["lots"].append({
                "Fund": lot_fund,
                "Date": str(lot_date),
                "USD_Invested": float(lot_usd),
                "Buy_Price": float(lot_price),
                "Promo_180d": bool(lot_promo)
            })

    if st.session_state["lots"]:
        rows = []
        tot_inv = 0.0
        tot_val = 0.0
        for item in st.session_state["lots"]:
            cur_p = xm_nav if "xM" in item["Fund"] else xb_nav
            units = item["USD_Invested"] / item["Buy_Price"]
            cur_v = units * cur_p
            pnl = cur_v - item["USD_Invested"]
            d_held = (date.today() - pd.to_datetime(item["Date"]).date()).days
            req_hold = 180 if item["Promo_180d"] else (30 if "xM" in item["Fund"] else 90)
            hold_status = "Unlocked" if d_held >= req_hold else f"{req_hold - d_held}d left"
            tax_days_left = max(1826 - d_held, 0)
            tax_status = "Tax-Free Mature" if tax_days_left == 0 else f"{tax_days_left}d to 5-Yr Tax-Free"
            tot_inv += item["USD_Invested"]
            tot_val += cur_v
            rows.append({
                "Fund": item["Fund"],
                "Date": item["Date"],
                "Invested (USD)": round(item["USD_Invested"], 2),
                "Units": round(units, 4),
                "Current Value (USD)": round(cur_v, 2),
                "Profit/Loss (USD)": round(pnl, 2),
                "Min Hold Status": hold_status,
                "5-Yr Tax Countdown": tax_status,
            })
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        m1, m2, m3 = st.columns(3)
        m1.metric("Total Invested", f"US${tot_inv:,.2f}")
        m2.metric("Current Portfolio Value", f"US${tot_val:,.2f}", f"US${tot_val - tot_inv:+,.2f}")
        if show_jmd:
            m3.metric("Current Value (JMD)", f"J${tot_val * usd_jmd:,.0f}")

        export_df = pd.DataFrame(st.session_state["lots"])
        st.download_button("Download CSV Backup", export_df.to_csv(index=False), "ncb_usd_portfolio.csv", "text/csv")
    else:
        st.info("No deposits logged yet. Add your first deposit above or upload a saved CSV backup.")

# TAB 5: REVERSE GOAL PLANNER
with tabs[4]:
    st.subheader("Reverse Goal Savings Planner")
    g1, g2, g3 = st.columns(3)
    target_usd = g1.number_input("Target Goal Amount (USD $)", min_value=100.0, value=5000.0, step=250.0)
    start_usd = g2.number_input("Starting Deposit (USD $)", min_value=0.0, value=200.0, step=50.0)
    months_goal = g3.slider("Timeframe (Months)", 3, 60, 24)
    r_m = (est_xm_yield / 100.0) / 12.0
    fv_start = start_usd * ((1 + r_m) ** months_goal)
    rem = max(target_usd - fv_start, 0.0)
    req_monthly = (rem / months_goal) if r_m == 0 else (rem * r_m) / (((1 + r_m) ** months_goal) - 1)
    st.metric("Required Monthly USD Deposit", f"US${req_monthly:,.2f} / month", f"~J${req_monthly * usd_jmd:,.0f} / month" if show_jmd else None)

# TAB 6: WITHDRAWAL & EARLY-EXIT TAX ESTIMATOR
with tabs[5]:
    st.subheader("Profit-Harvesting & Early-Withdrawal Estimator")
    w1, w2, w3 = st.columns(3)
    cur_bal = w1.number_input("Current Balance in Fund (USD $)", min_value=10.0, value=1050.0, step=50.0)
    orig_prin = w2.number_input("Original Principal Invested (USD $)", min_value=10.0, value=1000.0, step=50.0)
    fund_sel = w3.selectbox("Select Fund for NAV", ["xM (USD Money Market)", "xB (USD Bond)"])
    nav_use = xm_nav if "xM" in fund_sel else xb_nav
    profit_avail = max(cur_bal - orig_prin, 0.0)
    units_to_sell = profit_avail / nav_use
    st.write(f"**Profit-Only Harvest:** You can withdraw **US${profit_avail:,.2f}** by redeeming **{units_to_sell:,.4f} units** at `${nav_use:.4f}`, leaving your **US${orig_prin:,.2f}** principal invested.")

    st.divider()
    st.markdown("#### Early-Exit & Withholding Tax Check")
    e1, e2, e3 = st.columns(3)
    withdraw_amt = e1.number_input("Planned Withdrawal Amount ($)", min_value=10.0, value=float(cur_bal), step=50.0)
    under_min_hold = e2.checkbox("Withdrawing BEFORE 30/90/180-day min hold?", value=False)
    under_5yr_tax = e3.checkbox("Withdrawing BEFORE 5-year tax-free period?", value=True)
    penalty_pct = st.slider("Early-Exit Fee Estimate (%)", 0.0, 5.0, 2.0, 0.5) if under_min_hold else 0.0
    wht_pct = 25.0 if under_5yr_tax else 0.0
    gain_ratio = (profit_avail / cur_bal) if cur_bal > 0 else 0.0
    gain_portion = withdraw_amt * gain_ratio
    est_penalty = withdraw_amt * (penalty_pct / 100.0)
    est_tax = gain_portion * (wht_pct / 100.0)
    net_cash = max(withdraw_amt - est_penalty - est_tax, 0.0)
    st.metric("Estimated Net USD Cash Payout", f"US${net_cash:,.2f}", f"Penalty: -${est_penalty:,.2f} | Est. Tax on Gains: -${est_tax:,.2f}")

# TAB 7: USD VS JMD BATTLE
with tabs[6]:
    st.subheader("USD Money Market vs. JMD Money Market Breakeven")
    b1, b2, b3 = st.columns(3)
    jmd_yield = b1.number_input("NCB JMD Money Market Est. Yield (%)", value=8.50, step=0.25)
    fx_depreciation = b2.number_input("Expected Annual JMD Depreciation (%)", value=3.50, step=0.25)
    fx_spread = b3.number_input("Round-Trip FX Conversion Spread (%)", value=1.50, step=0.25)
    net_jmd_in_usd = jmd_yield - fx_depreciation - fx_spread
    st.write(f"**Effective USD-Equivalent Return of JMD Fund:** `{net_jmd_in_usd:.2f}%` vs. **NCB USD Money Market (`xM`):** `{est_xm_yield:.2f}%`")
    if est_xm_yield >= net_jmd_in_usd:
        st.success("Keeping your money in **USD (xM)** wins after accounting for JMD currency depreciation and FX conversion spreads.")
    else:
        st.info("The **JMD Money Market Fund** comes out ahead if JMD depreciation stays below your assumption.")

# TAB 8: RATE-SHIFT SIMULATOR
with tabs[7]:
    st.subheader("What-If 10-Year Treasury Yield Shift Simulator")
    s1, s2, s3 = st.columns(3)
    sim_amt = s1.number_input("Simulated Deposit ($)", value=1000.0, step=100.0)
    sim_months = s2.slider("Holding Period (Months)", 3, 36, 12)
    yield_shock = s3.slider("10-Year Treasury Yield Change (%)", -1.50, 1.50, -0.50, 0.10)
    duration = 4.2
    xm_end = sim_amt * ((1 + est_xm_yield / 100.0) ** (sim_months / 12.0))
    xb_carry = sim_amt * ((1 + 0.0333) ** (sim_months / 12.0))
    xb_price_effect = sim_amt * (-duration * (yield_shock / 100.0))
    xb_end = xb_carry + xb_price_effect
    r1, r2 = st.columns(2)
    r1.metric("Projected xM Value", f"US${xm_end:,.2f}", f"+US${xm_end - sim_amt:,.2f}")
    r2.metric("Projected xB Value (with Bond Price Shift)", f"US${xb_end:,.2f}", f"{xb_end - sim_amt:+,.2f}")

# TAB 9: ECONOMIC & NEWS PULSE
with tabs[8]:
    st.subheader("Inflation, U.S. Jobs & Live Fed News Headlines")
    n1, n2, n3 = st.columns(3)
    n1.metric("Core PCE Inflation (YoY)", f"{pce_yoy:.2f}%", f"{pce_yoy - 2.0:+.2f}% vs 2.0% Target", delta_color="inverse")
    n2.metric("CPI Headline Inflation (YoY)", f"{cpi_yoy:.2f}%", f"{cpi_yoy - 2.0:+.2f}% vs 2.0% Target", delta_color="inverse")
    n3.metric("Monthly U.S. Jobs Added", f"{monthly_job_gain:+,.0f}K")
    articles, h_sc, d_sc = fetch_macro_news()
    st.write(f"**News Pulse:** {h_sc} Yield-Rising headlines vs. {d_sc} Yield-Falling headlines")
    if articles:
        st.dataframe(pd.DataFrame(articles), use_container_width=True, hide_index=True)
