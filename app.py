import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import requests
from bs4 import BeautifulSoup
import xml.etree.ElementTree as ET
from datetime import datetime, date
import re

st.set_page_config(page_title="NCB USD Fund & Treasury Command Center v6", layout="wide")

@st.cache_data(ttl=3600)
def fetch_fred_series(series_id: str) -> pd.DataFrame:
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
    df = pd.read_csv(url)
    df.columns = ["DATE", series_id]
    df[series_id] = pd.to_numeric(df[series_id], errors="coerce")
    df = df.dropna().reset_index(drop=True)
    df["DATE"] = pd.to_datetime(df["DATE"])
    return df

@st.cache_data(ttl=3600)
def fetch_ncb_prices():
    url = "https://www.ncbcapitalmarkets.com/jm/wealth-management/unit-trusts/"
    headers = {"User-Agent": "Mozilla/5.0"}
    try:
        resp = requests.get(url, headers=headers, timeout=10)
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

@st.cache_data(ttl=3600)
def fetch_usd_jmd_rate() -> float:
    try:
        resp = requests.get("https://open.er-api.com/v6/latest/USD", timeout=8)
        data = resp.json()
        rate = data.get("rates", {}).get("JMD")
        if rate:
            return float(rate)
    except Exception:
        pass
    return 157.50

@st.cache_data(ttl=1800)
def fetch_macro_news():
    rss_url = "https://news.google.com/rss/search?q=Federal+Reserve+OR+US+Treasury+yields&hl=en-US&gl=US&ceid=US:en"
    hawkish_words = ["hike", "hikes", "hot", "surge", "jump", "above", "sticky", "hawkish", "tighten", "rise", "rises", "climb"]
    dovish_words = ["cut", "cuts", "cool", "cooling", "slow", "slump", "drop", "drops", "fall", "falls", "dovish", "ease"]

    articles = []
    hawk_score = 0
    dove_score = 0

    try:
        resp = requests.get(rss_url, timeout=10)
        root = ET.fromstring(resp.content)
        for item in root.findall("./channel/item")[:10]:
            title = item.find("title").text if item.find("title") is not None else ""
            link = item.find("link").text if item.find("link") is not None else ""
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

            articles.append({
                "Headline": title,
                "Market Impact": impact,
                "Published": pub_date[:16],
                "Link": link
            })
    except Exception:
        pass

    return articles, hawk_score, dove_score

def render_tradingview_widget(symbol: str, height: int = 460):
    tv_html = f"""
    <div class="tradingview-widget-container" style="height:{height}px;width:100%;">
      <div id="tv_chart_{symbol.replace(':', '_').replace('-', '_')}" style="height:calc(100% - 32px);width:100%;"></div>
      <script type="text/javascript" src="https://s3.tradingview.com/tv.js"></script>
      <script type="text/javascript">
      new TradingView.widget({{
        "autosize": true,
        "symbol": "{symbol}",
        "interval": "D",
        "timezone": "America/Jamaica",
        "theme": "dark",
        "style": "2",
        "locale": "en",
        "enable_publishing": false,
        "allow_symbol_change": true,
        "container_id": "tv_chart_{symbol.replace(':', '_').replace('-', '_')}"
      }});
      </script>
    </div>
    """
    components.html(tv_html, height=height)

def render_fred_embed(series_id: str, height: int = 420):
    fred_iframe = f"""
    <iframe src="https://fred.stlouisfed.org/graph/graph-landing.php?g=&id={series_id}&width=900&height=380"
            scrolling="no" frameborder="0" style="overflow:hidden; width:100%; height:{height}px;" allowTransparency="true"></iframe>
    """
    components.html(fred_iframe, height=height)

if "purchase_lots" not in st.session_state:
    st.session_state.purchase_lots = [
        {
            "Fund": "USD Money Market (xM)",
            "Purchase Date": date(2026, 6, 15),
            "Amount Invested (US$)": 500.00,
            "Buy Unit Price (US$)": 1.2450,
            "Promo Hold (180d)": False,
        }
    ]

st.title("NCB USD Unit Trust & Jamaican Fixed-Income Command Center")
st.caption("All-in-one tracker: U.S. Treasury signals, TradingView/FRED charts, USD/JMD FX trends, NCB vs. Jamaican competitors, goal planner, and penalty/tax calculators.")

with st.spinner("Loading U.S. Treasury yields, inflation, jobs, and Jamaican exchange rates..."):
    df_3m = fetch_fred_series("DGS3MO")
    df_10y = fetch_fred_series("DGS10")
    df_spread = fetch_fred_series("T10Y3M")
    df_cpi = fetch_fred_series("CPIAUCSL")
    df_pce = fetch_fred_series("PCEPILFE")
    df_jobs = fetch_fred_series("PAYEMS")
    live_jmd_rate = fetch_usd_jmd_rate()
    try:
        df_jmd_hist = fetch_fred_series("EXJMUS")
    except Exception:
        df_jmd_hist = pd.DataFrame()

