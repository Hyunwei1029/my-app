import streamlit as st
import akshare as ak
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import re
import time
import requests
from datetime import datetime
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor

# ==========================================
# 1. 页面基础配置与时间工具
# ==========================================
st.set_page_config(page_title="神秘代码检测系统V1", page_icon="📈", layout="wide")
hide_menu_style = "<style>#MainMenu {visibility: hidden;} footer {visibility: hidden;}</style>"
st.markdown(hide_menu_style, unsafe_allow_html=True)

st.title("📈 神秘代码检测系统V1")
st.caption("冠希独家制作 | ⚡ 全实时动态版 | 🌐 新浪快照+腾讯单股引擎")

def get_bj_time():
    return datetime.now(ZoneInfo("Asia/Shanghai")).strftime('%H:%M:%S')

def get_bj_date():
    return datetime.now(ZoneInfo("Asia/Shanghai")).date()

# ==========================================
# 2. 实时刷新与缓存管理机制
# ==========================================
with st.sidebar:
    st.header("⚙️ 实时数据控制")
    auto_refresh = st.checkbox("开启实时监控 (仅限交易时段)", value=False)
    refresh_interval = st.select_slider("刷新频率 (秒)", options=[3, 5, 10, 30], value=5)
    
    if st.button("🗑️ 强制清除缓存并刷新", use_container_width=True):
        st.cache_data.clear()
        st.rerun()
        
    st.caption(f"当前系统时间: {get_bj_time()}")

if auto_refresh:
    st.markdown(f'<meta http-equiv="refresh" content="{refresh_interval}">', unsafe_allow_html=True)

# ==========================================
# 3. 核心工具函数
# ==========================================
def clean_money_to_yi(val):
    if pd.isna(val) or val == '' or val is None: return 0.0
    if isinstance(val, (int, float)): res = float(val)
    else:
        val_str = str(val).strip().replace(',', '').replace('+', '')
        try:
            num = re.findall(r"-?\d+\.?\d*", val_str)
            res = float(num[0]) if num else 0.0
            if '万' in val_str: return res / 10000
            elif '亿' in val_str: return res
            elif '元' in val_str: return res / 100000000
        except: return 0.0
    if res > 100: return res / 10000
    return res

def extract_float(val):
    if pd.isna(val) or val is None: return 0.0
    if isinstance(val, (int, float)): return float(val)
    match = re.search(r"-?\d+\.?\d*", str(val))
    return float(match.group()) if match else 0.0

def find_col(df, keywords):
    for col in df.columns:
        for kw in keywords:
            if kw in col: return col
    return None

# ==========================================
# 4. 数据获取 (极速多源容错底层)
# ==========================================
# 腾讯单股极速实时行情
@st.cache_data(ttl=1, show_spinner=False)
def get_single_realtime_quote(code):
    try:
        symbol = "sh" + code if code.startswith('6') else "sz" + code
        url = f"http://qt.gtimg.cn/q={symbol}"
        res = requests.get(url, timeout=3)
        res.encoding = 'gbk'
        text = res.text
        if '="' in text:
            data_str = text.split('="')[1].split('"')[0]
            parts = data_str.split('~')
            if len(parts) > 30:
                return {
                    "name": parts[1], "price": float(parts[3]),
                    "open": float(parts[5]), "volume": float(parts[6]) * 100,
                    "high": float(parts[33]), "low": float(parts[34]),
                    "pct_change": float(parts[32])
                }
    except: pass
    return None

