import streamlit as st
import pandas as pd
import numpy as np
import requests
import logging
import sys
from urllib.parse import quote
from datetime import datetime, date
from dateutil.relativedelta import relativedelta
from matplotlib.colors import LinearSegmentedColormap

try:
    import yfinance as yf
except ImportError:
    yf = None

# ============================================================================
# PAGE CONFIG
# ============================================================================
st.set_page_config(
    page_title="MIRA Money — Daily Dashboard",
    page_icon="📊",
    layout="wide"
)

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s', stream=sys.stdout)

# ============================================================================
# THEME / STYLING  (MIRA navy + gold)
# ============================================================================
NAVY = "#0B1F3A"
NAVY_LIGHT = "#132C4F"
GOLD = "#C9A227"
GOLD_LIGHT = "#E4C765"

st.markdown(f"""
<style>
    .block-container {{ padding-top: 1.6rem; padding-bottom: 3rem; }}
    h1, h2, h3 {{ color: {NAVY}; font-family: 'Georgia', serif; }}
    h4, h5 {{ color: {NAVY}; }}
    .mira-header {{
        background: linear-gradient(135deg, {NAVY} 0%, {NAVY_LIGHT} 100%);
        padding: 1.6rem 2rem; border-radius: 14px; margin-bottom: 1.4rem;
        box-shadow: 0 4px 18px rgba(11,31,58,0.25);
    }}
    .mira-header h1 {{ color: white; margin: 0; font-size: 1.9rem; }}
    .mira-header p {{ color: {GOLD_LIGHT}; margin: 0.3rem 0 0 0; font-size: 0.95rem; }}
    div[data-testid="stMetric"] {{
        background: #ffffff; border: 1px solid #e8e4d8; border-left: 4px solid {GOLD};
        border-radius: 10px; padding: 0.8rem 1rem 0.6rem 1rem;
        box-shadow: 0 2px 8px rgba(11,31,58,0.06);
    }}
    div[data-testid="stMetricLabel"] {{ color: {NAVY}; font-weight: 600; }}
    .stTabs [data-baseweb="tab-list"] {{ gap: 4px; }}
    .stTabs [data-baseweb="tab"] {{
        background-color: #f4f1e8; border-radius: 8px 8px 0 0; padding: 0.5rem 1.2rem;
        font-weight: 600; color: {NAVY};
    }}
    .stTabs [aria-selected="true"] {{ background-color: {NAVY}; color: white !important; }}
    .category-badge {{
        display: inline-block; background: {NAVY}; color: {GOLD_LIGHT}; font-weight: 600;
        padding: 0.25rem 0.9rem; border-radius: 20px; font-size: 0.92rem; margin: 0.6rem 0 0.5rem 0;
    }}
    .section-note {{ color: #6b6b6b; font-size: 0.85rem; font-style: italic; }}
</style>
""", unsafe_allow_html=True)

TRAILING_COLS_ORDER = ['MTD', 'YTD', '1 Month', '3 Months', '6 Months', '1 Year', '3 Years', '5 Years']
excel_cmap = LinearSegmentedColormap.from_list("excel_like", ["#f8696b", "#ffeb84", "#63be7b"])

INDICES = {
    "Nifty 50 TRI": "147794",
    "Nifty 500 TRI": "147625",
    "Smallcap 250 TRI": "147623",
    "Midcap 150 TRI": "147622",
    "Sensex TRI": "119065"
}

SECTOR_INDICES = {
    "Nifty Bank": "^NSEBANK", "Nifty IT": "^CNXIT", "Nifty Auto": "^CNXAUTO",
    "Nifty Pharma": "^CNXPHARMA", "Nifty FMCG": "^CNXFMCG", "Nifty Metal": "^CNXMETAL",
    "Nifty Energy": "^CNXENERGY", "Nifty Realty": "^CNXREALTY",
}

NIFTY_TICKER = "^NSEI"
VIX_TICKER = "^INDIAVIX"
US10Y_TICKER = "^TNX"
USDINR_TICKER = "USDINR=X"
GOLD_TICKER = "GOLDBEES.NS"
SILVER_TICKER = "SILVERBEES.NS"
FRED_INDIA_10Y = "INDIRLTLT01STM"   # OECD, via FRED — monthly, free, no manual entry

ALL_YF_TICKERS = [NIFTY_TICKER, VIX_TICKER, US10Y_TICKER, USDINR_TICKER, GOLD_TICKER, SILVER_TICKER] \
                 + list(SECTOR_INDICES.values())