rates = pd.merge(df_3m, df_10y, on="DATE", how="inner")
rates = pd.merge(rates, df_spread, on="DATE", how="left").tail(1825)
latest_rate = rates.iloc[-1]
prev_30d = rates.iloc[-22] if len(rates) >= 22 else rates.iloc[0]

delta_3m = latest_rate["DGS3MO"] - prev_30d["DGS3MO"]
delta_10y = latest_rate["DGS10"] - prev_30d["DGS10"]
yield_spread = latest_rate["T10Y3M"] if pd.notna(latest_rate["T10Y3M"]) else (latest_rate["DGS10"] - latest_rate["DGS3MO"])

cpi_yoy = ((df_cpi.iloc[-1]["CPIAUCSL"] / df_cpi.iloc[-13]["CPIAUCSL"]) - 1) * 100
pce_yoy = ((df_pce.iloc[-1]["PCEPILFE"] / df_pce.iloc[-13]["PCEPILFE"]) - 1) * 100
monthly_job_gain = df_jobs.iloc[-1]["PAYEMS"] - df_jobs.iloc[-2]["PAYEMS"]

scraped_xm, scraped_xb, scrape_ok = fetch_ncb_prices()

st.sidebar.header("NCB Fund Prices & FX Settings")
xm_nav = st.sidebar.number_input("USD Money Market (xM) NAV ($)", value=scraped_xm or 1.2603, format="%.4f")
xb_nav = st.sidebar.number_input("USD Bond (xB) NAV ($)", value=scraped_xb or 1.3400, format="%.4f")
ncb_fee_est = st.sidebar.slider("Est. NCB Management Spread (%)", 0.5, 2.5, 1.35, 0.05)

show_jmd = st.sidebar.toggle("Show Jamaican Dollar (JMD) Equivalents", value=True)
usd_jmd_rate = st.sidebar.number_input("USD to JMD Exchange Rate (J$)", value=round(live_jmd_rate, 2), step=0.25, format="%.2f")

st.sidebar.divider()
st.sidebar.subheader("Next Fed (FOMC) Rate Decisions")
fomc_dates = [
    date(2027, 1, 27), date(2027, 3, 17), date(2027, 4, 28),
    date(2027, 6, 9), date(2027, 7, 28), date(2027, 9, 15), date(2027, 11, 17)
]
today = date.today()
upcoming = [d for d in fomc_dates if d >= today]
if upcoming:
    next_fomc = upcoming[0]
    days_left = (next_fomc - today).days
    st.sidebar.metric("Next Fed Rate Decision", next_fomc.strftime("%b %d, %Y"), f"{days_left} days away")
st.sidebar.markdown("[Open Live CME FedWatch Odds](https://www.cmegroup.com/markets/interest-rates/cme-fedwatch-tool.html)")

est_xm_yield = max(latest_rate["DGS3MO"] - ncb_fee_est, 0.0)

c1, c2, c3, c4 = st.columns(4)
c1.metric("3-Month T-Bill (DGS3MO)", f"{latest_rate['DGS3MO']:.2f}%", f"{delta_3m:+.2f}% (30d)")
c2.metric("10-Year Treasury (DGS10)", f"{latest_rate['DGS10']:.2f}%", f"{delta_10y:+.2f}% (30d)", delta_color="inverse")
c3.metric("10Y minus 3M Spread (T10Y3M)", f"{yield_spread:+.2f}%", "Inverted (<0) = Future Cuts" if yield_spread < 0 else "Normal (>0) = Rates Sticky/Rising")
c4.metric("Est. NCB xM Net Yield", f"{est_xm_yield:.2f}%", f"xM NAV: US${xm_nav:.4f}")

st.divider()
st.subheader("1. Economic Drivers (Inflation & Jobs vs. Fed 2.0% Target)")
e1, e2, e3 = st.columns(3)

with e1:
    st.metric("Core PCE Inflation (YoY)", f"{pce_yoy:.2f}%", f"{pce_yoy - 2.0:+.2f}% vs 2.0% Fed Target", delta_color="inverse")
    st.caption("Releases last Friday of month. Above 2.5% pressures the Fed to keep rates high.")

with e2:
    st.metric("CPI Headline Inflation (YoY)", f"{cpi_yoy:.2f}%", f"{cpi_yoy - 2.0:+.2f}% vs 2.0% Target", delta_color="inverse")
    st.caption("Releases mid-month (~10th-15th). Hot CPI spikes 10Y yields and hurts xB bond prices.")

with e3:
    st.metric("Monthly U.S. Jobs Added", f"{monthly_job_gain:+,.0f}K", "Strong (>150K) = Hawkish Fed")
    st.caption("Releases 1st Friday of month. Weak job growth (<100K) triggers rate-cut bets.")

st.subheader("2. Automated NCB Fund Strategy Signal")

