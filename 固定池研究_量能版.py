# -*- coding: utf-8 -*-
import pandas as pd
import datetime
from jqdata import *

START_DATE = '2025-02-28'
END_DATE = '2026-02-28'
MONITOR_DAYS = 5
LOOKBACK_DAYS = 5
TRADE_CAPITAL = 1000000
REBOUND_STOP_LOSS = -0.04
REBOUND_TAKE_PROFIT = 0.06
REBOUND_MAX_DAYS = 2
TREND_STOP_LOSS = -0.03
TREND_TAKE_PROFIT = 0.08
TREND_MAX_DAYS = 5
SECOND_WAVE_STOP_LOSS = -0.05
SECOND_WAVE_TAKE_PROFIT = 0.15
SECOND_WAVE_MAX_DAYS = 7
CONTINUOUS_LIMIT_UP_DAYS = 3
MAX_MONTHLY_RISE_PCT = 0.50
MONTHLY_TRADING_DAYS = 20
VOLUME_SHRINK_PCT = 0.90
MIN_FALL_PCT = 0.01
MAX_FALL_PCT = 0.15
MAX_LOWER_SHADOW_PCT = 0.05
MIN_VOLUME_SHRINK_FOR_HIGH_SCORE = 0.80
MIN_MONITOR_DAYS_FOR_HIGH_SCORE = 3

# 量能分析参数
OBV_EMA_PERIOD = 21
LON_SIGNAL_PERIOD = 10
MACD_FAST_PERIOD = 12
MACD_SLOW_PERIOD = 26
MACD_SIGNAL_PERIOD = 9
KDJ_PERIOD = 9
KDJ_SLOW_PERIOD = 3
KDJ_SLOW_SIGNAL_PERIOD = 3

# 固定池子：近一年涨停次数最多，涨幅最大的10只股票
FIXED_POOL = [
    '002052', '002471', '605255', '002141', '002490',
    '002951', '600403', '603256', '603778', '002342'
]


def normalize_stock_code(code):
    code = str(code).strip()
    if '.' in code:
        return code
    if code.startswith('6'):
        return f"{code}.XSHG"
    return f"{code}.XSHE"


def adjust_weekend_date(date_str):
    try:
        date_obj = datetime.datetime.strptime(date_str.strip(), '%Y-%m-%d')
        weekday = date_obj.weekday()
        if weekday == 5:
            return (date_obj - datetime.timedelta(days=1)).strftime('%Y-%m-%d')
        if weekday == 6:
            return (date_obj - datetime.timedelta(days=2)).strftime('%Y-%m-%d')
        return date_str
    except Exception:
        return date_str


def format_stock_name(stock_name):
    return stock_name


def format_setup_type(setup_type):
    mapping = {
        'rebound': '反弹机会',
        'trend': '趋势延续',
        'second_wave': '龙头二波',
        'volume_breakout': '量能突破',
        'volume_divergence': '量价背离'
    }
    return mapping.get(setup_type, '未分类')


def safe_pct(numerator, denominator):
    if denominator is None or denominator == 0:
        return 0.0
    return numerator / denominator


def is_monthly_rise_too_high(stock_code, trade_date, trading_days=20, max_rise_pct=0.50):
    try:
        past_days = get_trade_days(end_date=trade_date, count=trading_days + 1)
        if len(past_days) < 2:
            return False
        df = get_price(stock_code, start_date=past_days[0], end_date=trade_date,
                       frequency='daily', fields=['open', 'close'],
                       panel=False, fill_paused=False)
        if df is None or len(df) < 2:
            return False
        start_price = df.iloc[0]['open']
        end_price = df.iloc[-1]['close']
        if start_price <= 0:
            return False
        rise_pct = (end_price - start_price) / start_price
        return rise_pct > max_rise_pct
    except Exception:
        return False


def is_continuous_limit_up(stock_code, trade_date, max_continuous_days=3):
    try:
        past_days = get_trade_days(end_date=trade_date, count=10)
        if len(past_days) == 0:
            return False
        df = get_price(stock_code, start_date=past_days[0], end_date=trade_date,
                       frequency='daily', fields=['close', 'high_limit'],
                       panel=False, fill_paused=False)
        if df is None or len(df) == 0:
            return False
        continuous_count = 0
        for i in range(len(df) - 1, -1, -1):
            row = df.iloc[i]
            if row['close'] == row['high_limit']:
                continuous_count += 1
            else:
                break
        return continuous_count > max_continuous_days
    except Exception:
        return False


def prepare_fixed_pool(reference_date):
    fixed_stocks = [normalize_stock_code(code) for code in FIXED_POOL]
    valid_stocks = []
    invalid_stocks = []
    d_date = pd.to_datetime(reference_date).date()
    for stock in fixed_stocks:
        try:
            stock_info = get_security_info(stock)
            if stock_info is None:
                invalid_stocks.append(stock)
                continue
            if stock_info.start_date > d_date:
                invalid_stocks.append(stock)
                continue
            valid_stocks.append(stock)
        except Exception:
            invalid_stocks.append(stock)
    return valid_stocks, invalid_stocks