# ============================================================================
# GOOGLE SHEET LOADERS  (fund lists only — no manual macro data)
# ============================================================================

def _sheet_csv_url(sheet_id, tab_name):
    return f"https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq?tqx=out:csv&sheet={quote(tab_name)}"


@st.cache_data(ttl="1h", show_spinner="Loading fund list from Google Sheet...")
def read_fund_list_sheet(sheet_id, tab_name):
    url = _sheet_csv_url(sheet_id, tab_name)
    try:
        df = pd.read_csv(url, dtype=str)
    except Exception as e:
        st.error(f"Could not read tab '{tab_name}' from the Google Sheet. Error: {e}")
        return pd.DataFrame(columns=['Scheme Code', 'Category'])

    df.columns = [str(c).strip() for c in df.columns]
    if 'Scheme Code' not in df.columns:
        df = df.rename(columns={df.columns[0]: 'Scheme Code'})
    df['Scheme Code'] = df['Scheme Code'].astype(str).str.strip()
    df = df[df['Scheme Code'].notna() & (df['Scheme Code'] != '') & (df['Scheme Code'].str.lower() != 'nan')]

    if 'Category' not in df.columns:
        df['Category'] = tab_name
    df['Category'] = df['Category'].fillna(tab_name).replace('', tab_name)

    return df[['Scheme Code', 'Category']].drop_duplicates(subset='Scheme Code')


# ============================================================================
# MFAPI LOADERS (NAV history + scheme names)
# ============================================================================

@st.cache_data(ttl="6h")
def get_names_from_codes(scheme_codes_list):
    names = {}
    for code in scheme_codes_list:
        try:
            response = requests.get(f"https://api.mfapi.in/mf/{code}", timeout=10)
            if response.status_code == 200:
                names[str(code)] = response.json().get("meta", {}).get("scheme_name", f"Unknown: {code}")
            else:
                names[str(code)] = f"Unknown: {code}"
        except Exception as e:
            logging.warning(f"Error fetching scheme name for {code}: {e}")
            names[str(code)] = f"Unknown: {code}"
    return names


@st.cache_data(ttl="1h", show_spinner="Fetching NAV history...")
def fetch_nav_history(scheme_codes_tuple):
    all_nav_history = {}
    progress_bar = st.progress(0, text="Fetching NAVs...")
    for i, code in enumerate(scheme_codes_tuple):
        try:
            response = requests.get(f"https://api.mfapi.in/mf/{code}", timeout=15)
            if response.status_code == 200:
                nav_data = response.json().get("data", [])
                if nav_data:
                    df = pd.DataFrame(nav_data)
                    df['date'] = pd.to_datetime(df['date'], dayfirst=True, errors='coerce')
                    df['nav'] = pd.to_numeric(df['nav'], errors='coerce')
                    df = df.dropna().set_index('date').sort_index()
                    all_nav_history[code] = df['nav']
        except Exception as e:
            logging.warning(f"Exception fetching NAV history for {code}: {e}")
        finally:
            progress_bar.progress((i + 1) / len(scheme_codes_tuple), text=f"Fetching NAVs... ({i+1}/{len(scheme_codes_tuple)})")
    progress_bar.empty()
    return all_nav_history


# ============================================================================
# YAHOO FINANCE LOADER (batched, single call, browser-impersonated session)
# ============================================================================

def _build_yf_session():
    """Uses curl_cffi with a Chrome TLS fingerprint if available — meaningfully reduces
    the chance of Yahoo Finance blocking requests coming from a shared cloud IP."""
    try:
        from curl_cffi import requests as cffi_requests
        return cffi_requests.Session(impersonate="chrome")
    except Exception:
        return None


@st.cache_data(ttl="1h", show_spinner="Fetching live market data from Yahoo Finance...")
def fetch_yf_batch(tickers, start="2015-01-01"):
    """One batched download call for all yfinance tickers, to minimise rate-limit risk."""
    if yf is None:
        return {}
    session = _build_yf_session()
    try:
        data = yf.download(tickers=list(tickers), start=start, progress=False,
                            auto_adjust=True, group_by='ticker', threads=True,
                            session=session)
    except Exception as e:
        logging.warning(f"Batch yfinance download failed: {e}")
        return {}

    result = {}
    if data is None or data.empty:
        return result
    if isinstance(data.columns, pd.MultiIndex):
        for t in tickers:
            try:
                s = data[t]['Close'].dropna()
                s.index = pd.to_datetime(s.index)
                result[t] = s
            except Exception:
                result[t] = pd.Series(dtype=float)
    else:
        try:
            s = data['Close'].dropna()
            s.index = pd.to_datetime(s.index)
            result[tickers[0]] = s
        except Exception:
            pass
    return result