xm_points = 0
xb_points = 0
reasons = []

if pce_yoy > 2.5 or cpi_yoy > 2.5:
    xm_points += 2
    reasons.append(f"Inflation remains above the Fed's 2% target (Core PCE: {pce_yoy:.2f}%), keeping pressure on rates.")
else:
    xb_points += 2
    reasons.append(f"Inflation has cooled near 2% (Core PCE: {pce_yoy:.2f}%), giving the Fed room to cut rates.")

if delta_10y > 0.10:
    xm_points += 2
    reasons.append(f"10-Year Treasury yields climbed {delta_10y:+.2f}% over the past 30 days, creating price headwinds for the USD Bond Fund (xB).")
elif delta_10y < -0.10:
    xb_points += 2
    reasons.append(f"10-Year Treasury yields dropped {delta_10y:+.2f}% over the past 30 days, boosting bond prices inside the USD Bond Fund (xB).")

if yield_spread < -0.25:
    xb_points += 1
    reasons.append("The yield curve is inverted (10Y below 3M), signaling bond traders expect rate cuts ahead.")

if xm_points > xb_points:
    st.success("**Current Signal: Favor USD Money Market Fund (xM)** — High short-term yields and sticky inflation favor earning steady daily interest without bond price swings.")
elif xb_points > xm_points:
    st.info("**Current Signal: Favor USD Bond Fund (xB)** — Cooling inflation and falling 10-Year Treasury yields create capital appreciation upside for longer-term bonds.")
else:
    st.warning("**Current Signal: Split / Balanced Allocation** — Macro indicators are mixed; holding core cash in xM while dollar-cost averaging into xB reduces timing risk.")

for r in reasons:
    st.write(f"- {r}")

(
    tab_charts,
    tab_fx,
    tab_bench,
    tab_portfolio,
    tab_goal,
    tab_withdraw,
    tab_jmd_battle,
    tab_sim,
    tab_news
) = st.tabs([
    "TradingView & FRED Charts",
    "USD/JMD FX Trend",
    "NCB vs. JA Competitors",
    "My Portfolio & CSV",
    "Goal Savings Planner",
    "Harvest & Early-Exit Tax",
    "USD vs. JMD Battle",
    "Rate-Shift Simulator",
    "Live Fed News"
])

with tab_charts:
    st.markdown("#### Live Interactive Treasury & Yield Curve Charts")
    chart_mode = st.radio(
        "Select Chart Source",
        [
            "TradingView Live Interactive Widgets (US10Y, US03MY & Spread)",
            "Official FRED Embedded Charts (DGS3MO, DGS10 & T10Y3M)",
            "Built-In Interactive Data Charts (Zoomable Timeframe)"
        ],
        horizontal=True
    )

    if "TradingView" in chart_mode:
        tv_choice = st.selectbox(
            "Choose Live TradingView Chart",
            [
                "10-Year U.S. Treasury Yield (TVC:US10Y) — Drives NCB xB Bond Fund",
                "3-Month U.S. Treasury Bill Yield (TVC:US03MY) — Drives NCB xM Money Market",
                "10-Year Minus 3-Month Yield Spread (TVC:US10Y-US03MY) — Recession & Cut Signal"
            ]
        )
        if "US10Y-US03MY" in tv_choice:
            render_tradingview_widget("TVC:US10Y-US03MY", height=480)
        elif "US03MY" in tv_choice:
            render_tradingview_widget("TVC:US03MY", height=480)
        else:
            render_tradingview_widget("TVC:US10Y", height=480)

    elif "Official FRED" in chart_mode:
        st.markdown("##### 1. FRED 3-Month Treasury Bill Yield (`DGS3MO`) — Drives NCB xM Money Market")
        render_fred_embed("DGS3MO", height=420)
        st.markdown("##### 2. FRED 10-Year Treasury Yield (`DGS10`) — Drives NCB xB Bond Fund")
        render_fred_embed("DGS10", height=420)
        st.markdown("##### 3. FRED 10-Year Minus 3-Month Yield Spread (`T10Y3M`) — Rate Cut Predictor")
        render_fred_embed("T10Y3M", height=420)

    else:
        lookback_label = st.select_slider(
            "Select Historical Window",
            options=["3 Months", "6 Months", "1 Year", "3 Years", "5 Years"],
            value="1 Year"
        )
        days_map = {"3 Months": 65, "6 Months": 130, "1 Year": 252, "3 Years": 756, "5 Years": 1260}
        sub_rates = rates.tail(days_map[lookback_label]).set_index("DATE")

        st.markdown("##### 3-Month T-Bill (`DGS3MO`) vs. 10-Year Treasury (`DGS10`)")
        st.line_chart(
            sub_rates[["DGS3MO", "DGS10"]].rename(
                columns={"DGS3MO": "FRED 3-Month T-Bill (DGS3MO)", "DGS10": "FRED 10-Year Treasury (DGS10)"}
            )
        )
        st.markdown("##### 10-Year Minus 3-Month Spread (`T10Y3M`) — Below 0.00% = Inverted Curve")
        st.area_chart(sub_rates[["T10Y3M"]].rename(columns={"T10Y3M": "FRED 10Y-3M Spread (T10Y3M)"}))