def find_limit_up_candidates(stock_list, signal_date, lookback_days=5):
    all_days = get_trade_days(end_date=signal_date, count=lookback_days + 1)
    if len(all_days) <= 1:
        return []
    lookback_days_list = all_days[:lookback_days]
    limit_up_candidates = []
    seen = set()
    for trade_date in lookback_days_list:
        date_str = trade_date.strftime('%Y-%m-%d')
        try:
            df = get_price(stock_list, end_date=date_str, frequency='daily',
                           fields=['close', 'high_limit'], count=1,
                           panel=False, fill_paused=False, skip_paused=False)
            if df is None or len(df) == 0:
                continue
            df = df.dropna()
            limit_up_df = df[df['close'] == df['high_limit']]
            limit_up_stocks = list(limit_up_df.code)
            if len(limit_up_stocks) == 0:
                continue
            st_df = get_extras('is_st', limit_up_stocks, start_date=date_str, end_date=date_str, df=True)
            if st_df is not None and not st_df.empty:
                st_df = st_df.T
                st_df.columns = ['is_st']
                st_stocks = set(st_df[st_df['is_st'] == True].index)
            else:
                st_stocks = set()
            paused_df = get_price(limit_up_stocks, end_date=date_str, frequency='daily',
                                  fields=['paused'], count=1, panel=False, fill_paused=True)
            if paused_df is not None and not paused_df.empty:
                paused_stocks = set(paused_df[paused_df['paused'] == 1]['code'].tolist())
            else:
                paused_stocks = set()
            for stock in limit_up_stocks:
                if stock in st_stocks or stock in paused_stocks:
                    continue
                days_to_signal = len(get_trade_days(start_date=trade_date, end_date=signal_date))
                if days_to_signal < 3:
                    continue
                if is_continuous_limit_up(stock, trade_date, CONTINUOUS_LIMIT_UP_DAYS):
                    continue
                if is_monthly_rise_too_high(stock, trade_date, MONTHLY_TRADING_DAYS, MAX_MONTHLY_RISE_PCT):
                    continue
                key = (stock, trade_date.strftime('%Y-%m-%d'))
                if key in seen:
                    continue
                seen.add(key)
                limit_up_candidates.append((stock, trade_date))
        except Exception:
            continue
    limit_up_candidates.sort(key=lambda x: x[1])
    return limit_up_candidates


def calculate_future_returns(stock_code, signal_date, monitor_days=5):
    future_returns = []
    buy_day_str = None
    buy_price = None
    try:
        future_days = get_trade_days(start_date=signal_date, count=monitor_days + 2)
        if len(future_days) < 2:
            while len(future_returns) < monitor_days:
                future_returns.append(None)
            return buy_day_str, buy_price, future_returns
        buy_day = future_days[1]
        buy_day_str = buy_day.strftime('%Y-%m-%d')
        df_buy = get_price(stock_code, end_date=buy_day, frequency='daily',
                           fields=['open'], count=1, panel=False, fill_paused=False)
        if df_buy is None or len(df_buy) == 0:
            while len(future_returns) < monitor_days:
                future_returns.append(None)
            return buy_day_str, buy_price, future_returns
        buy_price = df_buy.iloc[0]['open']
        for i in range(2, min(len(future_days), monitor_days + 2)):
            try:
                df_close = get_price(stock_code, end_date=future_days[i], frequency='daily',
                                     fields=['close'], count=1, panel=False, fill_paused=False)
                if df_close is not None and len(df_close) > 0:
                    close_price = df_close.iloc[0]['close']
                    future_return = (close_price - buy_price) / buy_price
                    future_returns.append(future_return)
            except Exception:
                continue
    except Exception:
        pass
    while len(future_returns) < monitor_days:
        future_returns.append(None)
    return buy_day_str, buy_price, future_returns


def simulate_trade(stock_code, signal_date, setup_type, monitor_days=7):
    try:
        future_days = get_trade_days(start_date=signal_date, count=monitor_days + 2)
        if len(future_days) < 2:
            return None
        buy_day = future_days[1]
        df_buy = get_price(stock_code, end_date=buy_day, frequency='daily',
                           fields=['open', 'high', 'low', 'close'], count=1, panel=False, fill_paused=False)
        if df_buy is None or len(df_buy) == 0:
            return None
        buy_price = df_buy.iloc[0]['open']
        buy_open = buy_price
        buy_close = df_buy.iloc[0]['close']
        monitor_days_data = get_trade_days(start_date=signal_date, count=monitor_days + 2)
        if len(monitor_days_data) < 2:
            return None
        trading_days = monitor_days_data[1:min(len(monitor_days_data), monitor_days + 2)]
        df_future = get_price(stock_code, start_date=trading_days[0], end_date=trading_days[-1],
                              frequency='daily', fields=['open', 'high', 'low', 'close', 'volume'],
                              panel=False, fill_paused=False)
        if df_future is None or len(df_future) == 0:
            return None
        if setup_type == 'rebound':
            stop_loss = REBOUND_STOP_LOSS
            take_profit = REBOUND_TAKE_PROFIT
            max_days = REBOUND_MAX_DAYS
        elif setup_type == 'trend':
            stop_loss = TREND_STOP_LOSS
            take_profit = TREND_TAKE_PROFIT
            max_days = TREND_MAX_DAYS
        elif setup_type == 'second_wave':
            stop_loss = SECOND_WAVE_STOP_LOSS
            take_profit = SECOND_WAVE_TAKE_PROFIT
            max_days = SECOND_WAVE_MAX_DAYS
        else:
            stop_loss = -0.03
            take_profit = 0.08
            max_days = 5
        is_sold = False
        sell_price = None
        sell_day = None
        highest_price = buy_price
        trailing_stop_base = buy_price * (1 + stop_loss)
        trailing_stop = trailing_stop_base
        for i in range(min(max_days, len(df_future))):
            current_day_data = df_future.iloc[i]
            open_price = current_day_data['open']
            high_price = current_day_data['high']
            low_price = current_day_data['low']
            close_price = current_day_data['close']
            highest_price = max(highest_price, high_price)
            current_return = (open_price - buy_price) / buy_price
            highest_return = (highest_price - buy_price) / buy_price
            if is_sold:
                continue
            if i >= 1 and current_return <= stop_loss:
                sell_price = open_price
                sell_day = i + 1
                is_sold = True
                break
            if setup_type == 'second_wave' and highest_return >= 0.05:
                trailing_stop = max(trailing_stop, highest_price * (1 + stop_loss))
                if low_price <= trailing_stop:
                    sell_price = trailing_stop
                    sell_day = i + 1
                    is_sold = True
                    break
            if highest_return >= take_profit:
                sell_price = high_price
                sell_day = i + 1
                is_sold = True
                break
            if i == max_days - 1:
                sell_price = close_price
                sell_day = i + 1
                is_sold = True
                break
        if not is_sold:
            if len(df_future) >= max_days:
                sell_price = df_future.iloc[max_days - 1]['close']
                sell_day = max_days
            else:
                sell_price = df_future.iloc[-1]['close']
                sell_day = len(df_future)
        final_return = (sell_price - buy_price) / buy_price
        returns_1_5 = []
        for i in range(1, min(6, len(df_future))):
            close_price = df_future.iloc[i]['close']
            daily_return = (close_price - buy_price) / buy_price
            returns_1_5.append(daily_return)
        while len(returns_1_5) < 5:
            returns_1_5.append(None)
        profit_amount = TRADE_CAPITAL * final_return
        return {
            'buy_price': buy_price,
            'final_return': final_return,
            'returns_1_5': returns_1_5,
            'sell_day': sell_day,
            'profit_amount': profit_amount,
            'setup_type': setup_type
        }
    except Exception:
        return None