@st.cache_data(ttl="1h", show_spinner=False)
def fetch_nifty_pe_current_fallback():
    """Last-resort current-only Nifty 50 PE, straight from Yahoo's quote summary."""
    if yf is None:
        return None
    try:
        info = yf.Ticker(NIFTY_TICKER).info
        return info.get('trailingPE') or info.get('forwardPE')
    except Exception:
        return None


@st.cache_data(ttl="12h", show_spinner="Fetching Nifty 50 PE history...")
def fetch_nifty_pe_history():
    """Full Nifty 50 PE history from NSE's official (free, no-login) indices PE/PB/Div API,
    via the nsepython wrapper, which already handles NSE's session-cookie requirements."""
    try:
        from nsepython import index_pe_pb_div
        end = datetime.today()
        start = end - relativedelta(years=7)
        df = index_pe_pb_div("NIFTY 50", start.strftime("%d-%b-%Y"), end.strftime("%d-%b-%Y"))
        if df is None or len(df) == 0:
            raise ValueError("empty response")
        df = df.copy()
        df.columns = [str(c).strip() for c in df.columns]
        date_col = next((c for c in df.columns if 'date' in c.lower()), df.columns[0])
        pe_col = next((c for c in df.columns if c.lower().replace(' ', '') in ('p/e', 'pe', 'peratio')), None)
        if pe_col is None:
            pe_col = next((c for c in df.columns if 'pe' in c.lower()), None)
        if pe_col is None:
            raise ValueError("no PE column found")
        df[date_col] = pd.to_datetime(df[date_col], errors='coerce', dayfirst=True)
        df[pe_col] = pd.to_numeric(df[pe_col], errors='coerce')
        df = df.dropna(subset=[date_col, pe_col]).sort_values(date_col).set_index(date_col)
        return df[pe_col]
    except Exception as e:
        logging.warning(f"NSE Nifty PE history fetch failed: {e}")
        fallback = fetch_nifty_pe_current_fallback()
        if fallback:
            return pd.Series({pd.Timestamp(datetime.today().date()): fallback})
        return pd.Series(dtype=float)


@st.cache_data(ttl="24h", show_spinner="Fetching India 10Y G-Sec yield...")
def fetch_fred_series(series_id):
    """Free, public, no-key CSV export from FRED — used for India's 10Y G-Sec yield,
    since there is no free daily API for it. FRED updates monthly for this series."""
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
    try:
        df = pd.read_csv(url)
        df.columns = ['date', 'value']
        df['date'] = pd.to_datetime(df['date'], errors='coerce')
        df['value'] = pd.to_numeric(df['value'], errors='coerce')
        df = df.dropna().sort_values('date').set_index('date')
        return df['value']
    except Exception as e:
        logging.warning(f"FRED fetch failed for {series_id}: {e}")
        return pd.Series(dtype=float)


# ============================================================================
# CALCULATIONS
# ============================================================================

def truncate_series(series, as_of):
    if series is None or series.empty:
        return series
    return series[series.index <= pd.Timestamp(as_of)]


def calculate_trailing_returns(series):
    returns = {}
    series = series.sort_index().dropna()
    if len(series) < 2:
        return pd.Series(dtype=float)

    end_date, end_value = series.index[-1], series.iloc[-1]

    special_periods = {
        'MTD': datetime(end_date.year, end_date.month, 1),
        'YTD': pd.to_datetime(f'{end_date.year - 1}-12-31')
    }
    for period_name, start_date_target in special_periods.items():
        try:
            position = series.index.get_indexer([start_date_target], method='pad')[0]
            actual_start_date, start_value = series.index[position], series.iloc[position]
            if pd.notna(start_value) and start_value > 0 and actual_start_date < end_date:
                returns[period_name] = (end_value / start_value) - 1
        except (IndexError, KeyError):
            continue

    periods = {
        '1 Month': relativedelta(months=1), '3 Months': relativedelta(months=3), '6 Months': relativedelta(months=6),
        '1 Year': relativedelta(years=1), '3 Years': relativedelta(years=3), '5 Years': relativedelta(years=5)
    }
    for period_name, delta in periods.items():
        start_date_target = end_date - delta
        try:
            position = series.index.get_indexer([start_date_target], method='pad')[0]
            actual_start_date, start_value = series.index[position], series.iloc[position]
            if pd.notna(start_value) and start_value > 0 and actual_start_date < end_date:
                days_in_period = (end_date - actual_start_date).days
                if (delta.years is not None and delta.years >= 1) or \
                   (delta.months is not None and delta.months >= 12 and days_in_period > 200):
                    returns[period_name] = ((end_value / start_value) ** (365.25 / days_in_period)) - 1
                else:
                    returns[period_name] = (end_value / start_value) - 1
        except (IndexError, KeyError):
            continue

    return pd.Series(returns)