with tab_fx:
    st.markdown("#### Jamaican Dollar (USD/JMD) Exchange Rate Trend & Timing Context")
    st.caption("Track whether JMD is depreciating rapidly or holding steady before converting JMD savings into USD unit trusts.")

    fx1, fx2, fx3 = st.columns(3)
    fx1.metric("Current Spot USD/JMD", f"J${usd_jmd_rate:.2f}", "Live FX feed")
    if not df_jmd_hist.empty and len(df_jmd_hist) >= 13:
        fx_1y_ago = df_jmd_hist.iloc[-13]["EXJMUS"]
        fx_latest_fred = df_jmd_hist.iloc[-1]["EXJMUS"]
        fx_yoy_chg = ((fx_latest_fred / fx_1y_ago) - 1) * 100
        fx2.metric("FRED 12-Month FX Change", f"{fx_yoy_chg:+.2f}%", f"1 yr ago: J${fx_1y_ago:.2f}")
        fx3.metric("US$1,000 Value Shift (1 Yr)", f"J${(fx_latest_fred - fx_1y_ago) * 1000:+,.0f}", "FX cushion from holding USD")
        st.line_chart(df_jmd_hist.tail(60).set_index("DATE").rename(columns={"EXJMUS": "Historical USD to JMD Rate (FRED EXJMUS)"}))
    else:
        fx2.metric("Est. Annual JMD Depreciation", "~2.5% - 3.5%", "Historical BOJ range")
        fx3.metric("US$1,000 JMD Equivalent", f"J${usd_jmd_rate * 1000:,.2f}")
        render_fred_embed("EXJMUS", height=420)

with tab_bench:
    st.markdown("#### NCB USD Funds vs. Jamaican USD Alternatives Benchmark")
    st.caption("Compare NCB's accumulation unit trusts against dividend-paying Jamaican USD unit trusts and fixed-term CDs.")

    bench_data = [
        {
            "Institution & Product": "NCB Capital Markets — USD Money Market (xM)",
            "Minimum Investment": "US$100",
            "Min. Holding Period": "30 days (180d promo)",
            "Est. Annual Return": f"{est_xm_yield:.2f}% (3.04% reported)",
            "Payout Style": "Reinvested into unit price (Accumulation)",
            "Best Use Case": "Short-term USD cash parking with fast liquidity"
        },
        {
            "Institution & Product": "NCB Capital Markets — USD Bond Fund (xB)",
            "Minimum Investment": "US$100",
            "Min. Holding Period": "90 days",
            "Est. Annual Return": "3.33% forward yield (-0.13% YTD)",
            "Payout Style": "Reinvested into unit price (Accumulation)",
            "Best Use Case": "1-3+ yr horizon when Fed is cutting rates"
        },
        {
            "Institution & Product": "JMMB Fund Managers — USD Income Distribution",
            "Minimum Investment": "~200-500 units (~US$250+)",
            "Min. Holding Period": "Check fund prospectus",
            "Est. Annual Return": "~3.50% - 4.25% (varies)",
            "Payout Style": "Periodic USD Cash Dividends",
            "Best Use Case": "Investors who specifically want regular USD cash payouts"
        },
        {
            "Institution & Product": "Sagicor Investments — Sigma Global Bond / Money Market",
            "Minimum Investment": "US$100 - US$500",
            "Min. Holding Period": "30 - 90 days",
            "Est. Annual Return": "~3.25% - 4.50% (varies)",
            "Payout Style": "Reinvested into unit price (Accumulation)",
            "Best Use Case": "Diversifying across multiple Jamaican fund managers"
        },
        {
            "Institution & Product": "NCB / Local Bank — USD Certificate of Deposit (CD)",
            "Minimum Investment": "US$1,000 - US$5,000+",
            "Min. Holding Period": "90 to 365 days (Fixed)",
            "Est. Annual Return": "~3.25% - 4.50% (Fixed)",
            "Payout Style": "Fixed USD interest paid at maturity",
            "Best Use Case": "Locking in a guaranteed rate if you won't touch the cash"
        }
    ]
    st.dataframe(pd.DataFrame(bench_data), use_container_width=True, hide_index=True)

