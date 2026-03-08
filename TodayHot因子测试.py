# 东财当日热点股票买入测试（V2.1）
# -*- coding: utf-8 -*-
"""
东财当日热点股票买入测试（V2.1）

策略逻辑：
1. 读取东财排行数据（热点股票）
2. 买入热点中当日竞价涨幅 0%-5% 的标的
3. 过滤条件：
   - 过滤近一个月涨幅>50%的标的
   - 过滤昨日一字板的标的
   - 过滤财务高危分析、立案公告风险、资产负债风险文件内的高危风险标的
4. 评分系统（V2.0新增）：
   - 基于竞价涨幅、人气排名、技术面强度、近期走势、市值大小、成交活跃度6个维度综合评分
   - 总分50分，只买入评分前BUY_NUM只标的（由配置参数控制）
5. 模拟买入交易（V2.1新增）：
   - 基础资金100000元，按照BUY_NUM数量均分买入
   - 止损-3%（买入当日不能卖出，次日开盘价计算是否超过-3%）
   - 动态止盈：+3%开始动态止盈（如价格最高到+8%，则以+8%的价格计算-3%止损）
   - 3日内既没有达到止盈标准也没有打到止损标准，则在第五日14:55直接以现价卖出
6. 展示模拟交易结果

作者：基于N形态研究.py改编
版本：V2.1
日期：2026-03-05
"""

import pandas as pd
import numpy as np
import datetime
import os
from jqdata import *

# ==================== 配置参数 ====================

# 默认测试日期（可修改）
# 设置为 'auto' 表示自动使用当前日期（周六周日自动调整为周五）
TEST_DATE = '2026-01-23'  # 格式 '2022-01-01' 或设置为 'auto' 自动使用当前日期

# 人气榜前N名（可修改）
# 设置为 'auto' 表示自动使用东财排行_*.csv 全部榜单
# 设置为数字表示只使用前N名股票（聚焦排名靠前标的）
TEST_NUM = 'auto'  # 例如：'auto'、500、1000

# 最终买入数量（可修改）
# 设置评分前N只标的作为最终买入股票
BUY_NUM = 5  # 例如：3、5、10

# 基础资金（可修改）
BASE_CAPITAL = 100000  # 基础资金，例如：100000、200000

# 止损比例（可修改）
STOP_LOSS_PCT = -0.03  # -3%止损

# 动态止盈起始比例（可修改）
PROFIT_START_PCT = 0.03  # +3%开始动态止盈

# 监控天数（从T+1到选股日）
MONITOR_DAYS = 5  # 监控最多T+1至T+5日

# ==================== 风险股票数据处理 ====================

def load_risk_stocks():
    """
    加载风险股票数据
    
    读取三个风险文件：
    1. 财务高危分析_*.csv
    2. 立案公告风险_*.csv
    3. 资产负债风险_*.csv
    
    提取所有风险等级为"🟥 高危风险"的股票代码
    
    返回：
        risk_dict: {股票代码: 风险来源} 的字典
                  例如：{'000001.XSHE': '财务高危', '600000.XSHG': '立案公告'}
                  如果数据不存在，返回空字典
    """
    risk_dict = {}
    
    # 风险文件前缀
    risk_file_prefixes = [
        '财务高危分析',
        '立案公告风险',
        '资产负债风险'
    ]
    
    # 风险来源映射
    risk_sources = {
        '财务高危分析': '财务高危',
        '立案公告风险': '立案公告',
        '资产负债风险': '资产负债'
    }
    
    # 搜索风险文件（静默执行，不输出详细信息）
    risk_files = []
    
    # 获取当前工作目录（聚宽研究环境根目录）
    try:
        # 在聚宽环境中，使用/home/jquser作为根目录
        base_dir = '/home/jquser'
        
        if not os.path.exists(base_dir):
            return risk_dict
        
        # 搜索匹配的文件
        for prefix in risk_file_prefixes:
            files = []
            for filename in os.listdir(base_dir):
                if filename.startswith(prefix) and filename.endswith('.csv'):
                    files.append(filename)
            
            if files:
                # 取最新的文件（如果有多个）
                files.sort(reverse=True)
                latest_file = files[0]
                full_path = os.path.join(base_dir, latest_file)
                risk_files.append((latest_file, full_path, risk_sources[prefix]))
        
    except Exception:
        return risk_dict
    
    if len(risk_files) == 0:
        return risk_dict
    
    # 读取风险文件（静默执行，不输出详细信息）
    for filename, filepath, risk_source in risk_files:
        try:
            # 读取CSV文件
            df = pd.read_csv(filepath, encoding='utf-8-sig', dtype={'代码': str})
            
            # 检查必要的列是否存在
            if '代码' not in df.columns or '风险等级' not in df.columns:
                continue
            
            # 筛选高危风险股票（风险等级包含"高危"）
            high_risk_df = df[df['风险等级'].str.contains('高危', na=False)]
            
            # 提取股票代码
            for idx, row in high_risk_df.iterrows():
                code = str(row['代码']).strip()
                
                # 跳过空代码
                if not code or code == 'nan':
                    continue
                
                # 补全交易所后缀
                if code.startswith('6'):
                    code = f"{code}.XSHG"  # 上海交易所
                else:
                    code = f"{code}.XSHE"  # 深圳交易所
                
                # 添加到风险字典
                if code not in risk_dict:
                    risk_dict[code] = risk_source
        
        except Exception:
            continue
    
    return risk_dict


# ==================== 人气排行数据处理 ====================