def calculate_technical_indicators(df):
    """
    计算各种技术指标
    """
    # 计算MA
    df['ma5'] = df['close'].rolling(window=5).mean()
    df['ma10'] = df['close'].rolling(window=10).mean()
    df['ma20'] = df['close'].rolling(window=20).mean()
    df['ma60'] = df['close'].rolling(window=60).mean()
    
    # 计算OBV
    df['obv'] = (df['close'] > df['close'].shift(1)).astype(int) * df['volume'] - \
                (df['close'] < df['close'].shift(1)).astype(int) * df['volume']
    df['obv'] = df['obv'].cumsum()
    df['obv_ema'] = df['obv'].ewm(span=OBV_EMA_PERIOD, adjust=False).mean()
    
    # 计算MACD
    df['ema12'] = df['close'].ewm(span=MACD_FAST_PERIOD, adjust=False).mean()
    df['ema26'] = df['close'].ewm(span=MACD_SLOW_PERIOD, adjust=False).mean()
    df['macd'] = df['ema12'] - df['ema26']
    df['macd_signal'] = df['macd'].ewm(span=MACD_SIGNAL_PERIOD, adjust=False).mean()
    df['macd_hist'] = df['macd'] - df['macd_signal']
    
    # 计算KDJ
    low_list = df['low'].rolling(window=KDJ_PERIOD).min()
    high_list = df['high'].rolling(window=KDJ_PERIOD).max()
    rsv = (df['close'] - low_list) / (high_list - low_list) * 100
    df['kdj_k'] = rsv.ewm(com=KDJ_SLOW_PERIOD-1, adjust=False).mean()
    df['kdj_d'] = df['kdj_k'].ewm(com=KDJ_SLOW_SIGNAL_PERIOD-1, adjust=False).mean()
    df['kdj_j'] = 3 * df['kdj_k'] - 2 * df['kdj_d']
    
    # 计算LON指标
    df['lon_ma1'] = df['close'].rolling(window=10).mean()
    df['lon_ma2'] = df['close'].rolling(window=20).mean()
    df['lon'] = (df['lon_ma1'] - df['lon_ma2']) / df['lon_ma2'] * 100
    df['lon_signal'] = df['lon'].rolling(window=LON_SIGNAL_PERIOD).mean()
    
    # 计算成交量相关指标
    df['volume_ma5'] = df['volume'].rolling(window=5).mean()
    df['volume_ma20'] = df['volume'].rolling(window=20).mean()
    df['volume_ratio'] = df['volume'] / df['volume_ma20']
    
    # 计算量价背离指标
    df['price_change'] = df['close'].pct_change()
    df['volume_change'] = df['volume'].pct_change()
    df['volume_price_divergence'] = df['price_change'] * df['volume_change']
    
    return df


def analyze_volume_patterns(df):
    """
    分析量能模式
    """
    patterns = {
        'volume_breakout': False,
        'volume_divergence': False,
        'volume_accumulation': False,
        'volume_distribution': False
    }
    
    if len(df) < 20:
        return patterns
    
    # 量能突破
    recent_volume = df['volume'].tail(5)
    avg_volume_20 = df['volume_ma20'].tail(5).mean()
    if recent_volume.mean() > avg_volume_20 * 1.5:
        patterns['volume_breakout'] = True
    
    # 量价背离
    last_price = df['close'].iloc[-1]
    prev_price = df['close'].iloc[-6]
    last_volume = df['volume'].tail(5).mean()
    prev_volume = df['volume'].iloc[-11:-6].mean()
    
    if (last_price > prev_price) and (last_volume < prev_volume):
        patterns['volume_divergence'] = True
    
    # 量能堆积
    volume_trend = df['volume_ma5'].tail(10).values
    if all(volume_trend[i] >= volume_trend[i-1] for i in range(1, len(volume_trend))):
        patterns['volume_accumulation'] = True
    
    # 量能派发
    if all(volume_trend[i] <= volume_trend[i-1] for i in range(1, len(volume_trend))):
        patterns['volume_distribution'] = True
    
    return patterns