with tab_portfolio:
    st.markdown("#### Log Purchases, Track 5-Year Tax-Free Maturity & Backup/Restore CSV")

    up_col, _ = st.columns([1.5, 1])
    with up_col:
        uploaded_csv = st.file_uploader(
            "Restore Portfolio from Previous CSV Ledger",
            type=["csv"],
            help="Upload a CSV file previously exported from this app so your lots never get lost."
        )
        if uploaded_csv is not None:
            try:
                restored_df = pd.read_csv(uploaded_csv)
                if {"Fund", "Date", "Invested (US$)", "Buy Price"}.issubset(restored_df.columns):
                    restored_lots = []
                    for _, r in restored_df.iterrows():
                        promo_flag = bool(r["Promo Hold (180d)"]) if "Promo Hold (180d)" in restored_df.columns else False
                        restored_lots.append({
                            "Fund": str(r["Fund"]),
                            "Purchase Date": pd.to_datetime(r["Date"]).date(),
                            "Amount Invested (US$)": float(r["Invested (US$)"]),
                            "Buy Unit Price (US$)": float(r["Buy Price"]),
                            "Promo Hold (180d)": promo_flag,
                        })
                    st.session_state.purchase_lots = restored_lots
                    st.success(f"Restored {len(restored_lots)} purchase lot(s) from CSV!")
                else:
                    st.error("CSV format not recognized. Please upload a CSV exported by this app.")
            except Exception as err:
                st.error(f"Could not read CSV: {err}")

    with st.form("add_purchase_form", clear_on_submit=True):
        f1, f2, f3, f4, f5 = st.columns([2, 1.5, 1.5, 1.5, 1.2])
        with f1:
            new_fund = st.selectbox("NCB USD Fund", ["USD Money Market (xM)", "USD Bond (xB)"])
        with f2:
            new_date = st.date_input("Purchase Date", value=today)
        with f3:
            new_amt = st.number_input("Amount Invested (US$)", min_value=100.0, value=200.0, step=50.0)
        with f4:
            default_buy = xm_nav if "xM" in new_fund else xb_nav
            new_price = st.number_input("Buy Unit Price (US$)", min_value=0.01, value=float(default_buy), format="%.4f")
        with f5:
            promo_180 = st.checkbox("180-Day Promo", value=False, help="Check if entered on NCB's 180-day promo rate")

        if st.form_submit_button("Add Purchase Lot"):
            st.session_state.purchase_lots.append({
                "Fund": new_fund,
                "Purchase Date": new_date,
                "Amount Invested (US$)": float(new_amt),
                "Buy Unit Price (US$)": float(new_price),
                "Promo Hold (180d)": promo_180,
            })
            st.success(f"Added US${new_amt:,.2f} in {new_fund}!")

    if st.session_state.purchase_lots:
        rows = []
        tot_invested = 0.0
        tot_current = 0.0

        for lot in st.session_state.purchase_lots:
            cur_nav = xm_nav if "xM" in lot["Fund"] else xb_nav
            units = lot["Amount Invested (US$)"] / lot["Buy Unit Price (US$)"]
            cur_val = units * cur_nav
            gain_usd = cur_val - lot["Amount Invested (US$)"]
            gain_pct = (gain_usd / lot["Amount Invested (US$)"]) * 100
            days_held = (today - lot["Purchase Date"]).days

            if "xM" in lot["Fund"]:
                req_days = 180 if lot["Promo Hold (180d)"] else 30
            else:
                req_days = 90

            hold_status = f"Unlocked ({days_held}d)" if days_held >= req_days else f"Locked ({req_days - days_held}d left)"

            tax_free_days = 1826
            if days_held >= tax_free_days:
                tax_status = "Tax-Free Matured (5+ yrs)"
            else:
                yrs_left = (tax_free_days - days_held) / 365.25
                tax_status = f"{tax_free_days - days_held}d ({yrs_left:.1f}y) to 5-Yr Tax-Free"

            tot_invested += lot["Amount Invested (US$)"]
            tot_current += cur_val

            row_data = {
                "Fund": lot["Fund"],
                "Date": lot["Purchase Date"].strftime("%Y-%m-%d"),
                "Invested (US$)": round(lot["Amount Invested (US$)"], 2),
                "Buy Price": round(lot["Buy Unit Price (US$)"], 4),
                "Current Price": round(cur_nav, 4),
                "Units Owned": round(units, 4),
                "Current Value (US$)": round(cur_val, 2),
                "Profit/Loss (US$)": f"{gain_usd:+,.2f} ({gain_pct:+.2f}%)",
                "Min Hold Status": hold_status,
                "5-Yr Tax-Free Countdown": tax_status,
                "Promo Hold (180d)": lot["Promo Hold (180d)"],
            }
            if show_jmd:
                row_data["Current Value (J$)"] = round(cur_val * usd_jmd_rate, 2)
            rows.append(row_data)

        tot_gain = tot_current - tot_invested
        tot_gain_pct = (tot_gain / tot_invested) * 100 if tot_invested > 0 else 0.0

        s1, s2, s3 = st.columns(3)
        s1.metric("Total Principal Invested", f"US${tot_invested:,.2f}",
                  f"J${tot_invested * usd_jmd_rate:,.2f}" if show_jmd else None)
        s2.metric("Current Portfolio Value", f"US${tot_current:,.2f}",
                  f"J${tot_current * usd_jmd_rate:,.2f}" if show_jmd else None)
        s3.metric("Total Net Profit / Loss", f"US${tot_gain:+,.2f}",
                  f"{tot_gain_pct:+.2f}%" + (f" (J${tot_gain * usd_jmd_rate:+,.0f})" if show_jmd else ""))

        display_cols = [c for c in rows[0].keys() if c != "Promo Hold (180d)"]
        st.dataframe(pd.DataFrame(rows)[display_cols], use_container_width=True, hide_index=True)

        col_exp, col_clr = st.columns([1, 1])
        with col_exp:
            csv_bytes = pd.DataFrame(rows).to_csv(index=False).encode("utf-8")
            st.download_button(
                label="Download Portfolio Ledger (CSV Backup)",
                data=csv_bytes,
                file_name="ncb_usd_portfolio_ledger.csv",
                mime="text/csv"
            )
        with col_clr:
            if st.button("Clear All Logged Purchases"):
                st.session_state.purchase_lots = []
                st.rerun()

