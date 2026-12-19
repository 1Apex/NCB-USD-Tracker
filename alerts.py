import pandas as pd
import requests
import os

# ---------------------------------------------------------
# COMPANION TELEGRAM ALERT SCRIPT FOR NCB USD FUNDS
# Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID as environment
# variables (e.g. in GitHub Actions Secrets or Windows/Mac).
# ---------------------------------------------------------
BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "YOUR_BOT_TOKEN_HERE")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "YOUR_CHAT_ID_HERE")

def get_fred_latest(series_id: str):
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
    df = pd.read_csv(url)
    df.columns = ["DATE", series_id]
    df[series_id] = pd.to_numeric(df[series_id], errors="coerce")
    df = df.dropna().reset_index(drop=True)
    latest = df.iloc[-1][series_id]
    prev_30d = df.iloc[-22][series_id] if len(df) >= 22 else df.iloc[0][series_id]
    return latest, latest - prev_30d

def send_telegram(message: str):
    if "YOUR_BOT_TOKEN" in BOT_TOKEN:
        print("Telegram credentials not set. Printing alert below:\n")
        print(message)
        return
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    resp = requests.post(url, json={"chat_id": CHAT_ID, "text": message, "parse_mode": "Markdown"}, timeout=10)
    resp.raise_for_status()
    print("Alert sent successfully!")

if __name__ == "__main__":
    y3m, d3m = get_fred_latest("DGS3MO")
    y10y, d10y = get_fred_latest("DGS10")
    est_xm = max(y3m - 1.35, 0.0)

    if d10y <= -0.15:
        signal = "BUY SIGNAL FOR NCB xB BOND FUND: 10Y Treasury yield dropped sharply over 30d."
    elif d10y >= 0.15:
        signal = "FAVOR NCB xM MONEY MARKET: 10Y Treasury yield jumped, pressuring bond prices."
    else:
        signal = "HOLD STEADY: Treasury yields are stable; keep collecting daily xM interest."

    msg = (
        f"*NCB USD Fund Daily Treasury Pulse*\n"
        f"- 3-Month T-Bill: *{y3m:.2f}%* ({d3m:+.2f}% 30d)\n"
        f"- Est. NCB xM Net Yield: *{est_xm:.2f}%*\n"
        f"- 10-Year Treasury: *{y10y:.2f}%* ({d10y:+.2f}% 30d)\n\n"
        f"*Signal:* {signal}"
    )
    send_telegram(msg)