def load_popularity_ranking(date_str):
    """
    加载东财人气排行数据
    
    参数：
        date_str: 选股日期字符串，格式 '2025-12-10' 或 '20261210'
    
    返回：
        popularity_dict: {股票代码: 人气排名} 的字典
                        例如：{'000001.XSHE': 10, '600000.XSHG': 25}
                        如果数据不存在，返回空字典
    """
    try:
        # 转换日期格式：2025-12-10 → 20251210
        if '-' in date_str:
            date_compact = date_str.replace('-', '')
        else:
            date_compact = date_str
        
        # 构建文件路径（聚宽研究环境的文件路径）
        file_path = f"/home/jquser/人气排行/东财排行_{date_compact}.csv"
        
        # 读取CSV文件
        # 指定dtype={'代码': str}确保股票代码被读成字符串，保留前导零
        # CSV文件是逗号分隔，使用utf-8-sig编码自动处理BOM头
        try:
            # 先尝试逗号分隔符（CSV标准格式）
            df = pd.read_csv(file_path, encoding='utf-8-sig', dtype={'代码': str})
        except Exception as e:
            # 如果失败，尝试Tab分隔符
            df = pd.read_csv(file_path, encoding='utf-8-sig', sep='\t', dtype={'代码': str})
        
        # 构建人气排名字典
        popularity_dict = {}
        
        # 检查必要的列是否存在
        if '代码' not in df.columns:
            return {}
        
        for idx, row in df.iterrows():
            code = str(row['代码'])
            
            # 如果CSV有"人气排名"列，使用该列的值；否则使用行号+1作为排名
            if '人气排名' in df.columns:
                rank = int(row['人气排名'])
            else:
                rank = idx + 1  # 使用行号+1作为排名（第0行=排名1）
            
            # 补全交易所后缀
            if code.startswith('6'):
                code = f"{code}.XSHG"  # 上海交易所
            else:
                code = f"{code}.XSHE"  # 深圳交易所
            
            popularity_dict[code] = rank
          
        print(f" ")
        print(f"✅ 成功加载人气排行数据：{len(popularity_dict)} 只股票")
        
        return popularity_dict
    
    except FileNotFoundError:
        print(f"⚠️ 警告：未找到人气排行数据文件 {file_path}")
        return {}
    except Exception:
        return {}


# ==================== 辅助函数 ====================

def is_monthly_rise_too_high(stock_code, trade_date, trading_days=20, max_rise_pct=0.50):
    """
    检查近一个月涨幅是否过高
    
    参数：
        stock_code: 股票代码
        trade_date: 涨停日期
        trading_days: 交易日数
        max_rise_pct: 最大涨幅比例
    
    返回：
        True: 涨幅过高
        False: 涨幅正常
    """
    try:
        # 获取前trading_days个交易日的数据
        past_days = get_trade_days(end_date=trade_date, count=trading_days+1)
        
        if len(past_days) < 2:
            return False
        
        # 获取开盘价和收盘价
        df = get_price(stock_code, start_date=past_days[0], end_date=trade_date,
                      frequency='daily',
                      fields=['open', 'close'],
                      panel=False, fill_paused=False)
        
        if df is None or len(df) < 2:
            return False
        
        # 计算从开始到结束的涨幅
        start_price = df.iloc[0]['open']  # 第一个交易日的开盘价
        end_price = df.iloc[-1]['close']  # 最后一个交易日（涨停日）的收盘价
        
        if start_price <= 0:
            return False
        
        rise_pct = (end_price - start_price) / start_price
        
        return rise_pct > max_rise_pct
    
    except Exception as e:
        return False


def is_limit_up_yesterday(stock_code, trade_date):
    """
    检查昨日是否一字板
    
    一字板定义：开盘价等于涨停价
    
    参数：
        stock_code: 股票代码
        trade_date: 选股日期
    
    返回：
        True: 昨日是一字板
        False: 昨日不是一字板
    """
    try:
        # 获取昨日（选股日的前一个交易日）的数据
        yesterday = get_trade_days(end_date=trade_date, count=2)
        
        if len(yesterday) < 2:
            return False
        
        yesterday_date = yesterday[0]  # 前一个交易日
        
        # 获取昨日数据
        df = get_price(stock_code, end_date=yesterday_date, frequency='daily',
                      fields=['open', 'high_limit'],
                      count=1, panel=False, fill_paused=False)
        
        if df is None or len(df) == 0:
            return False
        
        # 判断是否一字板（开盘价等于涨停价）
        return df.iloc[0]['open'] == df.iloc[0]['high_limit']
    
    except Exception as e:
        return False


