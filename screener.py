import streamlit as st
import yfinance as yf
import pandas as pd
from datetime import datetime, timedelta

st.set_page_config(page_title="Stock Screener", layout="wide")

st.title("📊 Stock Screener")
st.caption("מניות ו-ETF ממוינות לפי אינדיקטורים")

# ─────────────────────────────────────────
# טעינת רשימת המניות
# ─────────────────────────────────────────
@st.cache_data(ttl=3600)
def load_tickers():
    try:
        df = pd.read_csv("stocks.csv")
        return df["ticker"].dropna().str.upper().tolist()
    except Exception:
        return ["AAPL", "MSFT", "TSLA", "INTC", "META", "AMZN", "QQQ", "SPY"]

# ─────────────────────────────────────────
# שליפת דאטה מ-yfinance
# ─────────────────────────────────────────
@st.cache_data(ttl=3600, show_spinner=False)
def fetch_data(ticker):
    try:
        t = yf.Ticker(ticker)
        hist = t.history(period="3mo")
        if hist.empty or len(hist) < 2:
            return None

        info = t.info

        today_price   = hist["Close"].iloc[-1]
        yesterday     = hist["Close"].iloc[-2]
        month_ago     = hist["Close"].iloc[-22] if len(hist) >= 22 else hist["Close"].iloc[0]

        day_change_pct   = (today_price - yesterday) / yesterday * 100
        month_change_pct = (today_price - month_ago) / month_ago * 100

        # מכפיל רווח vs תעשייה
        pe_ratio      = info.get("trailingPE") or info.get("forwardPE")
        sector        = info.get("sector", "N/A")
        industry      = info.get("industry", "N/A")
        industry_pe   = info.get("industryPE")   # לא תמיד קיים
        name          = info.get("shortName", ticker)

        return {
            "ticker":           ticker,
            "name":             name,
            "sector":           sector,
            "industry":         industry,
            "price":            round(today_price, 2),
            "day_change_pct":   round(day_change_pct, 2),
            "month_change_pct": round(month_change_pct, 2),
            "pe_ratio":         round(pe_ratio, 1) if pe_ratio else None,
            "industry_pe":      round(industry_pe, 1) if industry_pe else None,
        }
    except Exception:
        return None

# ─────────────────────────────────────────
# חישוב אינדיקטורים
# ─────────────────────────────────────────
def compute_indicators(row, sector_pe_map):
    ind1 = row["day_change_pct"] < -2.0

    ind2 = row["month_change_pct"] < -10.0

    # מכפיל נמוך: pe נמוך ב-20% לפחות מממוצע הסקטור
    if row["pe_ratio"] and row["sector"] in sector_pe_map and sector_pe_map[row["sector"]]:
        ind3 = row["pe_ratio"] < sector_pe_map[row["sector"]] * 0.80
    else:
        ind3 = False

    score = sum([ind1, ind2, ind3])
    return ind1, ind2, ind3, score

# ─────────────────────────────────────────
# UI – פילטרים
# ─────────────────────────────────────────
col1, col2, col3 = st.columns([2, 2, 2])
with col1:
    min_score = st.selectbox("סנן לפי מינימום אינדיקטורים", [0, 1, 2, 3], index=0,
                             format_func=lambda x: f"הכל" if x == 0 else f"לפחות {x}")
with col2:
    sort_col = st.selectbox("מיון לפי", ["ציון", "שינוי יומי %", "שינוי חודשי %"])
with col3:
    refresh = st.button("🔄 רענן דאטה")
    if refresh:
        st.cache_data.clear()

# ─────────────────────────────────────────
# טעינה וחישוב
# ─────────────────────────────────────────
tickers = load_tickers()

progress = st.progress(0, text="טוען נתונים...")
rows = []
for i, t in enumerate(tickers):
    data = fetch_data(t)
    if data:
        rows.append(data)
    progress.progress((i + 1) / len(tickers), text=f"טוען {t}...")