def build_history_metrics(stock_code, limit_up_date_str, signal_date):
    metrics = {
        'ma5_signal': None,
        'ma10_signal': None,
        'ma20_signal': None,
        'signal_above_ma5': False,
        'signal_above_ma10': False,
        'signal_above_ma20': False,
        'trend_alignment': False,
        'volume_breakout': False,
        'rise_20d': 0.0,
        'relative_position_60d': 0.0,
        'pre_limit_relative_position_60d': 0.0,
        'signal_close': None,
        'signal_volume': None,
        'obv': None,
        'obv_ema': None,
        'macd': None,
        'macd_signal': None,
        'macd_hist': None,
        'kdj_k': None,
        'kdj_d': None,
        'kdj_j': None,
        'lon': None,
        'lon_signal': None,
        'volume_ratio': None,
        'volume_patterns': {}
    }
    try:
        past_60_days = get_trade_days(end_date=signal_date, count=60)
        if len(past_60_days) < 20:
            return metrics
        df_history = get_price(stock_code, start_date=past_60_days[0], end_date=signal_date,
                               frequency='daily', fields=['close', 'high', 'low', 'volume'],
                               panel=False, fill_paused=False)
        if df_history is None or len(df_history) < 20:
            return metrics
        
        # 计算技术指标
        df_history = calculate_technical_indicators(df_history)
        
        # 分析量能模式
        volume_patterns = analyze_volume_patterns(df_history)
        metrics['volume_patterns'] = volume_patterns
        
        last_row = df_history.iloc[-1]
        metrics['ma5_signal'] = last_row['ma5']
        metrics['ma10_signal'] = last_row['ma10']
        metrics['ma20_signal'] = last_row['ma20']
        metrics['signal_close'] = last_row['close']
        metrics['signal_volume'] = last_row['volume']
        
        # OBV指标
        metrics['obv'] = last_row['obv']
        metrics['obv_ema'] = last_row['obv_ema']
        
        # MACD指标
        metrics['macd'] = last_row['macd']
        metrics['macd_signal'] = last_row['macd_signal']
        metrics['macd_hist'] = last_row['macd_hist']
        
        # KDJ指标
        metrics['kdj_k'] = last_row['kdj_k']
        metrics['kdj_d'] = last_row['kdj_d']
        metrics['kdj_j'] = last_row['kdj_j']
        
        # LON指标
        metrics['lon'] = last_row['lon']
        metrics['lon_signal'] = last_row['lon_signal']
        
        # 成交量指标
        metrics['volume_ratio'] = last_row['volume_ratio']
        
        # MA相关指标
        if not pd.isna(last_row['ma5']):
            metrics['signal_above_ma5'] = last_row['close'] >= last_row['ma5'] * 0.99
        if not pd.isna(last_row['ma10']):
            metrics['signal_above_ma10'] = last_row['close'] >= last_row['ma10'] * 0.99
        if not pd.isna(last_row['ma20']):
            metrics['signal_above_ma20'] = last_row['close'] >= last_row['ma20'] * 0.99
        if not pd.isna(last_row['ma5']) and not pd.isna(last_row['ma10']) and not pd.isna(last_row['ma20']):
            metrics['trend_alignment'] = last_row['ma5'] >= last_row['ma10'] >= last_row['ma20']
        
        # 涨幅和相对位置
        close_20d_ago = df_history.iloc[-20]['close']
        metrics['rise_20d'] = safe_pct(last_row['close'] - close_20d_ago, close_20d_ago)
        low_60 = df_history['low'].min()
        high_60 = df_history['high'].max()
        metrics['relative_position_60d'] = safe_pct(last_row['close'] - low_60, high_60 - low_60)
        
        pre_limit_df = df_history[df_history['time'] <= pd.to_datetime(limit_up_date_str)] if 'time' in df_history.columns else df_history[:-1]
        if pre_limit_df is not None and len(pre_limit_df) >= 20:
            pre_low = pre_limit_df['low'].min()
            pre_high = pre_limit_df['high'].max()
            pre_close = pre_limit_df.iloc[-1]['close']
            metrics['pre_limit_relative_position_60d'] = safe_pct(pre_close - pre_low, pre_high - pre_low)
    except Exception:
        return metrics
    return metrics


def classify_setup(pattern_metrics, history_metrics):
    candidates = []
    max_fall_pct = pattern_metrics['max_fall_pct']
    last_fall_pct = pattern_metrics['last_fall_pct']
    min_volume_ratio = pattern_metrics['min_volume_ratio']
    last_volume_ratio = pattern_metrics['last_volume_ratio']
    rebound_strength = pattern_metrics['rebound_strength']
    signal_close = history_metrics['signal_close']
    ma5_signal = history_metrics['ma5_signal']
    ma10_signal = history_metrics['ma10_signal']
    ma20_signal = history_metrics['ma20_signal']
    trend_alignment = history_metrics['trend_alignment']
    rise_20d = history_metrics['rise_20d']
    relative_position_60d = history_metrics['relative_position_60d']
    pre_limit_relative_position_60d = history_metrics['pre_limit_relative_position_60d']
    signal_above_ma5 = history_metrics['signal_above_ma5']
    signal_above_ma10 = history_metrics['signal_above_ma10']
    signal_above_ma20 = history_metrics['signal_above_ma20']
    
    # 量能指标
    obv = history_metrics['obv']
    obv_ema = history_metrics['obv_ema']
    macd = history_metrics['macd']
    macd_signal = history_metrics['macd_signal']
    macd_hist = history_metrics['macd_hist']
    kdj_k = history_metrics['kdj_k']
    kdj_d = history_metrics['kdj_d']
    kdj_j = history_metrics['kdj_j']
    lon = history_metrics['lon']
    lon_signal = history_metrics['lon_signal']
    volume_ratio = history_metrics['volume_ratio']
    volume_patterns = history_metrics['volume_patterns']

    # 传统机会类型
    if max_fall_pct >= 0.07 and last_fall_pct <= 0.09 and rebound_strength >= 0.02 and last_volume_ratio <= 0.85:
        rebound_score = 8.0
        rebound_score += min(max_fall_pct * 120, 12)
        rebound_score += min(rebound_strength * 150, 10)
        if signal_above_ma5:
            rebound_score += 4
        if signal_above_ma10:
            rebound_score += 3
        if min_volume_ratio <= 0.70:
            rebound_score += 4
        candidates.append(('rebound', rebound_score))

    trend_ready = trend_alignment and signal_above_ma10 and signal_above_ma20
    if trend_ready and last_fall_pct <= 0.08 and min_volume_ratio <= 0.85:
        trend_score = 10.0
        trend_score += min(max(0.0, 0.08 - last_fall_pct) * 150, 10)
        if signal_close is not None and ma5_signal is not None and signal_close >= ma5_signal * 0.99:
            trend_score += 6
        if rise_20d >= 0.12:
            trend_score += min(rise_20d * 35, 10)
        if relative_position_60d >= 0.55:
            trend_score += 6
        candidates.append(('trend', trend_score))

    second_wave_ready = rise_20d >= 0.18 and relative_position_60d >= 0.60
    if second_wave_ready and 0.03 <= last_fall_pct <= 0.12 and min_volume_ratio <= 0.80:
        second_wave_score = 12.0
        second_wave_score += min(rise_20d * 30, 12)
        second_wave_score += min(relative_position_60d * 10, 8)
        if pre_limit_relative_position_60d >= 0.60:
            second_wave_score += 5
        if signal_above_ma20:
            second_wave_score += 5
        candidates.append(('second_wave', second_wave_score))
    
    # 量能相关机会类型
    # 量能突破
    if volume_patterns.get('volume_breakout', False) and volume_ratio > 1.5:
        volume_breakout_score = 15.0
        volume_breakout_score += min(volume_ratio * 5, 10)
        if macd_hist > 0 and macd > macd_signal:
            volume_breakout_score += 8
        if kdj_j > 50 and kdj_k > kdj_d:
            volume_breakout_score += 5
        candidates.append(('volume_breakout', volume_breakout_score))
    
    # 量价背离
    if volume_patterns.get('volume_divergence', False):
        volume_divergence_score = 12.0
        if obv > obv_ema:
            volume_divergence_score += 8
        if lon > lon_signal:
            volume_divergence_score += 5
        candidates.append(('volume_divergence', volume_divergence_score))

    if not candidates:
        return None, 0.0
    candidates.sort(key=lambda x: x[1], reverse=True)
    return candidates[0]