def style_table(styler, format_str, na_rep, cmap):
    cols = list(styler.data.columns)
    styler.format(format_str, subset=cols, na_rep=na_rep)
    styler.background_gradient(cmap=cmap, subset=cols, axis=0)
    styler.set_properties(**{'text-align': 'left'}, subset=pd.IndexSlice[:, :])
    return styler


def get_value_at_lag(series, end_date, delta):
    series = series.sort_index().dropna()
    if series.empty:
        return None, None
    target = end_date - delta
    try:
        pos = series.index.get_indexer([target], method='pad')[0]
        if pos == -1:
            return None, None
        return series.index[pos], series.iloc[pos]
    except Exception:
        return None, None


def pct_change_last(series):
    series = series.dropna().sort_index()
    if len(series) < 2:
        return None, None
    return series.iloc[-1], (series.iloc[-1] / series.iloc[-2] - 1)


def build_macro_row(label, series):
    series = series.dropna().sort_index() if series is not None else pd.Series(dtype=float)
    row = {"Macro Factor": label}
    if series.empty:
        row["Current"] = np.nan
        for p in ["1M", "3M", "6M", "1Y"]:
            row[f"{p} Ago"] = np.nan
            row[f"{p} % Chg"] = np.nan
        return row

    end_date = series.index[-1]
    current = series.iloc[-1]
    row["Current"] = current

    periods = {"1M": relativedelta(months=1), "3M": relativedelta(months=3),
               "6M": relativedelta(months=6), "1Y": relativedelta(years=1)}
    for p_label, delta in periods.items():
        _, val = get_value_at_lag(series, end_date, delta)
        row[f"{p_label} Ago"] = val
        row[f"{p_label} % Chg"] = (current - val) / val if (val is not None and pd.notna(val) and val != 0) else np.nan
    return row


def style_macro_table(df):
    df = df.set_index("Macro Factor")
    pct_cols = [c for c in df.columns if "% Chg" in c]
    val_cols = [c for c in df.columns if c not in pct_cols]
    fmt = {c: '{:,.2f}' for c in val_cols}
    fmt.update({c: '{:+.2%}' for c in pct_cols})
    styler = df.style.format(fmt, na_rep='N/A')
    styler.background_gradient(cmap=excel_cmap, subset=pct_cols, axis=0)
    styler.set_properties(**{'text-align': 'left'}, subset=pd.IndexSlice[:, :])
    return styler


def display_fund_group(fund_df, navs_df, fund_names_map):
    if fund_df.empty:
        st.info("No funds listed on this tab of the Google Sheet yet.")
        return
    for category, group in fund_df.groupby('Category'):
        st.markdown(f'<div class="category-badge">{category}</div>', unsafe_allow_html=True)
        codes = group['Scheme Code'].tolist()
        trailing = {}
        for code in codes:
            if code in navs_df.columns:
                trailing[code] = calculate_trailing_returns(navs_df[code])
        if not trailing:
            st.info(f"No NAV data available yet for the funds in **{category}**.")
            continue

        df = pd.DataFrame(trailing).T
        df.index = df.index.map(lambda c: fund_names_map.get(c, c))
        final_cols = [c for c in TRAILING_COLS_ORDER if c in df.columns]
        df = df[final_cols]

        if len(df) > 1:
            df.loc["Category Average"] = df.mean(numeric_only=True)

        st.dataframe(style_table(df.style, '{:.2%}', 'N/A', excel_cmap), use_container_width=True)