def calculate_stock_score(stock_code, date, auction_rise, popularity_rank):
    """
    计算股票综合评分（基于6个维度）
    
    评分维度（总分50分）：
    1. 竞价涨幅（15%）：1%-3%最优，太高可能透支
    2. 人气排名（25%）：热度核心指标，前10名最优
    3. 技术面强度（30%）：MA趋势+MACD+KDJ
    4. 近期走势（10%）：避免追高，近一月涨幅不宜过高
    5. 市值大小（10%）：小市值更灵活
    6. 成交活跃度（10%）：换手率反映资金关注
    
    参数：
        stock_code: 股票代码
        date: 选股日期
        auction_rise: 竞价涨幅（小数形式，如0.03表示3%）
        popularity_rank: 人气排名
    
    返回：
        score: 综合评分（0-50分）
        score_detail: 评分详情字典
    """
    score_detail = {}
    total_score = 0.0
    
    # ========== 维度1：竞价涨幅（15分）==========
    # 逻辑：竞价涨幅反映资金抢筹意愿，但不宜过高（太高可能透支）
    # 最优区间：1%-3%
    score_auction = 0
    if 0.01 <= auction_rise <= 0.03:
        # 最优区间：1%-3%
        score_auction = 12 + (auction_rise - 0.01) / 0.02 * 3  # 12-15分
    elif auction_rise > 0.03 and auction_rise <= 0.05:
        # 一般区间：3%-5%
        score_auction = 8 + (auction_rise - 0.03) / 0.02 * 3  # 8-11分
    else:
        # 较弱区间：0-1%
        score_auction = 5 + auction_rise / 0.01 * 2  # 5-7分
    
    score_detail['竞价涨幅'] = score_auction
    total_score += score_auction
    
    # ========== 维度2：人气排名（25分）==========
    # 逻辑：人气是热点策略的核心指标，排名越靠前越好
    score_popularity = 0
    if popularity_rank is not None:
        if popularity_rank <= 10:
            # 前10名：极度热门
            score_popularity = 20 + (10 - popularity_rank) / 10 * 5  # 20-25分
        elif popularity_rank <= 50:
            # 11-50名：非常热门
            score_popularity = 15 + (50 - popularity_rank) / 40 * 4  # 15-19分
        elif popularity_rank <= 100:
            # 51-100名：热门
            score_popularity = 10 + (100 - popularity_rank) / 50 * 4  # 10-14分
        else:
            # 100名后：一般
            score_popularity = max(5, 10 - (popularity_rank - 100) / 900 * 5)  # 5-9分
    else:
        # 没有人气排名数据
        score_popularity = 5  # 5分
    
    score_detail['人气排名'] = score_popularity
    total_score += score_popularity
    
    # ========== 维度3：技术面强度（30分）==========
    # 逻辑：基于MA趋势、MACD、KDJ等技术指标
    score_technical = 0
    
    try:
        # 获取过去30个交易日的数据
        past_30_days = get_trade_days(end_date=date, count=30)
        
        if len(past_30_days) >= 20:
            # 获取历史数据
            df_history = get_price(stock_code, start_date=past_30_days[0], end_date=date,
                                 frequency='daily',
                                 fields=['close', 'high', 'low'],
                                 panel=False, fill_paused=False)
            
            if df_history is not None and len(df_history) >= 20:
                # 1. 计算MA5、MA10、MA20
                df_history['ma5'] = df_history['close'].rolling(window=5).mean()
                df_history['ma10'] = df_history['close'].rolling(window=10).mean()
                df_history['ma20'] = df_history['close'].rolling(window=20).mean()
                
                # 2. 计算MACD
                # 快线EMA(12) - 慢线EMA(26)
                df_history['ema12'] = df_history['close'].ewm(span=12, adjust=False).mean()
                df_history['ema26'] = df_history['close'].ewm(span=26, adjust=False).mean()
                df_history['dif'] = df_history['ema12'] - df_history['ema26']
                df_history['dea'] = df_history['dif'].ewm(span=9, adjust=False).mean()
                df_history['macd'] = (df_history['dif'] - df_history['dea']) * 2
                
                # 3. 计算KDJ
                low_list = df_history['low'].rolling(window=9, min_periods=1).min()
                high_list = df_history['high'].rolling(window=9, min_periods=1).max()
                rsv = (df_history['close'] - low_list) / (high_list - low_list) * 100
                df_history['k'] = rsv.ewm(com=2, adjust=False).mean()
                df_history['d'] = df_history['k'].ewm(com=2, adjust=False).mean()
                df_history['j'] = 3 * df_history['k'] - 2 * df_history['d']
                
                # 获取最新的指标值
                last_row = df_history.iloc[-1]
                prev_row = df_history.iloc[-2] if len(df_history) >= 2 else None
                
                ma5 = last_row['ma5']
                ma10 = last_row['ma10']
                ma20 = last_row['ma20']
                macd = last_row['macd']
                dif = last_row['dif']
                dea = last_row['dea']
                k = last_row['k']
                d = last_row['d']
                j = last_row['j']
                
                # 评分逻辑
                ma_score = 0
                macd_score = 0
                kdj_score = 0
                
                # 3.1 MA趋势评分（10分）
                if not pd.isna(ma5) and not pd.isna(ma10) and not pd.isna(ma20):
                    if ma5 > ma10 and ma10 > ma20:
                        ma_score = 10  # MA多头排列，强势
                    elif ma5 > ma10:
                        ma_score = 7  # MA5>MA10，短期向上
                    elif ma10 > ma20:
                        ma_score = 5  # 中期向上
                    else:
                        ma_score = 2  # 趋势不明
                
                # 3.2 MACD评分（10分）
                if not pd.isna(macd) and not pd.isna(dif) and not pd.isna(dea):
                    if macd > 0 and dif > dea:
                        macd_score = 10  # MACD金叉且在零轴上方，最强
                    elif macd > 0:
                        macd_score = 8  # MACD在零轴上方，强势
                    elif dif > dea:
                        macd_score = 6  # MACD金叉，看涨
                    elif prev_row is not None and prev_row['dif'] <= prev_row['dea'] and dif > dea:
                        macd_score = 5  # 刚形成金叉
                    else:
                        macd_score = 2  # MACD偏弱
                
                # 3.3 KDJ评分（10分）
                if not pd.isna(k) and not pd.isna(d) and not pd.isna(j):
                    if k > d and j > k:
                        kdj_score = 10  # KDJ金叉且J>K>D，强势
                    elif k > d:
                        kdj_score = 8  # KDJ金叉
                    elif k < 20:
                        kdj_score = 6  # 超卖区域，可能反弹
                    elif k > 80:
                        kdj_score = 2  # 超买区域，风险较高
                    else:
                        kdj_score = 5  # 正常区域
                
                score_technical = ma_score + macd_score + kdj_score
            else:
                score_technical = 5  # 数据不足，给基础分
        else:
            score_technical = 5  # 交易日不足，给基础分
    except Exception as e:
        score_technical = 5  # 技术面评估失败，给基础分
    
    score_detail['技术面'] = score_technical
    total_score += score_technical
    
    # ========== 维度4：近期走势（10分）==========
    # 逻辑：避免追高，近一个月涨幅不宜过高
    score_recent = 0
    
    try:
        # 获取前20个交易日的数据
        past_20_days = get_trade_days(end_date=date, count=21)
        
        if len(past_20_days) >= 2:
            df_recent = get_price(stock_code, start_date=past_20_days[0], end_date=date,
                                frequency='daily',
                                fields=['open', 'close'],
                                panel=False, fill_paused=False)
            
            if df_recent is not None and len(df_recent) >= 2:
                start_price = df_recent.iloc[0]['open']
                end_price = df_recent.iloc[-1]['close']
                
                if start_price > 0:
                    recent_rise = (end_price - start_price) / start_price
                    
                    if recent_rise <= 0.20:
                        # 近一月涨幅<=20%，安全
                        score_recent = 8 + min(2, (0.20 - recent_rise) / 0.20 * 2)  # 8-10分
                    elif recent_rise <= 0.50:
                        # 近一月涨幅20-50%，一般
                        score_recent = 5 + (0.50 - recent_rise) / 0.30 * 2  # 5-7分
                    else:
                        # 近一月涨幅>50%，过高
                        score_recent = 0  # 0分
            else:
                score_recent = 5  # 数据不足
        else:
            score_recent = 5  # 交易日不足
    except Exception as e:
        score_recent = 5  # 评估失败
    
    score_detail['近期走势'] = score_recent
    total_score += score_recent
    
    # ========== 维度5：市值大小（10分）==========
    # 逻辑：小市值更灵活，大盘股往往波动较小
    score_market_cap = 0
    
    try:
        q = query(
            valuation.market_cap,
            valuation.circulating_market_cap
        ).filter(
            valuation.code == stock_code
        )
        fundamentals = get_fundamentals(q, date)
        
        if fundamentals is not None and len(fundamentals) > 0:
            market_cap = fundamentals['market_cap'][0] * 100000000  # 亿元转换为元
            circulating_market_cap = fundamentals['circulating_market_cap'][0] * 100000000
            
            if circulating_market_cap > 0:
                if 3000000000 <= circulating_market_cap <= 10000000000:
                    # 流通市值30-100亿：最优
                    score_market_cap = 10
                elif 10000000000 < circulating_market_cap <= 30000000000:
                    # 流通市值100-300亿：一般
                    score_market_cap = 7
                elif circulating_market_cap > 30000000000:
                    # 流通市值>300亿：较弱
                    score_market_cap = 4
                else:
                    # 流通市值<30亿：过小，风险高
                    score_market_cap = 5
            else:
                score_market_cap = 5
        else:
            score_market_cap = 5  # 数据不足
    except Exception as e:
        score_market_cap = 5  # 评估失败
    
    score_detail['市值大小'] = score_market_cap
    total_score += score_market_cap
    
    # ========== 维度6：成交活跃度（10分）==========
    # 逻辑：换手率反映资金关注程度，5-10%为最优
    score_turnover = 0
    
    try:
        # 获取选股日的数据
        df_today = get_price(stock_code, end_date=date, frequency='daily',
                           fields=['volume', 'money', 'close'],
                           count=1, panel=False, fill_paused=False)
        
        if df_today is not None and len(df_today) > 0:
            volume = df_today.iloc[0]['volume']
            close_price = df_today.iloc[0]['close']
            
            # 获取流通股本
            q = query(
                valuation.circulating_cap
            ).filter(
                valuation.code == stock_code
            )
            fundamentals = get_fundamentals(q, date)
            
            if fundamentals is not None and len(fundamentals) > 0:
                circulating_cap = fundamentals['circulating_cap'][0] * 100000000  # 亿股转换为股
                
                if circulating_cap > 0 and close_price > 0:
                    turnover = volume / circulating_cap
                    
                    if 0.05 <= turnover <= 0.10:
                        # 换手率5-10%：最优
                        score_turnover = 10
                    elif 0.10 < turnover <= 0.15:
                        # 换手率10-15%：一般
                        score_turnover = 7
                    elif turnover > 0.15:
                        # 换手率>15%：过高，可能主力出货
                        score_turnover = 4
                    else:
                        # 换手率<5%：过低，关注度不够
                        score_turnover = 6
                else:
                    score_turnover = 5
            else:
                score_turnover = 5
        else:
            score_turnover = 5
    except Exception as e:
        score_turnover = 5  # 评估失败
    
    score_detail['成交活跃度'] = score_turnover
    total_score += score_turnover
    
    # 返回总分和详情
    return total_score, score_detail