def find_n_patterns_stock(stock_with_date, signal_date, monitor_days=5):
    stock_code, limit_up_date = stock_with_date
    limit_up_date_str = limit_up_date.strftime('%Y-%m-%d')
    try:
        df = get_price(stock_code, start_date=limit_up_date_str, end_date=signal_date,
                       frequency='daily', fields=['open', 'close', 'high', 'low', 'volume', 'money'],
                       panel=False, fill_paused=False)
        if df is None or len(df) < 3:
            return None
        t_day = df.iloc[0]
        t1_day = df.iloc[1]
        condition1 = (t1_day['high'] > t_day['high']) and (t1_day['close'] < t_day['high'])
        max_fall_pct = 0
        min_volume_ratio = 1.0
        max_lower_shadow = 0
        lowest_close_after_t1 = None
        for day_idx in range(2, len(df)):
            row = df.iloc[day_idx]
            fall_pct = (t_day['close'] - row['close']) / t_day['close']
            volume_ratio = row['volume'] / t_day['volume'] if t_day['volume'] > 0 else 1.0
            lower_shadow = (row['close'] - row['low']) / row['close'] if row['close'] > 0 else 0
            max_fall_pct = max(max_fall_pct, fall_pct)
            min_volume_ratio = min(min_volume_ratio, volume_ratio)
            max_lower_shadow = max(max_lower_shadow, lower_shadow)
            if lowest_close_after_t1 is None:
                lowest_close_after_t1 = row['close']
            else:
                lowest_close_after_t1 = min(lowest_close_after_t1, row['close'])
        last_row = df.iloc[-1]
        last_fall_pct = (t_day['close'] - last_row['close']) / t_day['close']
        last_volume_ratio = last_row['volume'] / t_day['volume'] if t_day['volume'] > 0 else 1.0
        condition2 = (last_volume_ratio <= VOLUME_SHRINK_PCT and MIN_FALL_PCT <= last_fall_pct <= MAX_FALL_PCT)
        if not condition1 or not condition2:
            return None
        surge_pct = (t1_day['high'] - t_day['close']) / t_day['close'] if t_day['close'] > 0 else 0
        fall_pct = (t_day['high'] - t1_day['close']) / t_day['high'] if t_day['high'] > 0 else 0
        rebound_strength = 0.0
        if lowest_close_after_t1 is not None and lowest_close_after_t1 > 0:
            rebound_strength = (last_row['close'] - lowest_close_after_t1) / lowest_close_after_t1
        score = 0.0
        if 0.02 <= surge_pct <= 0.05:
            score += surge_pct * 30
        else:
            score += surge_pct * 15
        if MIN_FALL_PCT <= fall_pct <= MAX_FALL_PCT:
            score += (MAX_FALL_PCT - fall_pct) / MAX_FALL_PCT * 15
        if min_volume_ratio < 0.70:
            score += (0.70 - min_volume_ratio) / 0.70 * 40
        elif min_volume_ratio < 0.80:
            score += (0.80 - min_volume_ratio) / 0.80 * 20
        if max_lower_shadow <= 0.03:
            score += max_lower_shadow * 30
        elif max_lower_shadow <= MAX_LOWER_SHADOW_PCT:
            score += max_lower_shadow * 10
        else:
            score -= (max_lower_shadow - MAX_LOWER_SHADOW_PCT) * 50
        if len(df) - 1 >= 3:
            score += 10
        elif len(df) - 1 >= 2:
            score += 5
        if surge_pct > fall_pct * 2:
            score += 5
        if 0.02 <= max_fall_pct <= 0.06:
            score += 3
        if rebound_strength >= 0.03:
            score += min(rebound_strength * 60, 6)
        if max_lower_shadow > MAX_LOWER_SHADOW_PCT:
            return None
        if score > 8.0 and min_volume_ratio > MIN_VOLUME_SHRINK_FOR_HIGH_SCORE:
            return None
        if score < 5.0:
            return None
        if score > 8.0 and len(df) - 1 < MIN_MONITOR_DAYS_FOR_HIGH_SCORE:
            return None
        if min_volume_ratio > 0.95:
            return None
        history_metrics = build_history_metrics(stock_code, limit_up_date_str, signal_date)
        if history_metrics['trend_alignment']:
            score += 3
        elif history_metrics['ma5_signal'] is not None and history_metrics['ma10_signal'] is not None and history_metrics['ma5_signal'] < history_metrics['ma10_signal']:
            score -= 2
        if history_metrics['signal_above_ma20']:
            score += 2
        elif history_metrics['ma20_signal'] is not None and history_metrics['signal_close'] is not None and history_metrics['signal_close'] < history_metrics['ma20_signal'] * 0.95:
            score -= 5
        
        # 量能指标评分
        if history_metrics['volume_ratio'] > 1.2:
            score += 5
        if history_metrics['obv'] is not None and history_metrics['obv_ema'] is not None and history_metrics['obv'] > history_metrics['obv_ema']:
            score += 3
        if history_metrics['macd_hist'] is not None and history_metrics['macd_hist'] > 0:
            score += 3
        if history_metrics['kdj_j'] is not None and history_metrics['kdj_j'] > 50:
            score += 2
        if history_metrics['lon'] is not None and history_metrics['lon_signal'] is not None and history_metrics['lon'] > history_metrics['lon_signal']:
            score += 3
        
        setup_type, setup_bonus = classify_setup({
            'max_fall_pct': max_fall_pct,
            'last_fall_pct': last_fall_pct,
            'min_volume_ratio': min_volume_ratio,
            'last_volume_ratio': last_volume_ratio,
            'rebound_strength': rebound_strength
        }, history_metrics)
        if setup_type is None:
            return None
        base_score = score
        score += setup_bonus
        buy_day_str, buy_price, future_returns = calculate_future_returns(stock_code, signal_date, monitor_days)
        simulation = simulate_trade(stock_code, signal_date, setup_type, monitor_days=7)
        pattern_info = {
            'stock_code': stock_code,
            'signal_date': signal_date,
            'limit_up_date': limit_up_date_str,
            'surge_pct': surge_pct,
            'fall_pct': fall_pct,
            'max_fall_pct': max_fall_pct,
            'last_fall_pct': last_fall_pct,
            'min_volume_ratio': min_volume_ratio,
            'last_volume_ratio': last_volume_ratio,
            'max_lower_shadow': max_lower_shadow,
            'rebound_strength': rebound_strength,
            'monitor_days': len(df) - 1,
            'base_score': base_score,
            'setup_bonus': setup_bonus,
            'setup_type': setup_type,
            'rise_20d': history_metrics['rise_20d'],
            'relative_position_60d': history_metrics['relative_position_60d'],
            'trend_alignment': history_metrics['trend_alignment'],
            'buy_day': buy_day_str,
            'buy_price': buy_price,
            'future_returns': future_returns,
            'simulation': simulation,
            'score': score,
            'volume_patterns': history_metrics['volume_patterns'],
            'technical_indicators': {
                'obv': history_metrics['obv'],
                'macd': history_metrics['macd'],
                'kdj': {'k': history_metrics['kdj_k'], 'd': history_metrics['kdj_d'], 'j': history_metrics['kdj_j']},
                'lon': history_metrics['lon'],
                'volume_ratio': history_metrics['volume_ratio']
            }
        }
        return stock_code, limit_up_date, score, pattern_info
    except Exception:
        return None