def render_indices_table(navs_df, as_of):
    idx_trailing = {}
    for name, code in INDICES.items():
        if code in navs_df.columns:
            idx_trailing[name] = calculate_trailing_returns(truncate_series(navs_df[code], as_of))
    if idx_trailing:
        idx_df = pd.DataFrame(idx_trailing).T
        final_cols = [c for c in TRAILING_COLS_ORDER if c in idx_df.columns]
        st.dataframe(style_table(idx_df[final_cols].style, '{:.2%}', 'N/A', excel_cmap), use_container_width=True)
    else:
        st.info("Index NAV data not available yet.")


# ============================================================================
# SIDEBAR — dates first, config tucked away
# ============================================================================
try:
    default_sheet_id = st.secrets.get("GOOGLE_SHEET_ID", "")
except Exception:
    default_sheet_id = ""

with st.sidebar:
    st.markdown("### 📅 View As Of")
    preset = st.radio("Quick select", ["Today", "1 Week Ago", "1 Month Ago", "Custom"], index=0, label_visibility="collapsed")
    today = date.today()
    if preset == "Today":
        as_of_date = today
    elif preset == "1 Week Ago":
        as_of_date = today - relativedelta(weeks=1)
    elif preset == "1 Month Ago":
        as_of_date = today - relativedelta(months=1)
    else:
        as_of_date = st.date_input("Custom date", value=today, max_value=today)

    st.caption(f"Dashboard is showing all trailing returns and macro levels **as of {as_of_date.strftime('%d %b %Y')}**.")

    st.markdown("---")
    if st.button("🔄 Refresh Data", type="primary", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

    with st.expander("⚙️ Data source settings"):
        google_sheet_id = st.text_input("Google Sheet ID", value=default_sheet_id,
                                         help="Sheet must be shared as 'Anyone with the link can view'.")
        funds_tab = st.text_input("Funds tab name", value="Funds")
        watchlist_tab = st.text_input("Watchlist tab name", value="Watchlist")
        st.caption("Only fund/category lists live here. All prices, NAVs and macro data are pulled live — nothing to update by hand.")

if not google_sheet_id:
    st.warning("Add your Google Sheet ID under '⚙️ Data source settings' in the sidebar (or set `GOOGLE_SHEET_ID` in secrets) to get started.")
    st.stop()

# ============================================================================
# HEADER
# ============================================================================
st.markdown(f"""
<div class="mira-header">
    <h1>📊 MIRA Money — Daily Dashboard</h1>
    <p>Fund performance, benchmarks and macro indicators · as of {as_of_date.strftime('%d %B %Y')}</p>
</div>
""", unsafe_allow_html=True)

# ============================================================================
# LOAD DATA
# ============================================================================
funds_df = read_fund_list_sheet(google_sheet_id, funds_tab)
watchlist_df = read_fund_list_sheet(google_sheet_id, watchlist_tab)

all_fund_codes = set(funds_df['Scheme Code']) | set(watchlist_df['Scheme Code'])
all_scheme_codes = tuple(sorted(all_fund_codes | set(INDICES.values())))

if not all_scheme_codes:
    st.error("No scheme codes found. Check that the 'Funds' and 'Watchlist' tabs have a 'Scheme Code' column populated.")
    st.stop()

nav_history_raw = fetch_nav_history(all_scheme_codes)
navs_df_full = pd.DataFrame(nav_history_raw).ffill()
navs_df = navs_df_full[navs_df_full.index <= pd.Timestamp(as_of_date)]

fund_names_map = get_names_from_codes(list(all_fund_codes | set(INDICES.values())))

yf_data = fetch_yf_batch(tuple(ALL_YF_TICKERS))
yf_data = {k: truncate_series(v, as_of_date) for k, v in yf_data.items()}

nifty_pe_series = truncate_series(fetch_nifty_pe_history(), as_of_date)
india_10y_series = truncate_series(fetch_fred_series(FRED_INDIA_10Y), as_of_date)

# ============================================================================
# TOP KPI STRIP
# ============================================================================
kpi_cols = st.columns(6)

def render_kpi(col, label, series, fmt="{:,.2f}", suffix=""):
    with col:
        if series is None or series.dropna().empty:
            st.metric(label, "N/A")
            return
        val, chg = pct_change_last(series)
        if val is None:
            st.metric(label, fmt.format(series.dropna().iloc[-1]) + suffix)
        else:
            st.metric(label, fmt.format(val) + suffix, f"{chg:+.2%}")

render_kpi(kpi_cols[0], "Nifty 50", yf_data.get(NIFTY_TICKER))
render_kpi(kpi_cols[1], "India VIX", yf_data.get(VIX_TICKER))
render_kpi(kpi_cols[2], "USD/INR", yf_data.get(USDINR_TICKER), suffix=" ₹")
render_kpi(kpi_cols[3], "Nifty 50 PE", nifty_pe_series, fmt="{:,.1f}x")
render_kpi(kpi_cols[4], "India 10Y G-Sec", india_10y_series, suffix="%")
render_kpi(kpi_cols[5], "US 10Y Treasury",
           (yf_data.get(US10Y_TICKER) / 10.0) if yf_data.get(US10Y_TICKER) is not None else None, suffix="%")

st.caption(f"Latest fund NAV data as of {navs_df.index.max().strftime('%d %b %Y') if not navs_df.empty else 'N/A'}.")
st.markdown("###")

# ============================================================================
# TABS
# ============================================================================
tab1, tab2, tab3 = st.tabs(["📁 Our Funds", "👀 Watchlist", "🌍 Macro & Markets"])

with tab1:
    st.subheader("Our Selected Funds — Trailing Returns")
    display_fund_group(funds_df, navs_df, fund_names_map)
    st.markdown("#### Benchmark Indices")
    render_indices_table(navs_df_full, as_of_date)

with tab2:
    st.subheader("Watchlist — Trailing Returns")
    display_fund_group(watchlist_df, navs_df, fund_names_map)
    st.markdown("#### Benchmark Indices")
    render_indices_table(navs_df_full, as_of_date)

with tab3:
    st.subheader("Macro Factors")
    st.markdown(
        '<p class="section-note">Nifty 50 PE is pulled from NSE\'s official historical index data. '
        'India 10Y G-Sec is sourced from FRED/OECD (monthly). US 10Y Treasury, USD/INR, Gold and Silver '
        'are pulled live from Yahoo Finance. Everything below updates automatically — nothing here needs manual entry.</p>',
        unsafe_allow_html=True
    )

    macro_rows = [
        build_macro_row("Nifty 50 PE", nifty_pe_series),
        build_macro_row("India 10Y G-Sec (%)", india_10y_series),
        build_macro_row("US 10Y Treasury (%)",
                         (yf_data.get(US10Y_TICKER) / 10.0) if yf_data.get(US10Y_TICKER) is not None else pd.Series(dtype=float)),
        build_macro_row("USD/INR", yf_data.get(USDINR_TICKER, pd.Series(dtype=float))),
        build_macro_row("Gold (GOLDBEES, ₹)", yf_data.get(GOLD_TICKER, pd.Series(dtype=float))),
        build_macro_row("Silver (SILVERBEES, ₹)", yf_data.get(SILVER_TICKER, pd.Series(dtype=float))),
        build_macro_row("India VIX", yf_data.get(VIX_TICKER, pd.Series(dtype=float))),
    ]

    nifty_price = yf_data.get(NIFTY_TICKER, pd.Series(dtype=float))
    if not nifty_price.empty:
        ma50 = nifty_price.rolling(50).mean().dropna()
        ma200 = nifty_price.rolling(200).mean().dropna()
        macro_rows.append(build_macro_row("Nifty 50 — 50 Day Moving Average", ma50))
        macro_rows.append(build_macro_row("Nifty 50 — 200 Day Moving Average", ma200))

    macro_df = pd.DataFrame(macro_rows)
    ordered_cols = ["Macro Factor", "Current", "1M Ago", "1M % Chg", "3M Ago", "3M % Chg",
                    "6M Ago", "6M % Chg", "1Y Ago", "1Y % Chg"]
    macro_df = macro_df[[c for c in ordered_cols if c in macro_df.columns]]
    st.dataframe(style_macro_table(macro_df), use_container_width=True)

    st.markdown("#### Sector Performance — Trailing Returns")
    sector_trailing = {}
    for name, ticker in SECTOR_INDICES.items():
        s = yf_data.get(ticker)
        if s is not None and not s.empty:
            sector_trailing[name] = calculate_trailing_returns(s)
    if sector_trailing:
        sector_df = pd.DataFrame(sector_trailing).T
        final_cols = [c for c in TRAILING_COLS_ORDER if c in sector_df.columns]
        st.dataframe(style_table(sector_df[final_cols].style, '{:.2%}', 'N/A', excel_cmap), use_container_width=True)
    else:
        st.info("Sector index data not available yet.")