with tab_goal:
    st.markdown("#### Reverse Goal Savings Planner (How Much Per Month to Hit Your Target?)")
    st.caption("Enter your target USD or JMD savings goal and timeline to calculate the exact monthly USD deposit needed.")

    g_col1, g_col2 = st.columns([1, 1.5])
    with g_col1:
        goal_currency = st.radio("Goal Currency", ["USD (US$)", "JMD (J$)"], horizontal=True)
        if goal_currency == "USD (US$)":
            target_input = st.number_input("Target Goal Amount (US$)", min_value=200.0, value=5000.0, step=250.0)
            target_usd = target_input
        else:
            target_input = st.number_input("Target Goal Amount (J$)", min_value=50000.0, value=1000000.0, step=50000.0)
            target_usd = target_input / usd_jmd_rate
            st.caption(f"Equals **US${target_usd:,.2f}** at current J${usd_jmd_rate:.2f}/USD")

        goal_start_usd = st.number_input("Starting Lump Sum (US$)", min_value=0.0, value=500.0, step=100.0)
        goal_months = st.slider("Months to Reach Goal", min_value=3, max_value=60, value=24)
        goal_yield = st.number_input("Expected Annual Fund Yield (%)", min_value=0.5, max_value=12.0, value=round(est_xm_yield, 2), step=0.1)

    with g_col2:
        r_m = (goal_yield / 100.0) / 12.0
        fv_start = goal_start_usd * ((1 + r_m) ** goal_months)
        remaining_needed = max(target_usd - fv_start, 0.0)

        if r_m > 0:
            req_monthly_usd = remaining_needed * r_m / (((1 + r_m) ** goal_months) - 1)
        else:
            req_monthly_usd = remaining_needed / goal_months

        total_deposits = goal_start_usd + (req_monthly_usd * goal_months)
        interest_earned = max(target_usd - total_deposits, 0.0)

        gm1, gm2, gm3 = st.columns(3)
        gm1.metric("Required Monthly Deposit", f"US${req_monthly_usd:,.2f}/mo",
                   f"J${req_monthly_usd * usd_jmd_rate:,.0f}/mo" if show_jmd else None)
        gm2.metric("Total Cash You Put In", f"US${total_deposits:,.2f}",
                   f"J${total_deposits * usd_jmd_rate:,.0f}" if show_jmd else None)
        gm3.metric("Free Compound Interest Earned", f"US${interest_earned:,.2f}",
                   f"J${interest_earned * usd_jmd_rate:,.0f}" if show_jmd else None)

        st.success(
            f"**Action Plan:** Starting with **US${goal_start_usd:,.2f}** and depositing **US${req_monthly_usd:,.2f}** "
            f"(~**J${req_monthly_usd * usd_jmd_rate:,.0f}**) each month for **{goal_months} months** at **{goal_yield:.2f}%/yr** "
            f"reaches your **US${target_usd:,.2f}** goal."
        )