def adjust_weekend_date(date_str):
    """
    自动调整周六周日的日期为周五
    
    参数：
        date_str: 日期字符串，格式为 'YYYY-MM-DD'
    
    返回：
        调整后的日期字符串（如果原日期是周六或周日，返回周五；否则返回原日期）
    """
    try:
        # 去除首尾空格
        date_str = date_str.strip()
        
        date_obj = datetime.datetime.strptime(date_str, '%Y-%m-%d')
        weekday = date_obj.weekday()  # 0=周一, 5=周六, 6=周日
        
        if weekday == 5:  # 周六
            adjusted_date = date_obj - datetime.timedelta(days=1)
            return adjusted_date.strftime('%Y-%m-%d')
        elif weekday == 6:  # 周日
            adjusted_date = date_obj - datetime.timedelta(days=2)
            return adjusted_date.strftime('%Y-%m-%d')
        else:  # 周一至周五
            return date_str
    except ValueError as e:
        print(f"⚠️ 日期格式错误: {date_str}（正确格式：YYYY-MM-DD）")
        print(f"   错误原因: {str(e)}")
        return date_str
    except Exception as e:
        print(f"⚠️ 日期处理异常: {date_str}")
        print(f"   错误原因: {str(e)}")
        return date_str


def format_stock_name(stock_name):
    """
    格式化股票名称：保持官方原始格式
    
    参数：
        stock_name: 股票名称（官方原始格式）
    
    返回：
        原始股票名称，不添加任何空格
        - 三个字：如 "康隆达" → "康隆达"
        - 四个字：如 "合百集团" → "合百集团"
    
    说明：
        为了与东财官方数据格式保持一致，保持股票名称的原始格式。
        显示对齐通过调整打印格式化参数实现。
    """
    # 直接返回原始股票名称，不添加空格
    return stock_name


# ==================== 第一步：股票池准备 ====================