# 【核心替换】改用新浪全市场快照（彻底告别东方财富 push2 断连）
@st.cache_data(ttl=15, show_spinner=False) 
def get_market_spot():
    # 源1: 新浪快照 (对海外包容度最高)
    try:
        df = ak.stock_zh_a_spot()
        # 新浪代码格式: sh600000, sz000001 -> 纯代码
        df['纯代码'] = df['symbol'].astype(str).str[2:]
        # 映射列名以便统一调用
        df['代码'] = df['纯代码']
        df['名称'] = df['name']
        df['最新价'] = pd.to_numeric(df['trade'], errors='coerce')
        df['涨跌幅'] = pd.to_numeric(df['changepercent'], errors='coerce')
        df['换手率'] = pd.to_numeric(df['turnoverratio'], errors='coerce')
        # 新浪市值单位是元，转为亿
        df['流通市值'] = pd.to_numeric(df['mktcap'], errors='coerce') / 10000 
        df['成交额'] = pd.to_numeric(df['amount'], errors='coerce')
        return df, None
    except Exception as e:
        # 源2: 东方财富备选
        try:
            df = ak.stock_zh_a_spot_em()
            df['代码'] = df['代码'].astype(str)
            return df, None
        except Exception as e2:
            return pd.DataFrame(), f"行情快照失败(新浪+东财均报错): {str(e2)[:40]}..."

@st.cache_data(ttl=30, show_spinner=False) 
def get_ths_fund_radar():
    try:
        industry_df = ak.stock_fund_flow_industry_ths(symbol="即时")
        stock_df = ak.stock_fund_flow_individual_ths(symbol="即时")
        top_inds = pd.DataFrame()
        if not industry_df.empty:
            m_col = find_col(industry_df, ['净额', '净流入'])
            if m_col:
                industry_df['净额_亿'] = industry_df[m_col].apply(clean_money_to_yi)
                top_inds = industry_df.sort_values(by='净额_亿', ascending=False).head(5)
        if not stock_df.empty:
            c_col = find_col(stock_df, ['代码'])
            n_col = find_col(stock_df, ['名称', '简称'])
            if c_col: stock_df.rename(columns={c_col: '代码'}, inplace=True)
            if n_col: stock_df.rename(columns={n_col: '名称'}, inplace=True)
            stock_df['代码'] = stock_df['代码'].astype(str).str.replace(r'\.0$', '', regex=True).str.zfill(6)
            stock_df['名称'] = stock_df['名称'].astype(str)
            turnover_col = find_col(stock_df, ['换手率'])
            if turnover_col: stock_df['换手率'] = stock_df[turnover_col].apply(extract_float)
            else: stock_df['换手率'] = 0.0
            inflow_col = find_col(stock_df, ['流入资金', '流入'])
            outflow_col = find_col(stock_df, ['流出资金', '流出'])
            if inflow_col and outflow_col:
                stock_df['主力净流入_亿'] = stock_df[inflow_col].apply(clean_money_to_yi)
                stock_df['主力净流出_亿'] = stock_df[outflow_col].apply(clean_money_to_yi)
                stock_df['净额_亿'] = stock_df['主力净流入_亿'] - stock_df['主力净流出_亿']
        return top_inds, stock_df, None
    except Exception as e:
        return pd.DataFrame(), pd.DataFrame(), f"同花顺资金接口异常: {str(e)[:30]}..."

@st.cache_data(ttl=300, show_spinner=False) 
def get_stock_hist(symbol_code):
    symbol_code = str(symbol_code).zfill(6)
    try:
        symbol = "sh" + symbol_code if symbol_code.startswith('6') else "sz" + symbol_code
        url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={symbol},day,,,120,qfq"
        res = requests.get(url, timeout=5).json()
        if res.get('code') == 0 and 'data' in res and symbol in res['data']:
            kline_data = res['data'][symbol].get('qfqday') or res['data'][symbol].get('day')
            if kline_data:
                df = pd.DataFrame(kline_data)
                df = df.iloc[:, :6]
                df.columns = ['日期', '开盘', '收盘', '最高', '最低', '成交量']
                df['成交量'] = pd.to_numeric(df['成交量'], errors='coerce') * 100 
                for col in ['开盘', '收盘', '最高', '最低']:
                    df[col] = pd.to_numeric(df[col], errors='coerce')
                df["日期"] = pd.to_datetime(df["日期"])
                return df.tail(120).copy()
    except: pass
    try:
        symbol = "sh" + symbol_code if symbol_code.startswith('6') else "sz" + symbol_code
        df = ak.stock_zh_a_hist_sina(symbol=symbol)
        if df is not None and not df.empty:
            df = df.rename(columns={"date":"日期", "open":"开盘", "close":"收盘", "high":"最高", "low":"最低", "volume":"成交量"})
            df["日期"] = pd.to_datetime(df["日期"])
            return df.tail(120).copy()
    except: pass
    return None