progress.empty()

if not rows:
    st.error("לא נטענו נתונים. בדוק את קובץ stocks.csv")
    st.stop()

df = pd.DataFrame(rows)

# ממוצע P/E לפי סקטור (מתוך הדאטה עצמו)
sector_pe_map = (
    df.dropna(subset=["pe_ratio"])
      .groupby("sector")["pe_ratio"]
      .median()
      .to_dict()
)

# הוסף עמודות אינדיקטורים
results = df.apply(
    lambda r: compute_indicators(r, sector_pe_map), axis=1, result_type="expand"
)
results.columns = ["ירידה >2% ביום", "ירידה >10% בחודש", "מכפיל נמוך vs סקטור", "score"]
df = pd.concat([df, results], axis=1)

# פילטור ומיון
df = df[df["score"] >= min_score]
sort_map = {"ציון": "score", "שינוי יומי %": "day_change_pct", "שינוי חודשי %": "month_change_pct"}
df = df.sort_values(sort_map[sort_col], ascending=(sort_col != "ציון"))

# ─────────────────────────────────────────
# Summary metrics
# ─────────────────────────────────────────
m1, m2, m3, m4 = st.columns(4)
m1.metric("סה\"כ מניות", len(df))
m2.metric("עם אינדיקטור פעיל", len(df[df["score"] >= 1]))
m3.metric("2+ אינדיקטורים", len(df[df["score"] >= 2]))
m4.metric("כל 3 אינדיקטורים", len(df[df["score"] == 3]))

st.divider()

# ─────────────────────────────────────────
# טבלה
# ─────────────────────────────────────────
def style_bool(v):
    if v is True:
        return "background-color: #FCEBEB; color: #A32D2D; font-weight: 600; text-align: center;"
    return "color: #aaa; text-align: center;"

def style_change(v):
    if isinstance(v, float):
        if v < -2:
            return "color: #A32D2D; font-weight: 600;"
        elif v > 0:
            return "color: #3B6D11;"
    return ""

def style_score(v):
    colors = {0: "", 1: "color: #BA7517; font-weight: 600;",
              2: "color: #E24B4A; font-weight: 600;",
              3: "color: #A32D2D; font-weight: 600; background: #FCEBEB;"}
    return colors.get(v, "")

display_cols = {
    "ticker": "טיקר",
    "name": "שם",
    "sector": "סקטור",
    "price": "מחיר $",
    "day_change_pct": "יומי %",
    "month_change_pct": "חודשי %",
    "pe_ratio": "P/E",
    "ירידה >2% ביום": "📉 יומי >2%",
    "ירידה >10% בחודש": "📉 חודשי >10%",
    "מכפיל נמוך vs סקטור": "💰 מכפיל נמוך",
    "score": "⭐ ציון",
}

display_df = df[list(display_cols.keys())].rename(columns=display_cols)

# פורמט bool לטקסט
for col in ["📉 יומי >2%", "📉 חודשי >10%", "💰 מכפיל נמוך"]:
    display_df[col] = display_df[col].map({True: "✓", False: "–"})

styled = (
    display_df.style
    .applymap(lambda v: "color: #A32D2D; font-weight: 600; text-align:center;" if v == "✓" else "color: #ccc; text-align:center;",
              subset=["📉 יומי >2%", "📉 חודשי >10%", "💰 מכפיל נמוך"])
    .applymap(style_change, subset=["יומי %", "חודשי %"])
    .applymap(style_score, subset=["⭐ ציון"])
    .format({"מחיר $": "${:.2f}", "יומי %": "{:+.1f}%", "חודשי %": "{:+.1f}%",
             "P/E": lambda x: f"{x:.1f}" if pd.notna(x) else "–"})
)

st.dataframe(styled, use_container_width=True, hide_index=True)

st.caption(f"עודכן: {datetime.now().strftime('%H:%M:%S')} | מקור: Yahoo Finance")