with tab_withdraw:
    st.markdown("#### Profit-Harvesting & Early-Exit Penalty / Tax Estimator")
    st.caption("Calculate units to sell for profit harvesting, plus any early-redemption penalty or Jamaican withholding tax if withdrawing early.")

    w_col1, w_col2 = st.columns([1, 1.5])
    with w_col1:
        w_fund = st.selectbox("Select Fund to Redeem From", ["USD Money Market (xM)", "USD Bond (xB)"])
        w_cur_nav = xm_nav if "xM" in w_fund else xb_nav
        w_principal = st.number_input("Original Principal Invested (US$)", min_value=100.0, value=1000.0, step=100.0)
        w_units_owned = st.number_input("Total Units You Currently Own", min_value=1.0, value=round(1050.0 / w_cur_nav, 4), step=10.0, format="%.4f")
        custom_withdraw = st.number_input("Custom Withdrawal Amount (US$, 0 = Profit Only)", min_value=0.0, value=0.0, step=25.0)

        st.markdown("---")
        st.markdown("**Early-Exit & Tax Check**")
        days_invested_w = st.number_input("Days Held So Far", min_value=1, max_value=3650, value=120)
        early_penalty_pct = st.slider("Est. Early-Exit Fee if Locked (%)", 0.0, 3.0, 1.0, 0.25)
        wht_rate_pct = st.slider("Withholding Tax Rate on Gains if <5 Yrs (%)", 0.0, 25.0, 25.0, 5.0)

    with w_col2:
        total_bal_w = w_units_owned * w_cur_nav
        available_profit = max(total_bal_w - w_principal, 0.0)
        target_cash = custom_withdraw if custom_withdraw > 0 else available_profit
        units_to_sell = min(target_cash / w_cur_nav, w_units_owned)
        gross_cash = units_to_sell * w_cur_nav

        min_hold_req = 30 if "xM" in w_fund else 90
        is_early = days_invested_w < min_hold_req
        is_under_5yr = days_invested_w < 1826

        penalty_fee = (gross_cash * (early_penalty_pct / 100.0)) if is_early else 0.0
        profit_portion = min(gross_cash, available_profit)
        tax_deduction = (profit_portion * (wht_rate_pct / 100.0)) if is_under_5yr else 0.0
        net_payout = max(gross_cash - penalty_fee - tax_deduction, 0.0)

        wm1, wm2, wm3 = st.columns(3)
        wm1.metric("Units to Redeem", f"{units_to_sell:,.4f} units", f"Gross: US${gross_cash:,.2f}")
        wm2.metric("Est. Early Fee + Tax", f"-US${penalty_fee + tax_deduction:,.2f}",
                   "Locked (<Min Hold)" if is_early else ("<5 Yrs Tax Window" if is_under_5yr else "Tax-Free & Unlocked"))
        wm3.metric("Estimated Net USD Payout", f"US${net_payout:,.2f}",
                   f"J${net_payout * usd_jmd_rate:,.0f}" if show_jmd else None)

        st.info(
            f"**Breakdown:** Selling **{units_to_sell:,.4f} units** yields **US${gross_cash:,.2f}** gross. "
            f"Early-exit fee: **US${penalty_fee:,.2f}** | Est. tax on gain portion: **US${tax_deduction:,.2f}** | "
            f"Net cash sent to your USD account: **US${net_payout:,.2f}**."
        )

with tab_jmd_battle:
    st.markdown("#### USD Fund vs. JMD Fund Comparison (Currency Breakeven Calculator)")
    st.caption("Compare holding USD in NCB's xM Fund against converting to JMD for NCB's JMD Money Market Fund (M Fund).")

    j_col1, j_col2 = st.columns([1, 1.5])
    with j_col1:
        compare_usd = st.number_input("Starting Amount in USD (US$)", min_value=100.0, value=1000.0, step=100.0)
        usd_yield_in = st.number_input("NCB USD Fund Annual Return (%)", min_value=0.5, max_value=15.0, value=round(est_xm_yield, 2), step=0.1)
        jmd_yield_in = st.number_input("NCB JMD Money Market Return (%)", min_value=1.0, max_value=20.0, value=8.50, step=0.25,
                                       help="NCB's JMD Money Market Fund posted +9.20% YTD in 2026.")
        fx_spread_pct = st.slider("Bank FX Buy/Sell Conversion Spread (%)", 0.5, 4.0, 1.5, 0.25)
        expected_jmd_dep = st.slider("Expected Annual JMD Depreciation (%)", 0.0, 8.0, 3.0, 0.5)

    with j_col2:
        end_usd_keep = compare_usd * (1 + usd_yield_in / 100.0)
        future_fx = usd_jmd_rate * (1 + expected_jmd_dep / 100.0)
        end_keep_in_jmd = end_usd_keep * future_fx

        effective_sell_fx = usd_jmd_rate * (1 - (fx_spread_pct / 200.0))
        start_jmd = compare_usd * effective_sell_fx
        end_jmd = start_jmd * (1 + jmd_yield_in / 100.0)
        effective_buyback_fx = future_fx * (1 + (fx_spread_pct / 200.0))
        end_usd_converted = end_jmd / effective_buyback_fx

        breakeven_fx = end_jmd / end_usd_keep

        jm1, jm2, jm3 = st.columns(3)
        jm1.metric("Keep USD (1-Yr Value)", f"US${end_usd_keep:,.2f}", f"J${end_keep_in_jmd:,.0f} at J${future_fx:.2f}")
        jm2.metric("Convert to JMD (1-Yr Value)", f"US${end_usd_converted:,.2f}", f"{end_usd_converted - end_usd_keep:+,.2f} US$ vs Keeping USD")
        jm3.metric("Breakeven FX Rate in 1 Yr", f"J${breakeven_fx:.2f}", f"Current: J${usd_jmd_rate:.2f}")

        if end_usd_keep > end_usd_converted:
            st.success(f"**Winner: Keep USD (+US${end_usd_keep - end_usd_converted:,.2f} ahead).** With {expected_jmd_dep:.1f}% JMD depreciation and FX conversion spreads, staying in USD beats the higher JMD interest rate.")
        else:
            st.info(f"**Winner: Convert to JMD (+US${end_usd_converted - end_usd_keep:,.2f} ahead).** As long as the exchange rate stays below **J${breakeven_fx:.2f}** in 1 year, the higher JMD return outweighs currency depreciation.")