def calc_technical_indicators(df):
    df["MA5"] = df["收盘"].rolling(5).mean()
    df["MA10"] = df["收盘"].rolling(10).mean()
    df["MA20"] = df["收盘"].rolling(20).mean()
    df["VOL_MA5"] = df["成交量"].rolling(5).mean()
    exp12 = df['收盘'].ewm(span=12, adjust=False).mean()
    exp26 = df['收盘'].ewm(span=26, adjust=False).mean()
    df['DIF'] = exp12 - exp26
    df['DEA'] = df['DIF'].ewm(span=9, adjust=False).mean()
    df['MACD'] = 2 * (df['DIF'] - df['DEA'])
    return df

# ==========================================
# 5. 初始化 Session State
# ==========================================
if 'diag_code' not in st.session_state: st.session_state.diag_code = ""
if 'scan_res' not in st.session_state: st.session_state.scan_res = None
if 'radar_inds' not in st.session_state: st.session_state.radar_inds = pd.DataFrame()
if 'radar_stocks' not in st.session_state: st.session_state.radar_stocks = pd.DataFrame()
if 'overnight_res' not in st.session_state: st.session_state.overnight_res = None
if 'volume_res' not in st.session_state: st.session_state.volume_res = None

# ==========================================
# 6. UI 构建
# ==========================================
tab1, tab2, tab3, tab4, tab5 = st.tabs(["🎯 短线优选池", "💰 资金雷达", "📊 个股诊断", "🌙 一夜持股法", "⚡ 量价异动雷达"])

