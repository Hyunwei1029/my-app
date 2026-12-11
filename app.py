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
st.caption("冠希独家制作 | ⚡ 极速实时版 | 🌐 腾讯单股引擎")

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
def extract_float(val):
    if pd.isna(val) or val is None: return 0.0
    if isinstance(val, (int, float)): return float(val)
    match = re.search(r"-?\d+\.?\d*", str(val))
    return float(match.group()) if match else 0.0

# ==========================================
# 4. 数据获取（修复版）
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
                    "name": parts[1],
                    "price": float(parts[3]),
                    "open": float(parts[5]),
                    "volume": float(parts[6]) * 100,
                    "high": float(parts[33]),
                    "low": float(parts[34]),
                    "pct_change": float(parts[32])
                }
    except Exception as e:
        pass
    return None

# 【核心修复】K线获取（强制用腾讯，动态处理列数）
@st.cache_data(ttl=600, show_spinner=False) 
def get_stock_hist(symbol_code):
    symbol_code = str(symbol_code).zfill(6)
    
    # 源1: 腾讯 (绝对主力，稳定返回JSON)
    try:
        symbol = "sh" + symbol_code if symbol_code.startswith('6') else "sz" + symbol_code
        url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={symbol},day,,,120,qfq"
        res = requests.get(url, timeout=5).json()
        
        if res.get('code') == 0 and 'data' in res and symbol in res['data']:
            kline_data = res['data'][symbol].get('qfqday') or res['data'][symbol].get('day')
            if kline_data:
                # 动态解析列数，不写死
                df = pd.DataFrame(kline_data)
                df = df.iloc[:, :6] # 只取前6列：日期, 开, 收, 高, 低, 成交量
                df.columns = ['日期', '开盘', '收盘', '最高', '最低', '成交量']
                
                df['成交量'] = pd.to_numeric(df['成交量'], errors='coerce') * 100 
                for col in ['开盘', '收盘', '最高', '最低']:
                    df[col] = pd.to_numeric(df[col], errors='coerce')
                df["日期"] = pd.to_datetime(df["日期"])
                return df.tail(120).copy()
    except Exception as e:
        print(f"腾讯K线获取失败: {e}")

    # 源2: 新浪 (作为兜底)
    try:
        symbol = "sh" + symbol_code if symbol_code.startswith('6') else "sz" + symbol_code
        df = ak.stock_zh_a_hist_sina(symbol=symbol)
        if df is not None and not df.empty:
            df = df.rename(columns={"date":"日期", "open":"开盘", "close":"收盘", "high":"最高", "low":"最低", "volume":"成交量"})
            df["日期"] = pd.to_datetime(df["日期"])
            return df.tail(120).copy()
    except Exception as e:
        print(f"新浪K线获取失败: {e}")
        
    return None

def calc_technical_indicators(df):
    # 修复 Pandas Warning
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

# ==========================================
# 6. UI 构建
# ==========================================
st.subheader("📊 极速个股诊断与实时监控")

col1, col2 = st.columns([3, 1])
with col1:
    code_input = st.text_input("输入股票代码", value=st.session_state.diag_code, placeholder="请输入6位代码，如 002400", label_visibility="collapsed")
with col2:
    submitted = st.button("锁定该股并开启监控", type="primary", use_container_width=True)

# 点击按钮锁定股票
if submitted:
    if code_input.strip():
        st.session_state.diag_code = code_input.strip().zfill(6)
    else:
        st.warning("请输入股票代码")