def prepare_stock_list(date):
    """
    股票池准备
    
    步骤：
    1. 尝试加载人气排行数据（前1000名）
    2. 加载风险股票数据
    3. 如果人气数据存在：
       - 以人气前1000名为初始股票池
       - 过滤风险股票、ST、停牌、次新股
    4. 如果人气数据不存在：
       - 获取全A股作为初始股票池
       - 过滤科创北（只保留60、00开头）
       - 过滤风险股票、ST、停牌、次新股
    """
    
    # 加载风险股票数据
    risk_dict = load_risk_stocks()
    
    # 输出风险股票汇总
    if len(risk_dict) > 0:
        print(f"📊 风险股票汇总:")
        # 按风险来源统计
        source_stats = {}
        for code, source in risk_dict.items():
            source_stats[source] = source_stats.get(source, 0) + 1
        
        # 获取各风险来源的示例股票（前10只）
        source_examples = {}
        for code, source in risk_dict.items():
            if source not in source_examples:
                source_examples[source] = []
            if len(source_examples[source]) < 10:
                stock_info = get_security_info(code)
                if stock_info:
                    source_examples[source].append(stock_info.display_name)
        
        # 输出统计信息
        for source in ['财务高危', '立案公告', '资产负债']:
            count = source_stats.get(source, 0)
            if count > 0:
                examples = source_examples.get(source, [])
                example_str = ' '.join(examples)
                print(f"      - {source}: {count} 只（{example_str}）")
   
    # 尝试加载人气排行数据
    popularity_dict = load_popularity_ranking(date)
    
    # 根据人气排行数据选择初始股票池
    if popularity_dict:
        # 根据人气排名排序
        sorted_stocks = sorted(popularity_dict.items(), key=lambda x: x[1])  # 按排名排序
        
        # 根据 TEST_NUM 设置决定使用多少只股票
        if TEST_NUM == 'auto':
            # 使用全部人气榜数据
            initial_stocks = [stock[0] for stock in sorted_stocks]
            print(f"    使用人气前{len(initial_stocks)}名作为初始股票池: {len(initial_stocks)} 只")
        else:
            # 只使用前N名
            num = int(TEST_NUM)
            initial_stocks = [stock[0] for stock in sorted_stocks[:num]]
            print(f"    使用人气前{num}名作为初始股票池: {len(initial_stocks)} 只")
        
        use_popularity = True
    else:
        # 降级为全A股
        all_stocks = get_all_securities('stock', date).index.tolist()
        print(f"  全A股数量: {len(all_stocks)} 只")
        
        # 只保留主板（剔除科创板68、创业板30、北交所43/83/87）
        initial_stocks = [stock for stock in all_stocks if stock[:2] in ('60', '00')]
        print(f"  只保留主板（60沪市、00深市）: {len(initial_stocks)} 只")
        use_popularity = False

    # 验证股票代码有效性
    def is_valid_stock(stock):
        stock_info = get_security_info(stock)
        return stock_info is not None
    
    valid_stocks = [stock for stock in initial_stocks if is_valid_stock(stock)]
    invalid_stocks = [stock for stock in initial_stocks if not is_valid_stock(stock)]
    
    # 过滤风险股票
    risk_filtered_stocks = [stock for stock in valid_stocks if stock in risk_dict]
    non_risk_stocks = [stock for stock in valid_stocks if stock not in risk_dict]
    
    # 过滤次新股
    NEW_STOCK_DAYS = 50
    def is_new_stock(stock, date, days):
        stock_info = get_security_info(stock)
        if stock_info is None:
            return False
        d_date = pd.to_datetime(date).date()
        return (d_date - stock_info.start_date).days <= days
    
    new_stocks = [stock for stock in non_risk_stocks if is_new_stock(stock, date, NEW_STOCK_DAYS)]
    non_new_stocks = [stock for stock in non_risk_stocks if not is_new_stock(stock, date, NEW_STOCK_DAYS)]
    
    # 过滤ST股票
    st_df = get_extras('is_st', non_new_stocks, start_date=date, end_date=date, df=True)
    st_df = st_df.T
    st_df.columns = ['is_st']
    
    st_stocks = list(st_df[st_df['is_st'] == True].index)
    non_st_stocks = list(st_df[st_df['is_st'] == False].index)
    
    # 过滤停牌股票
    paused_df = get_price(non_st_stocks, end_date=date, frequency='daily',
                         fields=['paused'], count=1, panel=False, fill_paused=True)
    paused_df = paused_df[paused_df['paused'] == 0]
    paused_stocks = list(set(non_st_stocks) - set(paused_df.code))
    
    filtered_stocks = list(paused_df.code)
    
    print(f" ")
    print(f"股票池过滤流程:（ 初始股票池: {len(initial_stocks)} 只）")
    print(f"  → 有效股票: {len(valid_stocks)} 只 (过滤无效: {len(invalid_stocks)}只)")
    print(f"  → 低风险股票: {len(non_risk_stocks)} 只 (过滤风险: {len(risk_filtered_stocks)}只)")
    print(f"  → 非次新股: {len(non_new_stocks)} 只 (过滤次新: {len(new_stocks)}只)")
    print(f"  → 非ST股票: {len(non_st_stocks)} 只 (过滤ST: {len(st_stocks)}只)")
    print(f"  √ 最终股票池: {len(filtered_stocks)} 只 (过滤停牌: {len(paused_stocks)}只)")
    
    # 返回结果
    if use_popularity:
        return filtered_stocks, popularity_dict
    else:
        return filtered_stocks, {}


# ==================== 第二步：筛选热点股票（竞价涨幅0-5%）====================

def select_hot_stocks(stock_list, date, popularity_dict):
    """
    筛选热点股票（竞价涨幅0-5%）
    
    参数：
        stock_list: 股票池
        date: 选股日期
        popularity_dict: 人气排名字典
    
    返回：
        hot_stocks: 筛选后的热点股票列表，格式为：
            [(股票代码, 竞价涨幅, 人气排名), ...]
    """
    
    hot_stocks = []
    
    # 获取选股日的数据（开盘价、昨收价）
    df = get_price(stock_list, end_date=date, frequency='daily',
                  fields=['open', 'close'],  # 开盘价（竞价）、昨收价
                  count=1, panel=False, fill_paused=False)
    
    df = df.dropna()
    
    # 统计过滤数量
    stats = {
        'total': len(df),
        'auction_rise_range': 0,  # 竞价涨幅0-5%
        'monthly_rise_high': 0,    # 近一个月涨幅>50%
        'limit_up_yesterday': 0,   # 昨日一字板
        'passed': 0                # 通过筛选
    }
    
    # 遍历股票
    for idx, row in df.iterrows():
        stock_code = row['code']
        open_price = row['open']
        yesterday_close = row['close']
        
        # 计算竞价涨幅（开盘价相对于昨收价的涨幅）
        auction_rise = (open_price - yesterday_close) / yesterday_close if yesterday_close > 0 else 0
        
        # 检查竞价涨幅是否在0-5%之间
        if not (0 <= auction_rise <= 0.05):
            continue
        
        stats['auction_rise_range'] += 1
        
        # 检查近一个月涨幅是否>50%
        if is_monthly_rise_too_high(stock_code, date, 20, 0.50):
            stats['monthly_rise_high'] += 1
            continue
        
        # 检查昨日是否一字板
        if is_limit_up_yesterday(stock_code, date):
            stats['limit_up_yesterday'] += 1
            continue
        
        # 通过筛选
        stats['passed'] += 1
        popularity_rank = popularity_dict.get(stock_code, None)
        hot_stocks.append((stock_code, auction_rise, popularity_rank))
    
    # 打印统计结果
    print(f" ")
    print(f"热点筛选统计:（待检查总数: {stats['total']} 只）")
    print(f"  → 竞价涨幅0-5%: {stats['auction_rise_range']} 只")
    print(f"  → 过滤近月涨幅>50%: {stats['monthly_rise_high']} 只")
    print(f"  → 过滤昨日一字板: {stats['limit_up_yesterday']} 只")
    print(f"  √ 通过筛选: {stats['passed']} 只")
    
    # 如果没有找到任何热点股票，直接返回
    if len(hot_stocks) == 0:
        return hot_stocks
    
    # 计算评分（V2.0新增）
    hot_stocks_with_score = []
    
    for idx, (stock_code, auction_rise, popularity_rank) in enumerate(hot_stocks):
        try:
            # 计算综合评分
            score, score_detail = calculate_stock_score(stock_code, date, auction_rise, popularity_rank)
            
            # 构建评分详情字符串
            detail_str = f"竞价{auction_rise*100:.1f}% 人气{popularity_rank if popularity_rank else 'N/A'} " \
                        f"技术{score_detail.get('技术面', 0):.0f} 近期{score_detail.get('近期走势', 0):.0f} " \
                        f"市值{score_detail.get('市值大小', 0):.0f} 成交{score_detail.get('成交活跃度', 0):.0f}"
            
            hot_stocks_with_score.append((stock_code, auction_rise, popularity_rank, score, score_detail, detail_str))
        except Exception as e:
            # 评分失败，给0分
            hot_stocks_with_score.append((stock_code, auction_rise, popularity_rank, 0, {}, "评分失败"))
    
    # 按评分排序（从高到低）
    hot_stocks_with_score.sort(key=lambda x: x[3], reverse=True)
    
    # 只保留评分前BUY_NUM只
    top_stocks = hot_stocks_with_score[:BUY_NUM]
  
    print(f" ")
    print(f"计算综合评分（基于6个维度）")
    print(f"  → 竞价涨幅(15%): 竞价涨幅越高分数越高")
    print(f"  → 人气排名(25%): 人气排名越靠前分数越高")
    print(f"  → 技术面强度(30%): MA趋势+MACD+KDJ")
    print(f"  → 近期走势(10%): 近5日涨跌幅")
    print(f"  → 市值大小(10%): 适中市值得分高")
    print(f"  → 成交活跃度(10%): 成交量变化")
    print(f"  √ 评分标的: 共计{len(hot_stocks_with_score)} 只股票数据")
  
    print(f" ")
    print(f"评分前{BUY_NUM}只股票：")
    for idx, (stock_code, auction_rise, popularity_rank, score, score_detail, detail_str) in enumerate(top_stocks, 1):
        stock_name = get_security_info(stock_code).display_name
        stock_code_short = stock_code.split('.')[0]
        print(f"    {idx}. {stock_code_short}-{stock_name} 评分:{score:.1f} {detail_str}")
    
    return top_stocks