# ------------------------------------------
# Tab 1: 短线优选池 (加入实时刷新)
# ------------------------------------------
with tab1:
    st.markdown("### 🎯 技术面与资金面共振优选池")
    if st.button("🚀 启动短线扫描 (实时刷新最新价)", type="primary", use_container_width=True):
        with st.spinner("正在扫描并获取实时快照..."):
            _, stock_df, err = get_ths_fund_radar()
            if err or stock_df.empty: st.session_state.scan_res = f"error: {err}"
            else:
                stock_df = stock_df[~stock_df['名称'].str.contains('ST|退', na=False)]
                stock_df = stock_df[~stock_df['代码'].str.startswith(('8', '4', '688'))]
                pct_col = find_col(stock_df, ['涨跌幅'])
                if not pct_col: st.session_state.scan_res = "error_pct"
                else:
                    stock_df['涨跌幅_数值'] = stock_df[pct_col].apply(extract_float)
                    candidates = stock_df[stock_df['涨跌幅_数值'] > 1.0].head(80) # 限制数量防封
                    results = []
                    def analyze_candidate(row):
                        code = row['代码']; hist = get_stock_hist(code)
                        if hist is None or len(hist) < 30: return None
                        hist = calc_technical_indicators(hist); latest = hist.iloc[-1]
                        is_bull = latest['MA5'] > latest['MA10'] > latest['MA20']
                        is_vol_up = latest['成交量'] > (latest['VOL_MA5'] * 1.2)
                        is_macd_good = latest['DIF'] > latest['DEA'] or latest['MACD'] > 0
                        high_20 = hist['最高'].tail(20).max()
                        is_breakout = latest['最高'] >= high_20 and is_bull and is_vol_up and is_macd_good
                        high_15 = hist['最高'].tail(15).max(); recent_low = hist['最低'].tail(5).min()
                        is_pullback = recent_low <= high_15 * 0.95  
                        is_reactivate = latest['收盘'] > latest['开盘'] and row['涨跌幅_数值'] > 2.0 and is_vol_up and (latest['收盘'] >= latest['MA5'])
                        is_second_wave = (not is_breakout) and is_pullback and is_reactivate and (latest['MA10'] > latest['MA20'])
                        if is_breakout or is_second_wave:
                            return {"代码": code, "名称": row['名称'], "最新价": latest['收盘'], "涨跌幅(%)": row['涨跌幅_数值'], "换手率(%)": row.get('换手率', 0.0), "策略": "突破" if is_breakout else "龙回头", "量比": round(latest['成交量']/latest['VOL_MA5'], 2), "主力净流入(亿)": row.get('净额_亿', 0)}
                        return None
                    
                    with ThreadPoolExecutor(max_workers=10) as executor:
                        futures = [executor.submit(analyze_candidate, row) for _, row in candidates.iterrows()]
                        for future in futures:
                            res = future.result()
                            if res: results.append(res)
                    
                    if results:
                        df_res = pd.DataFrame(results)
                        # 【最关键的一步】：用腾讯单股接口，强制刷新这批股票的最新价
                        def update_realtime(idx):
                            rt = get_single_realtime_quote(df_res.loc[idx, '代码'])
                            if rt:
                                df_res.loc[idx, '最新价'] = rt['price']
                                df_res.loc[idx, '涨跌幅(%)'] = rt['pct_change']
                        with ThreadPoolExecutor(max_workers=10) as executor:
                            executor.map(update_realtime, df_res.index)
                        
                        st.session_state.scan_res = df_res
                    else:
                        st.session_state.scan_res = pd.DataFrame()

    if st.session_state.scan_res is not None:
        if isinstance(st.session_state.scan_res, str): st.error(f"获取数据失败: {st.session_state.scan_res}")
        elif st.session_state.scan_res.empty: st.warning("暂无符合条件股票。")
        else:
            st.success(f"✅ 扫描完毕！共发现 {len(st.session_state.scan_res)} 只标的 (已通过腾讯引擎刷新实时价)：")
            st.dataframe(st.session_state.scan_res.sort_values("涨跌幅(%)", ascending=False), use_container_width=True, hide_index=True)

# ------------------------------------------
# Tab 2: 资金雷达
# ------------------------------------------
with tab2:
    st.markdown("### 💰 资金面：同花顺资金雷达")
    if st.button("刷新资金雷达", type="primary"):
        with st.spinner("加载最新资金流向..."):
            top_inds, stock_df, err = get_ths_fund_radar()
            if not err:
                st.session_state.radar_inds = top_inds
                st.session_state.radar_stocks = stock_df
                st.success(f"数据已更新 (时间: {get_bj_time()})")
            else: st.error(err)
    if not st.session_state.radar_inds.empty:
        st.subheader("🔥 热门行业 TOP 5")
        cols = st.columns(5)
        for i, (_, row) in enumerate(st.session_state.radar_inds.iterrows()):
            cols[i].metric(row.iloc[1], f"净流入 {row['净额_亿']:.2f} 亿")
        st.divider(); st.subheader("💎 主力抢筹个股 TOP 20")
        stock_df = st.session_state.radar_stocks
        pct_col = find_col(stock_df, ['涨跌幅'])
        df_show = stock_df[['代码', '名称', pct_col, '换手率', '净额_亿']].copy().sort_values(by='净额_亿', ascending=False).head(20)
        df_show.rename(columns={pct_col: "涨跌幅", '净额_亿': "主力净额(亿)"}, inplace=True)
        st.dataframe(df_show, use_container_width=True, hide_index=True)

