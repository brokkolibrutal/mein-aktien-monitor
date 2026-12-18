import json
import os
import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st
import yfinance as yf

SETTINGS_FILE = "settings.json"

# Optionaler manueller Fallback/Override, falls Yahoo für eine ISIN nichts liefert
MANUAL_NAMES = {
    # "US4943681035": "Beispiel AG",
}


def load_settings():
    if os.path.exists(SETTINGS_FILE):
        try:
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def save_settings(ticker_dict):
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(ticker_dict, f)
    except Exception:
        pass


def calculate_rsi(data, window=14):
    delta = data.diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=window).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=window).mean()
    rs = gain / loss
    return 100 - (100 / (1 + rs))


@st.cache_data(ttl=86400, show_spinner=False)
def resolve_symbol_and_name(query: str):
    q = query.strip().upper()
    if q in MANUAL_NAMES:
        return q, MANUAL_NAMES[q]

    symbol = q
    name = None

    # 1. Über Yahoo Finance Search API (hilft besonders bei ISINs)
    try:
        resp = requests.get(
            "https://query2.finance.yahoo.com/v1/finance/search",
            params={"q": q, "quotesCount": 5, "newsCount": 0},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=6,
        )
        if resp.ok:
            quotes = resp.json().get("quotes") or []
            if quotes:
                best = quotes[0]
                symbol = (best.get("symbol") or q).upper()
                name = best.get("shortname") or best.get("longname")
    except Exception:
        pass

    # 2. Ergänzung/Absicherung über yfinance info
    if not name:
        try:
            info = yf.Ticker(symbol).info or {}
            name = info.get("shortName") or info.get("longName")
        except Exception:
            pass

    return symbol, (name[:28] if name else None)


st.set_page_config(page_title="Brokkoli Aktien-Monitor", layout="wide")

saved_tickers = load_settings()

st.title("📊 Brokkoli Aktien-Monitor Pro")

with st.sidebar:
    st.header("Konfiguration")
    period = st.selectbox(
        "Zeitraum",
        options=["1mo", "1y", "3y"],
        index=1,
        format_func=lambda x: "1 Monat" if x == "1mo" else "1 Jahr" if x == "1y" else "3 Jahre",
    )

    st.divider()
    tickers_input = []
    current_input_values = {}
    for i in range(30):
        key = f"ticker_{i}"
        val = st.text_input(f"Stock {i+1}", value=saved_tickers.get(key, ""), key=key)
        cleaned = val.strip().upper()
        current_input_values[key] = cleaned
        if cleaned:
            tickers_input.append(cleaned)

if tickers_input:
    save_settings(current_input_values)
    cols = st.columns(2, gap="small")

    for idx, raw_ticker in enumerate(tickers_input):
        with cols[idx % 2]:
            try:
                resolved_ticker, resolved_name = resolve_symbol_and_name(raw_ticker)
                t_obj = yf.Ticker(resolved_ticker)
                data = t_obj.history(period="4y")
                if data.empty:
                    st.error(f"Keine Daten für {raw_ticker}")
                    continue

                info = t_obj.info or {}
                name = (
                    resolved_name
                    or info.get("shortName")
                    or info.get("longName")
                )

                data["SMA200"] = data["Close"].rolling(window=200).mean()
                data["RSI"] = calculate_rsi(data["Close"])

                curr_price = data["Close"].iloc[-1]
                curr_sma = data["SMA200"].iloc[-1]
                curr_rsi = data["RSI"].iloc[-1]
                dist_sma = ((curr_price - curr_sma) / curr_sma) * 100

                rsi_signal = "🟢" if curr_rsi < 35 else "🔴" if curr_rsi > 65 else "⚪"
                trend_signal = "✅" if curr_price > curr_sma else "❌"

                rule_of_40_str = ""
                try:
                    rev_growth = info.get("revenueGrowth")
                    ebitda_margin = info.get("ebitdaMargins")
                    if rev_growth is not None and ebitda_margin is not None:
                        r40_score = (rev_growth + ebitda_margin) * 100
                        r40_signal = "🚀" if r40_score >= 40 else "⚪"
                        rule_of_40_str = f" | **R40:** {r40_score:.1f}% {r40_signal}"
                except Exception:
                    pass

                if name and name.upper() != raw_ticker:
                    st.markdown(f"#### {name[:28]} ({raw_ticker})")
                else:
                    st.markdown(f"#### {raw_ticker}")

                if period == "1mo":
                    plot_data = data.tail(30)
                elif period == "1y":
                    plot_data = data.tail(252)
                else:
                    plot_data = data.tail(252 * 3)

                fig = go.Figure()
                fig.add_trace(
                    go.Scatter(
                        x=plot_data.index,
                        y=plot_data["Close"],
                        name="Kurs",
                        line=dict(color="#00d1ff", width=2),
                    )
                )
                fig.add_trace(
                    go.Scatter(
                        x=plot_data.index,
                        y=plot_data["SMA200"],
                        name="200d",
                        line=dict(color="red", dash="dot", width=1.5),
                    )
                )

                fig.update_layout(
                    height=260,
                    template="plotly_dark",
                    showlegend=False,
                    margin=dict(l=0, r=0, t=10, b=0),
                    xaxis=dict(showgrid=False),
                )

                st.plotly_chart(fig, use_container_width=True, key=f"chart_{idx}_{raw_ticker}")

                news_url = f"https://finance.yahoo.com/quote/{resolved_ticker}/news"
                st.markdown(
                    f"**P:** {curr_price:.2f} | **RSI:** {curr_rsi:.1f} {rsi_signal} | "
                    f"**200d:** {dist_sma:+.1f}% {trend_signal}{rule_of_40_str} | [📰 News]({news_url})"
                )

                st.divider()

            except Exception as e:
                st.error(f"Fehler bei {raw_ticker}: {e}")
else:
    st.info("👈 Bitte gib Ticker oder ISINs in der Sidebar ein.")