# ==================== 第三步：计算1-5日收益 ====================

def calculate_future_returns(hot_stocks, date, monitor_days=5):
    """
    计算买入后1-5日收益
    
    参数：
        hot_stocks: 热点股票列表，格式为：
            [(股票代码, 竞价涨幅, 人气排名, 评分, 评分详情, 评分详情字符串), ...]
        date: 选股日期（买入日期）
        monitor_days: 监控天数
    
    返回：
        result_stocks: 带有未来收益的股票列表，格式为：
            [(股票代码, 竞价涨幅, 人气排名, 评分, 评分详情, 评分详情字符串, future_returns), ...]
            其中 future_returns 是一个列表，包含未来1-5日的收益率
    """
    
    result_stocks = []
    
    for idx, (stock_code, auction_rise, popularity_rank, score, score_detail, detail_str) in enumerate(hot_stocks):
        # 获取买入价格（下一个交易日的开盘价）
        try:
            # 获取未来交易日（包括选股日和买入日及后续交易日）
            future_days = get_trade_days(start_date=date, count=monitor_days + 2)
            
            if len(future_days) < 2:
                # 没有下一个交易日
                continue
            
            buy_day = future_days[1]  # 下一个交易日是买入日
            
            # 获取买入价格（买入日的开盘价）
            df_buy = get_price(stock_code, end_date=buy_day, frequency='daily',
                              fields=['open'],
                              count=1, panel=False, fill_paused=False)
            
            if df_buy is None or len(df_buy) == 0:
                continue
            
            buy_price = df_buy.iloc[0]['open']
            
            # 计算买入后1-5日的收益率（从买入日之后的交易日开始）
            future_returns = []
            for i in range(2, min(len(future_days), monitor_days + 2)):
                try:
                    df_close = get_price(stock_code, end_date=future_days[i], frequency='daily',
                                        fields=['close'],
                                        count=1, panel=False, fill_paused=False)
                    if df_close is not None and len(df_close) > 0:
                        close_price = df_close.iloc[0]['close']
                        future_return = (close_price - buy_price) / buy_price
                        future_returns.append(future_return)
                except Exception:
                    continue
            
            # 填充不足monitor_days的数据为None
            while len(future_returns) < monitor_days:
                future_returns.append(None)
        except Exception as e:
            continue
        
        # 构建形态信息
        pattern_info = {
            'stock_code': stock_code,
            'auction_rise': auction_rise,
            'monitor_days': monitor_days,
            'future_returns': future_returns
        }
        
        result_stocks.append((stock_code, auction_rise, popularity_rank, score, score_detail, detail_str, future_returns, pattern_info))
    
    return result_stocks


# ==================== 第四步：展示结果（原有功能） ====================

def display_results(result_stocks, date):
    """
    展示结果
    
    参数：
        result_stocks: 结果股票列表
        date: 选股日期
    """
    print(f" ")
    print(f"热点股票买入测试结果（基于选股日{date}买入）")
    print("="*100)
    print(f"    排名   代码    名称        竞价涨幅%  人气排名  评分 | 1日%   2日%   3日%   4日%   5日%")
    print("-"*100)
    
    for idx, (stock_code, auction_rise, popularity_rank, score, score_detail, detail_str, future_returns, pattern_info) in enumerate(result_stocks, 1):
        stock_name = get_security_info(stock_code).display_name
        stock_name_formatted = format_stock_name(stock_name)
        stock_code_short = stock_code.split('.')[0]
        
        # 格式化竞价涨幅
        auction_rise_str = f"{auction_rise*100:+.2f}%"
        
        # 格式化人气排名
        if popularity_rank is not None:
            popularity_display = f"{popularity_rank:>6}"
        else:
            popularity_display = "    N/A"
        
        # 格式化未来收益率
        future_returns_str = []
        for ret in future_returns:
            if ret is None:
                future_returns_str.append('  N/A  ')
            else:
                formatted = f"{ret*100:+.2f}%"
                future_returns_str.append(f"{formatted:>7}")
        
        # 格式化评分
        score_display = f"{score:>5.1f}"
        
        # 打印行
        stock_display = f"{stock_code_short}-{stock_name_formatted}"
        print(f"   {idx:>2}  {stock_code_short:>6}   {stock_name_formatted:<8}   {auction_rise_str:>8}   {popularity_display}   {score_display:>4} |"
              f"{future_returns_str[0]} {future_returns_str[1]} {future_returns_str[2]} {future_returns_str[3]} {future_returns_str[4]}")
    
    print("-"*100)
    
    # 计算汇总统计
    if len(result_stocks) > 0:
        # 计算各项指标的均值
        auction_rise_sum = sum([item[1] * 100 for item in result_stocks])
        auction_rise_mean = auction_rise_sum / len(result_stocks)
        
        # 计算评分均值
        score_sum = sum([item[3] for item in result_stocks])
        score_mean = score_sum / len(result_stocks)
        
        # 计算未来收益率均值
        future_returns_sums = [0.0, 0.0, 0.0, 0.0, 0.0]
        future_returns_valid_counts = [0, 0, 0, 0, 0]
        
        for stock_code, auction_rise, popularity_rank, score, score_detail, detail_str, future_returns, pattern_info in result_stocks:
            for i, ret in enumerate(future_returns):
                if ret is not None:
                    future_returns_sums[i] += ret * 100
                    future_returns_valid_counts[i] += 1
        
        # 计算均值
        future_returns_means = []
        for i in range(5):
            if future_returns_valid_counts[i] > 0:
                future_returns_means.append(future_returns_sums[i] / future_returns_valid_counts[i])
            else:
                future_returns_means.append(0.0)
        
        # 格式化未来收益率均值
        future_returns_means_str = []
        for ret in future_returns_means:
            formatted = f"{ret:+.2f}%"
            future_returns_means_str.append(f"{formatted:>7}")
        
        # 打印汇总统计行
        print(f"        汇总      平均值      {auction_rise_mean:>8.2f}%          {score_mean:>5.1f}  |"
              f"{future_returns_means_str[0]} {future_returns_means_str[1]} {future_returns_means_str[2]} {future_returns_means_str[3]} {future_returns_means_str[4]}")