# ------------------------------------------
# Tab 3: 个股诊断 (全功能 + 实时)
# ------------------------------------------
with tab3:
    st.markdown("### 📊 极速个股诊断与交易计划")
    col1, col2 = st.columns([3, 1])
    with col1:
        code_input = st.text_input("输入股票代码", value=st.session_state.diag_code, placeholder="如 002400", label_visibility="collapsed")
    with col2:
        if st.button("锁定该股开启监控", type="primary", use_container_width=True):
            if code_input.strip():
                st.session_state.diag_code = code_input.strip().zfill(6)
            else: st.warning("请输入代码")

    if st.session_state.diag_code:
        code = st.session_state.diag_code
        with st.spinner("获取深度指标与实时快照..."):
            data = get_stock_hist(code)
            rt = get_single_realtime_quote(code)
        
        if data is None or data.empty:
            st.error(f"❌ 无法获取 {code} 的K线数据。")
        else:
            # 合并实时数据
            if rt is not None:
                last_date = data.iloc[-1]['日期'].date()
                today = get_bj_date()
                if last_date < today:
                    new_row = pd.DataFrame([{"日期": pd.Timestamp(today), "开盘": rt['open'], "收盘": rt['price'], "最高": rt['high'], "最低": rt['low'], "成交量": rt['volume']}])
                    data = pd.concat([data, new_row], ignore_index=True)
                else:
                    data.loc[data.index[-1], ['收盘', '最高', '最低', '开盘', '成交量']] = [rt['price'], rt['high'], rt['low'], rt['open'], rt['volume']]
            
            data = calc_technical_indicators(data)
            latest = data.iloc[-1]
            prev = data.iloc[-2] if len(data) > 1 else latest
            
            stock_name = rt['name'] if rt else "未知"
            turnover = 0.0
            _, ths_df, _ = get_ths_fund_radar()
            if not ths_df.empty and code in ths_df['代码'].values:
                turnover = ths_df[ths_df['代码'] == code]['换手率'].values[0]

            vol_ratio = latest['成交量'] / latest['VOL_MA5'] if latest['VOL_MA5'] > 0 else 0
            vol_status = "放量" if vol_ratio >= 1.2 else ("缩量" if vol_ratio <= 0.8 else "平量")
            pct_change = ((latest['收盘'] - prev['收盘']) / prev['收盘'] * 100) if prev['收盘'] != 0 else 0
            is_bull = latest['MA5'] > latest['MA10'] > latest['MA20']
            
            if is_bull and vol_ratio >= 1.2:
                pos, buy, sl, tp = "6-7成", f"{latest['MA5']:.2f} - {latest['收盘']:.2f}", f"{latest['MA20']:.2f} (防守线)", f"{latest['收盘'] * 1.1:.2f} (第一目标)"
                summary, color = "均线多头，且今日放量，资金关注度高，适宜逢低做多。", "success"
            elif not is_bull:
                pos, buy, sl, tp = "0-1成", "暂不买入", "-", "-"
                summary, color = "均线空头排列，属于左侧下跌通道，建议规避。", "error"
            else:
                pos, buy, sl, tp = "2-3成", f"{latest['MA20']:.2f} 附近低吸", f"{latest['收盘'] * 0.95:.2f}", f"{latest['收盘'] * 1.05:.2f}"
                summary, color = "处于震荡期，需等待放量突破方向。", "warning"
            
            if rt is not None:
                st.markdown(f"""
                    <div style="background-color: #131722; padding: 15px; border-radius: 8px; display: flex; justify-content: space-between; color: white; font-family: monospace; margin-bottom: 15px;">
                        <div style="font-size: 24px; font-weight: bold; color: #FF3B30;">{stock_name} ({code})</div>
                        <div style="font-size: 28px; font-weight: bold; color: {'#FF3B30' if rt['pct_change']>=0 else '#00E676'};">
                            {rt['price']:.2f} <span style="font-size: 18px;">({rt['pct_change']:+.2f}%)</span>
                        </div>
                    </div>
                """, unsafe_allow_html=True)

            c1, c2, c3, c4 = st.columns(4)
            c1.metric("现价", f"{latest['收盘']:.2f}", f"{pct_change:.2f}%")
            c2.metric("最高/最低", f"{latest['最高']:.2f} / {latest['最低']:.2f}")
            c3.metric("换手率", f"{turnover:.2f}%")
            c4.metric("量比", f"{vol_ratio:.2f} ({vol_status})")
            
            st.divider()
            
            if color == "success": st.success(f"**综合诊断：** {summary}")
            elif color == "error": st.error(f"**综合诊断：** {summary}")
            else: st.warning(f"**综合诊断：** {summary}")
            
            pc1, pc2, pc3, pc4 = st.columns(4)
            pc1.info(f"**建议仓位**\n\n{pos}"); pc2.success(f"**买入区间**\n\n{buy}")
            pc3.error(f"**止损区间**\n\n{sl}"); pc4.warning(f"**止盈区间**\n\n{tp}")
            
            st.divider()

            fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.02, row_heights=[0.7, 0.15, 0.15])
            fig.add_trace(go.Candlestick(x=data["日期"], open=data["开盘"], high=data["最高"], low=data["最低"], close=data["收盘"], 
                                         increasing_line_color='#FF3B30', decreasing_line_color='#00E676',
                                         increasing_fillcolor='#FF3B30', decreasing_fillcolor='#00E676', line_width=1, name="K线"), row=1, col=1)
            fig.add_trace(go.Scatter(x=data["日期"], y=data["MA5"], name="MA5", line=dict(width=1, color="#FFD700")), row=1, col=1)
            fig.add_trace(go.Scatter(x=data["日期"], y=data["MA20"], name="MA20", line=dict(width=1, color="#FF00FF")), row=1, col=1)
            colors = ['#FF3B30' if c >= o else '#00E676' for c, o in zip(data['收盘'], data['开盘'])]
            fig.add_trace(go.Bar(x=data["日期"], y=data["成交量"], name="成交量", marker_color=colors), row=2, col=1)
            fig.add_trace(go.Bar(x=data["日期"], y=data["MACD"], name="MACD", marker_color=np.where(data["MACD"]>0, '#FF3B30', '#00E676')), row=3, col=1)
            fig.add_trace(go.Scatter(x=data["日期"], y=data["DIF"], name="DIF", line=dict(width=1, color="#FFFFFF")), row=3, col=1)
            fig.add_trace(go.Scatter(x=data["日期"], y=data["DEA"], name="DEA", line=dict(width=1, color="#FFD700")), row=3, col=1)
            
            fig.update_layout(template='plotly_dark', paper_bgcolor='#131722', plot_bgcolor='#131722',
                              margin=dict(l=10, r=10, t=10, b=10), height=650, showlegend=False, xaxis_rangeslider_visible=False, dragmode='pan')
            fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])], showgrid=True, gridcolor='#2A2E39', zeroline=False)
            fig.update_yaxes(showgrid=True, gridcolor='#2A2E39', zeroline=False, side='right')
            
            st.plotly_chart(fig, use_container_width=True)
            st.info(f"更新时间: {get_bj_time()} | 状态: {'⚡ 实时监控中' if auto_refresh else '⏸️ 已暂停 (左侧开启自动刷新)'}")