def backtest_fixed_pool(stock_list, start_date, end_date, lookback_days=5, monitor_days=5):
    trade_days = get_trade_days(start_date=start_date, end_date=end_date)
    results = []
    signal_seen = set()
    for signal_day in trade_days:
        signal_date = signal_day.strftime('%Y-%m-%d')
        limit_up_candidates = find_limit_up_candidates(stock_list, signal_date, lookback_days)
        for candidate in limit_up_candidates:
            stock_code, limit_up_date = candidate
            signal_key = (stock_code, limit_up_date.strftime('%Y-%m-%d'))
            if signal_key in signal_seen:
                continue
            result = find_n_patterns_stock(candidate, signal_date, monitor_days)
            if result is None:
                continue
            signal_seen.add(signal_key)
            stock_code, limit_up_date, score, pattern_info = result
            simulation = pattern_info.get('simulation') or {}
            future_returns = pattern_info.get('future_returns', [None] * 5)
            results.append({
                'signal_date': signal_date,
                'stock_code': stock_code,
                'limit_up_date': limit_up_date.strftime('%Y-%m-%d'),
                'score': score,
                'setup_type': pattern_info.get('setup_type'),
                'pattern_info': pattern_info,
                'buy_day': pattern_info.get('buy_day'),
                'buy_price': pattern_info.get('buy_price'),
                'future_returns': future_returns,
                'final_return': simulation.get('final_return'),
                'returns_1_5': simulation.get('returns_1_5', [None] * 5),
                'sell_day': simulation.get('sell_day'),
                'profit_amount': simulation.get('profit_amount'),
                'volume_patterns': pattern_info.get('volume_patterns', {}),
                'technical_indicators': pattern_info.get('technical_indicators', {})
            })
    results.sort(key=lambda x: (x['signal_date'], -x['score']))
    return results