# ==================== 模拟交易逻辑（V2.1新增） ====================

def simulate_trading(hot_stocks, date, monitor_days=5):
    """
    模拟买入交易
    
    参数：
        hot_stocks: 热点股票列表，格式为：
            [(股票代码, 竞价涨幅, 人气排名, 评分, 评分详情, 评分详情字符串), ...]
        date: 选股日期（买入日期）
        monitor_days: 监控天数
    
    返回：
        result_stocks: 带有模拟交易结果的股票列表，格式为：
            [(股票代码, 竞价涨幅, 人气排名, 评分, 评分详情, 评分详情字符串, 
              buy_price, capital, final_return, returns_1_5), ...]
    """
    global BASE_CAPITAL, BUY_NUM, STOP_LOSS_PCT, PROFIT_START_PCT
    
    result_stocks = []
    
    for idx, (stock_code, auction_rise, popularity_rank, score, score_detail, detail_str) in enumerate(hot_stocks):
        # 获取买入价格（下一个交易日的开盘价）
        try:
            # 获取未来交易日（包括选股日、买入日及后续交易日）
            future_days = get_trade_days(start_date=date, count=monitor_days + 2)
            
            if len(future_days) < 2:
                # 没有下一个交易日
                continue
            
            buy_day = future_days[1]  # 下一个交易日是买入日
            
            # 获取买入价格（买入日的开盘价）
            df_buy = get_price(stock_code, end_date=buy_day, frequency='daily',
                              fields=['open'],
                              count=1, panel=False, fill_paused=False)
            
            if df_buy is None or len(df_buy) == 0:
                continue
            
            buy_price = df_buy.iloc[0]['open']
        except Exception:
            continue
        
        # 计算每只股票的买入金额（均分）
        capital_per_stock = BASE_CAPITAL / BUY_NUM
        
        # 模拟交易（从买入日开始）
        try:
            # 获取买入日及后续交易日的数据
            monitor_days_data = get_trade_days(start_date=date, count=monitor_days + 2)
            
            if len(monitor_days_data) < 2:
                # 没有足够的交易日
                continue
            
            # 获取买入日及之后的数据（从索引1开始，即买入日）
            trading_days = monitor_days_data[1:min(len(monitor_days_data), monitor_days + 2)]
            
            # 获取交易日的价格数据（开盘价、最高价、最低价、收盘价）
            df_future = get_price(stock_code, start_date=trading_days[0], end_date=trading_days[-1],
                                 frequency='daily',
                                 fields=['open', 'high', 'low', 'close'],
                                 panel=False, fill_paused=False)
            
            if df_future is None or len(df_future) == 0:
                continue
            
            # 交易模拟
            is_sold = False
            sell_price = None
            sell_day = None
            highest_price = buy_price  # 记录最高价
            
            # 从第1天开始检查（买入日是第0天，不能卖出）
            for i in range(min(monitor_days, len(df_future))):
                current_day_data = df_future.iloc[i]
                open_price = current_day_data['open']
                high_price = current_day_data['high']
                low_price = current_day_data['low']
                close_price = current_day_data['close']
                
                # 更新最高价
                highest_price = max(highest_price, high_price)
                
                # 计算当前相对买入价的涨幅
                current_return = (open_price - buy_price) / buy_price
                highest_return = (highest_price - buy_price) / buy_price
                
                # 如果已经在之前卖出，跳过
                if is_sold:
                    continue
                
                # 第5日14:55强制平仓（取收盘价）
                if i == 4:  # 第5天（索引为4）
                    sell_price = close_price
                    sell_day = i + 1
                    is_sold = True
                    break
                
                # 检查止损：-3%止损（买入当日不能卖出，次日开盘价计算）
                if i >= 1:  # 从第2天开始检查（T+1）
                    if current_return <= STOP_LOSS_PCT:
                        sell_price = open_price  # 以开盘价卖出
                        sell_day = i + 1
                        is_sold = True
                        break
                
                # 动态止盈：+3%开始
                if highest_return >= PROFIT_START_PCT:
                    # 动态止损线 = 最高价 * (1 + PROFIT_START_PCT) * (1 + STOP_LOSS_PCT)
                    # 简化：如果最高价达到+8%，则以+5%为止损线
                    dynamic_stop_loss = highest_price * (1 + PROFIT_START_PCT) * (1 + STOP_LOSS_PCT)
                    
                    # 如果当日最低价跌破动态止损线
                    if low_price <= dynamic_stop_loss:
                        sell_price = dynamic_stop_loss
                        sell_day = i + 1
                        is_sold = True
                        break
            
            # 如果没有卖出，使用第5日收盘价
            if not is_sold:
                sell_price = df_future.iloc[4]['close']
                sell_day = 5
            
            # 计算最终收益率
            final_return = (sell_price - buy_price) / buy_price
            
            # 计算每日收益率（T+1到T+5，即1-5日）
            returns_1_5 = []
            for i in range(1, min(6, len(df_future))):  # 从索引1开始（T+1）
                close_price = df_future.iloc[i]['close']
                daily_return = (close_price - buy_price) / buy_price
                returns_1_5.append(daily_return)
            
            # 如果不足5天，填充None
            while len(returns_1_5) < 5:
                returns_1_5.append(None)
            
            # 构建结果
            result_stocks.append((
                stock_code, auction_rise, popularity_rank, score, score_detail, detail_str,
                buy_price, capital_per_stock, final_return, returns_1_5, sell_day
            ))
            
        except Exception as e:
            continue
    
    return result_stocks