# ------------------------------------------
# Tab 4: 一夜持股法 (修复新浪字段)
# ------------------------------------------
with tab4:
    st.markdown("### 🌙 一夜持股法 (尾盘 14:30 狙击)")
    st.info("逻辑：涨幅 2%-5% · 换手率 5%-10% · 真实市值 50-200亿 · 强于大盘 · 台阶放量。")
    if st.button("🚀 启动一夜持股法扫描", type="primary", use_container_width=True):
        with st.spinner("漏斗过滤中，可能需要十几秒..."):
            try:
                spot_df, err = get_market_spot() 
                if err or spot_df.empty: st.error(f"获取全市场快照失败: {err}")
                else:
                    spot_df['涨跌幅_数值'] = spot_df['涨跌幅'].apply(extract_float)
                    spot_df['换手率_数值'] = spot_df['换手率'].apply(extract_float) if '换手率' in spot_df else 0.0
                    
                    cond_clean = (~spot_df['名称'].str.contains('ST|退', na=False)) & (~spot_df['代码'].str.startswith(('8', '4', '688')))
                    cond_pct = (spot_df['涨跌幅_数值'] >= 2.0) & (spot_df['涨跌幅_数值'] <= 5.0)
                    step1 = spot_df[cond_clean & cond_pct].copy()
                    cond_turnover = (step1['换手率_数值'] >= 5.0) & (step1['换手率_数值'] <= 10.0)
                    step2 = step1[cond_turnover].copy()
                    
                    if step2.empty: st.warning("⚠️ 没有满足【涨幅2-5% + 换手率5-10%】的股票。")
                    else:
                        def fetch_mv(row):
                            # 新浪的流通市值已经是“亿”为单位，这里直接提取
                            row['流通市值_亿'] = extract_float(row.get('流通市值', 0))
                            return row
                        with ThreadPoolExecutor(max_workers=5) as executor:
                            step2_list = [f.result() for f in [executor.submit(fetch_mv, row) for _, row in step2.iterrows()] if f.result() is not None]
                        
                        step3 = pd.DataFrame(step2_list)
                        step3 = step3[step3['流通市值_亿'] > 0] 
                        step4 = step3[(step3['流通市值_亿'] >= 50) & (step3['流通市值_亿'] <= 200)].copy()
                        
                        if step4.empty: st.warning("⚠️ 没有市值在【50-200亿】区间的。")
                        else:
                            results = []
                            def check_overnight(row):
                                code = row['代码']; hist = get_stock_hist(code)
                                if hist is None or len(hist) < 20: return None
                                hist = calc_technical_indicators(hist); latest = hist.iloc[-1]
                                if not (latest['MA5'] > latest['MA10'] > latest['MA20']): return None
                                vol_3 = hist['成交量'].iloc[-3:].mean(); vol_5_prev = hist['成交量'].iloc[-8:-3].mean()
                                is_step_vol = vol_3 > (vol_5_prev * 1.1) and (latest['成交量'] > (hist['成交量'].iloc[-2] * 0.8))
                                if not is_step_vol: return None
                                body_strength = (latest['收盘'] - latest['最低']) / (latest['最高'] - latest['最低']) if latest['最高'] != latest['最低'] else 0
                                if body_strength < 0.6: return None
                                vol_ratio = round(latest['成交量'] / latest['VOL_MA5'], 2) if latest['VOL_MA5'] > 0 else 1.0
                                return {"代码": code, "名称": row['名称'], "最新价": latest['收盘'], "涨跌幅": row['涨跌幅_数值'], "换手率(%)": row['换手率_数值'], "量比": vol_ratio, "流通市值(亿)": round(row['流通市值_亿'], 2)}
                            
                            with ThreadPoolExecutor(max_workers=10) as executor:
                                for future in [executor.submit(check_overnight, row) for _, row in step4.iterrows()]:
                                    res = future.result()
                                    if res: results.append(res)
                            if results: st.session_state.overnight_res = pd.DataFrame(results)
                            else:
                                st.session_state.overnight_res = "K线形态不符"
                                st.warning("⚠️ 没有满足【均线多头+台阶放量】的形态。")
            except Exception as e: st.error(f"扫描出错: {e}")

    if st.session_state.overnight_res is not None and not isinstance(st.session_state.overnight_res, str):
        res_df = st.session_state.overnight_res.sort_values("涨跌幅", ascending=False)
        st.success(f"✅ 扫描完毕！共发现 {len(res_df)} 只标的：")
        st.dataframe(res_df, use_container_width=True, hide_index=True)

