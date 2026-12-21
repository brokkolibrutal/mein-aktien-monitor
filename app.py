import json
import os
import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st
import yfinance as yf

SETTINGS_FILE = "settings.json"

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

    if not name:
        try:
            info = yf.Ticker(symbol).info or {}
            name = info.get("shortName") or info.get("longName")
        except Exception:
            pass

    return symbol, (name[:28] if name else None)


@st.cache_data(ttl=86400, show_spinner=False)
def get_revenue_and_ebit(symbol: str):
    """Lädt jährlichen Umsatz und Gewinn (EBIT) aus Yahoo Finance."""
    t_obj = yf.Ticker(symbol)
    stmt = t_obj.income_stmt
    if stmt is None or stmt.empty:
        return None, None

    rev_row = next((r for r in ["Total Revenue", "Operating Revenue"] if r in stmt.index), None)
    ebit_row = next((r for r in ["EBIT", "Operating Income", "Net Income"] if r in stmt.index), None)

    if not rev_row and not ebit_row:
        return None, None

    years = []
    revenues = []
    ebits = []

    for col in sorted(stmt.columns):
        year_label = str(col.year) if hasattr(col, "year") else str(col)[:4]
        rev_val = stmt.loc[rev_row, col] if rev_row else None
        ebit_val = stmt.loc[ebit_row, col] if ebit_row else None

        years.append(year_label)
        revenues.append(float(rev_val) if pd.notna(rev_val) else 0.0)
        ebits.append(float(ebit_val) if pd.notna(ebit_val) else 0.0)

    info = t_obj.info or {}
    currency = info.get("financialCurrency") or info.get("currency")
    if not currency:
        currency = "EUR" if symbol.upper().endswith(".DE") else "USD"
    elif symbol.upper().endswith(".DE") and currency == "USD":
        currency = "EUR"

    df = pd.DataFrame({
        "Jahr": years[-4:],
        "Gewinn": ebits[-4:],
        "Umsatz": revenues[-4:],
    })
    return df, currency


def build_financials_chart(df: pd.DataFrame, currency: str):
    """Erstellt das Balkendiagramm 'Umsatz & Gewinn (EBIT)'."""
    max_val = max(df["Umsatz"].abs().max(), df["Gewinn"].abs().max())
    if max_val >= 1e9:
        divisor, unit = 1e9, "Mrd."
    else:
        divisor, unit = 1e6, "Mio."

    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=df["Jahr"],
        y=df["Gewinn"] / divisor,
        name=f"Gewinn [{currency}]",
        marker_color="#0073b7",
        hovertemplate=f"%{{y:.2f}} {unit} {currency}<extra>Gewinn (EBIT)</extra>",
    ))
    fig.add_trace(go.Bar(
        x=df["Jahr"],
        y=df["Umsatz"] / divisor,
        name=f"Umsatz [{currency}]",
        marker_color="#a80d00",
        hovertemplate=f"%{{y:.2f}} {unit} {currency}<extra>Umsatz</extra>",
    ))

    fig.update_layout(
        title=dict(text="Umsatz & Gewinn (EBIT)", font=dict(size=15)),
        barmode="group",
        bargap=0.10,       # ~10% Lücke zwischen den Jahresblöcken
        bargroupgap=0.0,   # Blau und Rot direkt nebeneinander ohne Lücke
        height=300,
        autosize=True,
        template="plotly_dark",
        margin=dict(l=10, r=10, t=40, b=52),
        legend=dict(
            orientation="h",
            yanchor="top",
            y=-0.20,
            xanchor="center",
            x=0.5,
            font=dict(size=11),
        ),
        yaxis=dict(ticksuffix=f" {unit}", showgrid=True, automargin=True),
        xaxis=dict(type="category", automargin=True, tickangle=0),
    )
    return fig


st.set_page_config(page_title="Brokkoli Aktien-Monitor", layout="wide")

st.markdown(
    """
    <style>
    div[data-testid="stPopoverBody"] {
        width: min(430px, 88vw) !important;
        max-width: 88vw !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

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
                name = resolved_name or info.get("shortName") or info.get("longName")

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
                info_col, btn_col = st.columns([3.2, 1.3], vertical_alignment="center")
                with info_col:
                    st.markdown(
                        f"**P:** {curr_price:.2f} | **RSI:** {curr_rsi:.1f} {rsi_signal} | "
                        f"**200d:** {dist_sma:+.1f}% {trend_signal}{rule_of_40_str} | [📰 News]({news_url})"
                    )
                with btn_col:
                    with st.popover("📊 Umsatz/Gewinn", use_container_width=True):
                        fin_df, currency = get_revenue_and_ebit(resolved_ticker)
                        if fin_df is not None and not fin_df.empty:
                            fin_fig = build_financials_chart(fin_df, currency)
                            st.plotly_chart(
                                fin_fig,
                                use_container_width=True,
                                key=f"fin_{idx}_{raw_ticker}",
                            )
                        else:
                            st.info(f"Keine Umsatz-/EBIT-Daten für {resolved_ticker} verfügbar.")

                st.divider()

            except Exception as e:
                st.error(f"Fehler bei {raw_ticker}: {e}")
else:
    st.info("👈 Bitte gib Ticker oder ISINs in der Sidebar ein.")