with tab_sim:
    st.markdown("#### Project Your NCB USD Growth & Test Treasury Rate Shifts")
    sim_col1, sim_col2 = st.columns([1, 2])

    with sim_col1:
        invest_usd = st.number_input("Initial Investment (US$)", min_value=100.0, value=1000.0, step=100.0, key="sim_init")
        if show_jmd:
            st.caption(f"Equivalent to **J${invest_usd * usd_jmd_rate:,.2f}** at J${usd_jmd_rate:.2f}/USD")
        monthly_add_usd = st.number_input("Monthly Contribution (US$)", min_value=0.0, value=100.0, step=50.0)
        months_horizon = st.slider("Holding Period (Months)", min_value=1, max_value=60, value=12)

        st.markdown("---")
        st.markdown("**xB Bond Fund Rate-Shift Simulator**")
        yield_shift_10y = st.slider(
            "Simulated 10-Year Treasury Yield Change (%)",
            min_value=-2.0, max_value=2.0, value=-0.50, step=0.25,
            help="Negative values simulate Fed rate cuts (boosting xB bond prices); positive values simulate rate hikes."
        )
        assumed_duration = st.slider("Est. xB Bond Duration (Years)", 1.5, 6.0, 3.5, 0.5)

    with sim_col2:
        xm_annual_rate = est_xm_yield / 100.0
        xb_base_yield = 0.0333
        xb_price_impact = -assumed_duration * (yield_shift_10y / 100.0)
        xb_effective_annual = xb_base_yield + (xb_price_impact / max(months_horizon / 12.0, 1.0))

        schedule = []
        bal_xm = invest_usd
        bal_xb = invest_usd
        total_contributed = invest_usd

        for m in range(1, months_horizon + 1):
            bal_xm = bal_xm * (1 + xm_annual_rate / 12.0) + (monthly_add_usd if m < months_horizon else 0)
            bal_xb = bal_xb * (1 + xb_effective_annual / 12.0) + (monthly_add_usd if m < months_horizon else 0)
            if m < months_horizon:
                total_contributed += monthly_add_usd
            schedule.append({
                "Month": m,
                "Total Contributed (US$)": round(total_contributed, 2),
                "xM Money Market (US$)": round(bal_xm, 2),
                "xB Bond Scenario (US$)": round(bal_xb, 2)
            })

        proj_df = pd.DataFrame(schedule)
        final_row = proj_df.iloc[-1]

        m1, m2, m3 = st.columns(3)
        m1.metric("Total Cash Put In", f"US${final_row['Total Contributed (US$)']:,.2f}",
                  f"J${final_row['Total Contributed (US$)'] * usd_jmd_rate:,.2f}" if show_jmd else None)
        xm_profit = final_row["xM Money Market (US$)"] - final_row["Total Contributed (US$)"]
        m2.metric(
            f"Projected xM Balance ({est_xm_yield:.2f}%/yr)",
            f"US${final_row['xM Money Market (US$)']:,.2f}",
            f"+US${xm_profit:,.2f} profit" + (f" (J${final_row['xM Money Market (US$)'] * usd_jmd_rate:,.0f})" if show_jmd else "")
        )
        xb_profit = final_row["xB Bond Scenario (US$)"] - final_row["Total Contributed (US$)"]
        m3.metric(
            f"Projected xB Balance ({yield_shift_10y:+.2f}% 10Y shift)",
            f"US${final_row['xB Bond Scenario (US$)']:,.2f}",
            f"{xb_profit:+,.2f} US$" + (f" (J${final_row['xB Bond Scenario (US$)'] * usd_jmd_rate:,.0f})" if show_jmd else "")
        )

        st.line_chart(proj_df.set_index("Month")[["Total Contributed (US$)", "xM Money Market (US$)", "xB Bond Scenario (US$)"]])

with tab_news:
    articles, hawk_score, dove_score = fetch_macro_news()
    st.write(f"**Headline Sentiment Pulse:** {hawk_score} Yield-Rising (Hawkish) headlines vs. {dove_score} Yield-Falling (Dovish) headlines")
    if articles:
        news_df = pd.DataFrame(articles)[["Published", "Headline", "Market Impact"]]
        st.dataframe(news_df, use_container_width=True, hide_index=True)
    else:
        st.info("Could not load live RSS headlines right now. Check your internet connection.")