def display_results(results, start_date, end_date, stock_list):
    print('-' * 150)
    print('固定池N形态研究 - 量能版')
    print('-' * 150)
    print(f'测试区间: {start_date} 至 {end_date}')
    print(f'固定股票池: {len(stock_list)} 只')
    print('股票池明细: ' + ' '.join([stock.split('.')[0] for stock in stock_list]))
    print('研究方向: 量能分析 + 技术指标 + 形态识别')
    print('技术指标: OBV, MACD, KDJ, LON, 量能模式')
    print('')
    print(f'共找到 {len(results)} 次N形态信号')
    if len(results) == 0:
        return
    print('=' * 150)
    print('序号 涨停日      代码    名称      买入日      买入价  评分  信号类型    1日%    2日%    3日%    4日%    5日%    最终涨幅  卖出  量能模式')
    print('-' * 150)
    for idx, item in enumerate(results, 1):
        stock_code = item['stock_code']
        stock_name = format_stock_name(get_security_info(stock_code).display_name)
        stock_code_short = stock_code.split('.')[0]
        buy_price = item['buy_price'] if item['buy_price'] is not None else 0.0
        returns_1_5 = item['returns_1_5'] if item['returns_1_5'] else [None] * 5
        returns_1_5 = (returns_1_5 + [None] * 5)[:5]
        return_str_list = []
        for ret in returns_1_5:
            if ret is None:
                return_str_list.append('   N/A  ')
            else:
                formatted = f"{ret * 100:+.2f}%"
                return_str_list.append(f"{formatted:>7}")
        if item['final_return'] is None:
            final_return_str = '   N/A  '
        else:
            final_return_str = f"{item['final_return'] * 100:+.2f}%"
        sell_day_display = f"T+{item['sell_day']}" if item['sell_day'] is not None else 'N/A'
        setup_display = format_setup_type(item.get('setup_type'))
        
        # 量能模式显示
        volume_patterns = item.get('volume_patterns', {})
        volume_pattern_str = []
        if volume_patterns.get('volume_breakout'):
            volume_pattern_str.append('突破')
        if volume_patterns.get('volume_divergence'):
            volume_pattern_str.append('背离')
        if volume_patterns.get('volume_accumulation'):
            volume_pattern_str.append('堆积')
        if volume_patterns.get('volume_distribution'):
            volume_pattern_str.append('派发')
        volume_pattern_display = '+'.join(volume_pattern_str) if volume_pattern_str else '无'
        
        print(f"{idx:>2} {item['limit_up_date']:<10} {stock_code_short:>6}  {stock_name:<6}  {str(item['buy_day'] or 'N/A'):<10} {buy_price:>6.2f}  {item['score']:>4.1f}  {setup_display:<8}  {return_str_list[0]}  {return_str_list[1]}  {return_str_list[2]}  {return_str_list[3]}  {return_str_list[4]}  {final_return_str:>8}  {sell_day_display:>4}  {volume_pattern_display}")
    print('-' * 150)
    final_returns = [item['final_return'] for item in results if item['final_return'] is not None]
    if len(final_returns) > 0:
        avg_final_return = sum(final_returns) / len(final_returns) * 100
        win_rate = sum([1 for ret in final_returns if ret > 0]) / len(final_returns) * 100
        total_profit = sum([item['profit_amount'] for item in results if item['profit_amount'] is not None])
        print(f'汇总: 信号数 {len(results)} 次  平均最终涨幅 {avg_final_return:+.2f}%  胜率 {win_rate:.2f}%  总盈亏 {total_profit:+.2f} 元')
    daily_means = []
    for day_idx in range(5):
        values = []
        for item in results:
            returns_1_5 = item['returns_1_5'] if item['returns_1_5'] else []
            if day_idx < len(returns_1_5) and returns_1_5[day_idx] is not None:
                values.append(returns_1_5[day_idx] * 100)
        if len(values) > 0:
            daily_means.append(sum(values) / len(values))
        else:
            daily_means.append(0.0)
    print('买入后1-5日平均收益: ' + ' '.join([f'T+{i + 1}:{daily_means[i]:+.2f}%' for i in range(5)]))
    print('')
    print('按机会类型汇总:')
    print('-' * 120)
    print('  类型        信号数   平均评分   平均最终涨幅   胜率   T+1均值   T+2均值   T+5均值  止盈/止损/持仓')
    print('-' * 120)
    setup_summary = {}
    for item in results:
        setup_type = item.get('setup_type') or 'unknown'
        if setup_type not in setup_summary:
            setup_summary[setup_type] = []
        setup_summary[setup_type].append(item)
    for setup_type, items in sorted(setup_summary.items(), key=lambda x: len(x[1]), reverse=True):
        valid_returns = [x['final_return'] for x in items if x['final_return'] is not None]
        avg_score = sum([x['score'] for x in items]) / len(items)
        avg_return = sum(valid_returns) / len(valid_returns) * 100 if len(valid_returns) > 0 else 0.0
        win_rate = sum([1 for ret in valid_returns if ret > 0]) / len(valid_returns) * 100 if len(valid_returns) > 0 else 0.0
        mean_t1 = sum([x['returns_1_5'][0] for x in items if x['returns_1_5'] and x['returns_1_5'][0] is not None]) / max(1, len([x for x in items if x['returns_1_5'] and x['returns_1_5'][0] is not None])) * 100
        mean_t2 = sum([x['returns_1_5'][1] for x in items if x['returns_1_5'] and len(x['returns_1_5']) > 1 and x['returns_1_5'][1] is not None]) / max(1, len([x for x in items if x['returns_1_5'] and len(x['returns_1_5']) > 1 and x['returns_1_5'][1] is not None])) * 100
        mean_t5 = sum([x['returns_1_5'][4] for x in items if x['returns_1_5'] and len(x['returns_1_5']) > 4 and x['returns_1_5'][4] is not None]) / max(1, len([x for x in items if x['returns_1_5'] and len(x['returns_1_5']) > 4 and x['returns_1_5'][4] is not None])) * 100
        strategy_str = ''
        if setup_type == 'rebound':
            strategy_str = f"{REBOUND_TAKE_PROFIT*100:+.1f}%/{REBOUND_STOP_LOSS*100:+.1f}%/{REBOUND_MAX_DAYS}D"
        elif setup_type == 'trend':
            strategy_str = f"{TREND_TAKE_PROFIT*100:+.1f}%/{TREND_STOP_LOSS*100:+.1f}%/{TREND_MAX_DAYS}D"
        elif setup_type == 'second_wave':
            strategy_str = f"{SECOND_WAVE_TAKE_PROFIT*100:+.1f}%/{SECOND_WAVE_STOP_LOSS*100:+.1f}%/{SECOND_WAVE_MAX_DAYS}D"
        else:
            strategy_str = f"{TREND_TAKE_PROFIT*100:+.1f}%/{TREND_STOP_LOSS*100:+.1f}%/{TREND_MAX_DAYS}D"
        print(f"  {format_setup_type(setup_type):<8}  {len(items):>5}   {avg_score:>7.2f}    {avg_return:>+9.2f}%  {win_rate:>6.2f}%  {mean_t1:>+7.2f}%  {mean_t2:>+7.2f}%  {mean_t5:>+7.2f}%  {strategy_str}")
    print('-' * 120)
    print('')
    print('按股票汇总:')
    print('-' * 120)
    print('  代码    名称        信号数   主机会类型   平均评分   平均最终涨幅   胜率')
    print('-' * 120)
    stock_summary = {}
    for item in results:
        stock_code = item['stock_code']
        if stock_code not in stock_summary:
            stock_summary[stock_code] = []
        stock_summary[stock_code].append(item)
    sorted_summary = sorted(stock_summary.items(), key=lambda x: len(x[1]), reverse=True)
    for stock_code, items in sorted_summary:
        stock_name = format_stock_name(get_security_info(stock_code).display_name)
        stock_code_short = stock_code.split('.')[0]
        avg_score = sum([x['score'] for x in items]) / len(items)
        valid_returns = [x['final_return'] for x in items if x['final_return'] is not None]
        if len(valid_returns) > 0:
            avg_return = sum(valid_returns) / len(valid_returns) * 100
            win_rate = sum([1 for ret in valid_returns if ret > 0]) / len(valid_returns) * 100
        else:
            avg_return = 0.0
            win_rate = 0.0
        type_counts = {}
        for row in items:
            setup_type = row.get('setup_type') or 'unknown'
            type_counts[setup_type] = type_counts.get(setup_type, 0) + 1
        dominant_type = sorted(type_counts.items(), key=lambda x: x[1], reverse=True)[0][0]
        print(f"  {stock_code_short:>6}  {stock_name:<8}  {len(items):>5}   {format_setup_type(dominant_type):<8}  {avg_score:>7.2f}    {avg_return:>+9.2f}%  {win_rate:>6.2f}%")
    print('-' * 120)