# ==================== 第四步：展示结果 ====================

def display_simulation_results(result_stocks, date):
    """
    展示模拟交易结果（V2.1）
    
    参数：
        result_stocks: 结果股票列表
        date: 选股日期
    """
    print(f" ")
    print(f"模拟交易结果（基于选股日{date}买入，基础资金{BASE_CAPITAL}元，买入{BUY_NUM}只股票）")
    print("="*100)
    print(f"    代码    名称        买入价   持仓金额  最终涨幅% | 1日%   2日%   3日%   4日%   5日%")
    print("-"*100)
    
    for idx, (stock_code, auction_rise, popularity_rank, score, score_detail, detail_str, 
              buy_price, capital, final_return, returns_1_5, sell_day) in enumerate(result_stocks, 1):
        stock_name = get_security_info(stock_code).display_name
        stock_name_formatted = format_stock_name(stock_name)
        stock_code_short = stock_code.split('.')[0]
        
        # 格式化买入价
        buy_price_str = f"{buy_price:>6.2f}"
        
        # 格式化持仓金额
        capital_str = f"{capital:>8.0f}"
        
        # 格式化最终涨幅
        final_return_str = f"{final_return*100:+.2f}%"
        
        # 格式化每日收益率（已卖出的天数显示---）
        daily_returns_str = []
        for i, ret in enumerate(returns_1_5):
            # 如果在第i+1天卖出，后续天数显示---
            if i >= sell_day:
                daily_returns_str.append("  ---  ")
            else:
                formatted = f"{ret*100:+.2f}%"
                daily_returns_str.append(f"{formatted:>7}")
        
        # 打印行
        stock_display = f"{stock_code_short}-{stock_name_formatted}"
        print(f"   {idx:>2}  {stock_code_short:>6}   {stock_name_formatted:<8}   {buy_price_str}   {capital_str}   {final_return_str:>9} |"
              f"{daily_returns_str[0]} {daily_returns_str[1]} {daily_returns_str[2]} {daily_returns_str[3]} {daily_returns_str[4]}")
    
    print("-"*100)
    
    # 计算汇总统计
    if len(result_stocks) > 0:
        # 计算各项指标的均值
        buy_price_sum = sum([item[6] for item in result_stocks])
        buy_price_mean = buy_price_sum / len(result_stocks)
        
        # 计算最终收益率均值
        final_return_sum = sum([item[8] * 100 for item in result_stocks])
        final_return_mean = final_return_sum / len(result_stocks)
        
        # 计算每日收益率均值（只统计实际持仓的天数）
        daily_returns_means = []
        for i in range(5):
            # 找出第i+1天还在持仓的股票
            holding_stocks = [item for item in result_stocks if item[10] > i]  # item[10]是sell_day
            if len(holding_stocks) > 0:
                daily_return_sum = sum([item[9][i] * 100 for item in holding_stocks])
                daily_return_mean = daily_return_sum / len(holding_stocks)
                daily_returns_means.append(daily_return_mean)
            else:
                daily_returns_means.append(0.0)
        
        # 格式化每日收益率均值
        daily_returns_means_str = []
        for ret in daily_returns_means:
            formatted = f"{ret:+.2f}%"
            daily_returns_means_str.append(f"{formatted:>7}")
        
        # 打印汇总统计行
        capital_mean = BASE_CAPITAL / BUY_NUM  # 平均持仓金额
        capital_mean_str = f"{capital_mean:>8.0f}"
        print(f"        汇总      平均值      {buy_price_mean:>6.2f}   {capital_mean_str}   {final_return_mean:>9.2f}% |"
              f"{daily_returns_means_str[0]} {daily_returns_means_str[1]} {daily_returns_means_str[2]} {daily_returns_means_str[3]} {daily_returns_means_str[4]}")

        # 打印总盈亏
        total_profit = sum([item[8] * item[7] for item in result_stocks])
        total_profit_pct = (total_profit / BASE_CAPITAL) * 100
        print(f" ")
        print(f"总盈亏: {total_profit:>+10.2f}元（{total_profit_pct:>+6.2f}%）")




# ==================== 主函数 ====================

def main():
    """
    主函数：执行东财当日热点股票买入测试
    """
    print("-"*100)
    print("东财当日热点股票买入测试")
    print("-"*100)
    
    # 使用测试日期（支持自动模式）
    if TEST_DATE == 'auto':
        # 自动使用当前日期
        test_date = datetime.datetime.now().strftime('%Y-%m-%d')
        print(f"📅 自动模式：使用当前日期 {test_date}")
    else:
        # 使用指定的测试日期
        test_date = TEST_DATE
    
    # 自动调整周六周日的日期为周五
    original_date = test_date
    test_date = adjust_weekend_date(test_date)
    
    if test_date != original_date:
        print(f"    {original_date} 为非交易日（周六/周日），已调整为最近交易日 {test_date}（周五）")
    
    print(f"📅 选股日期: {test_date}（收盘后）\n")
    
    # 第一步：准备股票池
    stock_list, popularity_dict = prepare_stock_list(test_date)
    
    # 第二步：筛选热点股票（竞价涨幅0-5%）
    hot_stocks = select_hot_stocks(stock_list, test_date, popularity_dict)
    
    # 如果没有找到热点股票，结束流程
    if len(hot_stocks) == 0:
        print(f"\n  ❌ 未找到热点股票，结束流程")
        return []
    
    # 第三步：计算1-5日收益（原有功能）
    future_return_stocks = calculate_future_returns(hot_stocks, test_date, MONITOR_DAYS)
    
    # 第四步：展示热点股票买入测试结果（原有功能）
    display_results(future_return_stocks, test_date)
    
    # 第五步：模拟买入交易（V2.1新增）
    simulation_stocks = simulate_trading(hot_stocks, test_date, MONITOR_DAYS)
    
    # 第六步：展示模拟交易结果（V2.1新增）
    display_simulation_results(simulation_stocks, test_date)
    
    return simulation_stocks


if __name__ == "__main__":
    main()