# ------------------------------------------
# Tab 5: ⚡ 量价异动雷达
# ------------------------------------------
with tab5:
    st.markdown("### ⚡ 量价异动雷达 (量比 x 换手率)")
    if st.button("🚀 启动量价雷达扫描", type="primary", use_container_width=True):
        progress_bar = st.progress(0, text="正在获取全市场数据...")
        try:
            spot_df, err = get_market_spot()
            if err or spot_df.empty: st.error(f"获取失败: {err}")
            else:
                spot_df['换手率_数值'] = spot_df['换手率'].apply(extract_float) if '换手率' in spot_df else 0.0
                spot_df['涨跌幅_数值'] = spot_df['涨跌幅'].apply(extract_float)
                cond_clean = (~spot_df['名称'].str.contains('ST|退', na=False)) & (~spot_df['代码'].str.startswith(('8', '4', '688')))
                cond_turnover = (spot_df['换手率_数值'] >= 1.0) & (spot_df['换手率_数值'] <= 20.0)
                active_pool = spot_df[cond_clean & cond_turnover].sort_values(by='成交额', ascending=False).head(500).copy()
                
                results = []; total = len(active_pool)
                def calc_vol_ratio_and_tag(row):
                    code = row['代码']; hist = get_stock_hist(code)
                    if hist is None or len(hist) < 10: return None
                    latest = calc_technical_indicators(hist).iloc[-1]
                    vol_ratio = round(latest['成交量'] / latest['VOL_MA5'], 2) if latest['VOL_MA5'] > 0 else 0.0
                    tr = row['换手率_数值']
                    strategy = ""
                    if vol_ratio > 3.0:
                        if vol_ratio > 5.0 and tr < 3.0: strategy = "🔵 主力试盘"
                        elif vol_ratio > 3.0 and tr > 10.0: strategy = "⚠️ 高位出货"
                        elif vol_ratio > 5.0 and (5.0 <= tr <= 8.0): strategy = "🔴 强势拉升"
                        elif vol_ratio > 3.0 and (3.0 <= tr < 5.0): strategy = "🟢 温和吸筹"
                    if strategy:
                        return {"代码": code, "名称": row['名称'], "最新价": extract_float(row.get('最新价', 0)), "涨跌幅(%)": row['涨跌幅_数值'], "量比": vol_ratio, "换手率(%)": round(tr, 2), "操作建议": strategy}
                    return None
                
                with ThreadPoolExecutor(max_workers=5) as executor:
                    futures = {executor.submit(calc_vol_ratio_and_tag, row): i for i, (_, row) in enumerate(active_pool.iterrows())}
                    completed = 0
                    for future in futures:
                        res = future.result()
                        if res: results.append(res)
                        completed += 1
                        if completed % 20 == 0 or completed == total:
                            progress_bar.progress(completed / total, text=f"正在分析量比... {completed}/{total}")
                progress_bar.empty()
                if results: st.session_state.volume_res = pd.DataFrame(results).sort_values(by="量比", ascending=False)
                else:
                    st.session_state.volume_res = "empty"
                    st.warning("⚠️ 没有发现量比>3的异动票。")
        except Exception as e:
            progress_bar.empty(); st.error(f"扫描出错: {e}")

    if st.session_state.volume_res is not None and not isinstance(st.session_state.volume_res, str):
        st.success(f"✅ 扫描完毕！共发现 {len(st.session_state.volume_res)} 只标的：")
        st.dataframe(
            st.session_state.volume_res, use_container_width=True, hide_index=True,
            column_config={
                "代码": st.column_config.TextColumn("代码", width="small"),
                "名称": st.column_config.TextColumn("名称", width="medium"),
                "最新价": st.column_config.NumberColumn("最新价", format="%.2f"),
                "涨跌幅(%)": st.column_config.NumberColumn("涨跌幅", format="%.2f%%"),
                "量比": st.column_config.NumberColumn("量比", format="%.2f"),
                "换手率(%)": st.column_config.NumberColumn("换手率", format="%.2f%%"),
                "操作建议": st.column_config.TextColumn("操作建议", width="large")
            }
        )