# ==========================================
# 如果已锁定股票，进入实时监控模式
# ==========================================
if st.session_state.diag_code:
    code = st.session_state.diag_code
    
    with st.spinner("加载历史K线..."):
        hist_data = get_stock_hist(code)
        
    if hist_data is None or hist_data.empty:
        st.error(f"❌ 无法获取 {code} 的K线数据，请检查代码或网络。")
    else:
        data = hist_data.copy()
        
        # 获取单股极速快照
        rt = get_single_realtime_quote(code)
        
        if rt is not None:
            # 1. 顶部实时盘口展示
            st.markdown(f"""
                <div style="background-color: #131722; padding: 15px; border-radius: 8px; display: flex; justify-content: space-between; color: white; font-family: monospace;">
                    <div style="font-size: 24px; font-weight: bold; color: #FF3B30;">{rt['name']} ({code})</div>
                    <div style="font-size: 28px; font-weight: bold; color: {'#FF3B30' if rt['pct_change']>=0 else '#00E676'};">
                        {rt['price']:.2f} <span style="font-size: 18px;">({rt['pct_change']:+.2f}%)</span>
                    </div>
                </div>
            """, unsafe_allow_html=True)
            
            st.write("")
            
            # 2. 将实时价格强行打入历史 K 线的最后一行
            last_date = data.iloc[-1]['日期'].date()
            today = get_bj_date()
            
            if last_date < today:
                new_row = pd.DataFrame([{
                    "日期": pd.Timestamp(today), "开盘": rt['open'], "收盘": rt['price'],
                    "最高": rt['high'], "最低": rt['low'], "成交量": rt['volume']
                }])
                data = pd.concat([data, new_row], ignore_index=True)
            else:
                data.loc[data.index[-1], '收盘'] = rt['price']
                data.loc[data.index[-1], '最高'] = rt['high']
                data.loc[data.index[-1], '最低'] = rt['low']
                data.loc[data.index[-1], '开盘'] = rt['open']
                data.loc[data.index[-1], '成交量'] = rt['volume']
                
            data = calc_technical_indicators(data)
            
            # 3. 画图
            fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.02, row_heights=[0.7, 0.15, 0.15])
            
            fig.add_trace(go.Candlestick(
                x=data["日期"], open=data["开盘"], high=data["最高"], low=data["最低"], close=data["收盘"], 
                increasing_line_color='#FF3B30', decreasing_line_color='#00E676',
                increasing_fillcolor='#FF3B30', decreasing_fillcolor='#00E676', line_width=1, name="K线"
            ), row=1, col=1)
            
            fig.add_trace(go.Scatter(x=data["日期"], y=data["MA5"], name="MA5", line=dict(width=1, color="#FFD700")), row=1, col=1)
            fig.add_trace(go.Scatter(x=data["日期"], y=data["MA20"], name="MA20", line=dict(width=1, color="#FF00FF")), row=1, col=1)
            
            colors = ['#FF3B30' if c >= o else '#00E676' for c, o in zip(data['收盘'], data['开盘'])]
            fig.add_trace(go.Bar(x=data["日期"], y=data["成交量"], name="成交量", marker_color=colors), row=2, col=1)
            
            fig.add_trace(go.Bar(x=data["日期"], y=data["MACD"], name="MACD", marker_color=np.where(data["MACD"]>0, '#FF3B30', '#00E676')), row=3, col=1)
            fig.add_trace(go.Scatter(x=data["日期"], y=data["DIF"], name="DIF", line=dict(width=1, color="#FFFFFF")), row=3, col=1)
            fig.add_trace(go.Scatter(x=data["日期"], y=data["DEA"], name="DEA", line=dict(width=1, color="#FFD700")), row=3, col=1)
            
            fig.update_layout(
                template='plotly_dark', paper_bgcolor='#131722', plot_bgcolor='#131722',
                margin=dict(l=10, r=10, t=10, b=10), height=650,
                showlegend=False, xaxis_rangeslider_visible=False, dragmode='pan'
            )
            fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])], showgrid=True, gridcolor='#2A2E39', zeroline=False)
            fig.update_yaxes(showgrid=True, gridcolor='#2A2E39', zeroline=False, side='right')
            
            st.plotly_chart(fig, use_container_width=True)

            st.info(f"当前数据时间: {get_bj_time()} | 状态: {'实时监控中 (价格跟随市场跳动)' if auto_refresh else '已暂停 (请在左侧勾选开启实时监控)'}")
        else:
            st.warning("暂时获取不到实时价格，可能当前非交易时间。下面展示历史日K线：")
            data = calc_technical_indicators(data)
            fig = go.Figure(data=[go.Candlestick(x=data["日期"], open=data["开盘"], high=data["最高"], low=data["最低"], close=data["收盘"])])
            fig.update_layout(template="plotly_dark", height=600)
            st.plotly_chart(fig, use_container_width=True)