def display_buy_effect(results, start_date, end_date):
    """
    展示买入效果（基于TodayHot因子测试.py的格式）
    """
    if len(results) == 0:
        return
    
    # 计算总盈亏和胜率
    total_profit = 0
    win_count = 0
    total_trades = 0
    
    # 按信号日期排序所有结果
    sorted_results = sorted(results, key=lambda x: x['signal_date'])
    
    print('')
    print('=' * 150)
    print(f"模拟交易追踪（共{len(results)}只，基础资金{TRADE_CAPITAL}元）")
    print('=' * 150)
    print(f"买入日期     代码    名称      买入价  评分  信号类型    1日%     2日%     3日%     4日%     5日%     最终涨幅  卖出日")
    print('-' * 150)
    
    for item in sorted_results:
        stock_code = item['stock_code']
        stock_name = format_stock_name(get_security_info(stock_code).display_name)
        stock_code_short = stock_code.split('.')[0]
        buy_price = item['buy_price'] if item['buy_price'] is not None else 0.0
        buy_date = item.get('buy_day', 'N/A')
        score = item.get('score', 0.0)
        setup_type = item.get('setup_type', '未分类')
        
        # 计算最终涨幅
        if item['final_return'] is None:
            final_return_str = '   N/A  '
            final_return = 0
        else:
            final_return = item['final_return']
            final_return_str = f"{final_return*100:+.2f}%"
            total_profit += TRADE_CAPITAL * final_return / len(results)
            total_trades += 1
            if final_return > 0:
                win_count += 1
        
        # 计算每日收益率
        returns_1_5 = item['returns_1_5'] if item['returns_1_5'] else [None] * 5
        returns_1_5 = (returns_1_5 + [None] * 5)[:5]
        
        # 计算已卖出天数
        sell_day = item.get('sell_day', 5)
        
        # 格式化每日收益率（已卖出的天数显示---）
        daily_returns_str = []
        for i, ret in enumerate(returns_1_5):
            if i >= sell_day - 1:  # 因为sell_day是T+N，i从0开始
                daily_returns_str.append("  ---")
            else:
                if ret is None:
                    daily_returns_str.append('   N/A  ')
                else:
                    formatted = f"{ret*100:+.2f}%"
                    daily_returns_str.append(f"{formatted:>7}")
        
        # 格式化信号类型
        setup_display = format_setup_type(setup_type)
        
        # 打印行
        print(f"{str(buy_date or 'N/A'):<12} {stock_code_short:>6}  {stock_name:<8}  {buy_price:>6.2f}  {score:>4.1f}  {setup_display:<8}  {daily_returns_str[0]}  {daily_returns_str[1]}  {daily_returns_str[2]}  {daily_returns_str[3]}  {daily_returns_str[4]}  {final_return_str:>8}  T+{sell_day}")
    
    print('-' * 150)
    
    # 计算平均值
    if results:
        avg_score = sum([item.get('score', 0) for item in results]) / len(results)
        avg_buy_price = sum([item['buy_price'] for item in results if item['buy_price'] is not None]) / len(results)
        
        # 计算每日平均收益
        daily_means = []
        for day_idx in range(5):
            values = []
            for item in results:
                returns_1_5 = item['returns_1_5'] if item['returns_1_5'] else []
                if day_idx < len(returns_1_5) and returns_1_5[day_idx] is not None:
                    values.append(returns_1_5[day_idx] * 100)
            if len(values) > 0:
                daily_means.append(sum(values) / len(values))
            else:
                daily_means.append(0.0)
        
        # 格式化每日平均收益率
        daily_means_str = []
        for ret in daily_means:
            formatted = f"{ret:+.2f}%"
            daily_means_str.append(f"{formatted:>7}")
        
        # 计算胜率
        win_rate = (win_count / total_trades * 100) if total_trades > 0 else 0
        
        # 打印汇总行
        print(f"汇总      平均值      平均值      {avg_buy_price:>6.2f}  {avg_score:>4.1f}  {' ':8}  {daily_means_str[0]}  {daily_means_str[1]}  {daily_means_str[2]}  {daily_means_str[3]}  {daily_means_str[4]}  {' ':8}  {' '}")
        
        # 打印总盈亏和胜率
        total_profit_pct = (total_profit / TRADE_CAPITAL) * 100
        print(f"总盈亏: {total_profit:+.2f}元 ({total_profit_pct:+.2f}%)  胜率: {win_rate:.1f}%")
        print('=' * 150)


def main():
    start_date = adjust_weekend_date(START_DATE)
    end_date = adjust_weekend_date(END_DATE)
    stock_list, invalid_stocks = prepare_fixed_pool(end_date)
    print('-' * 150)
    print('固定池N形态研究 - 量能版初始化')
    print('-' * 150)
    print(f'原始股票池: {len(FIXED_POOL)} 只')
    print('原始标的: ' + ' '.join(FIXED_POOL))
    print(f'有效股票池: {len(stock_list)} 只')
    print('有效标的: ' + ' '.join([stock.split('.')[0] for stock in stock_list]))
    if len(invalid_stocks) > 0:
        print('无效或未上市标的: ' + ' '.join([stock.split('.')[0] for stock in invalid_stocks]))
    print(f'测试区间: {start_date} 至 {end_date}')
    print('技术指标: OBV, MACD, KDJ, LON, 量能模式分析')
    print('')
    if len(stock_list) == 0:
        print('没有可用股票，结束。')
        return []
    results = backtest_fixed_pool(stock_list, start_date, end_date, LOOKBACK_DAYS, MONITOR_DAYS)
    display_results(results, start_date, end_date, stock_list)
    display_buy_effect(results, start_date, end_date)
    return results


if __name__ == '__main__':
    main()
