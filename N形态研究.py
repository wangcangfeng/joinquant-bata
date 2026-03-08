# N形态选股策略（研究版 V2.0）
# -*- coding: utf-8 -*-
"""
N形态选股策略（研究版 V2.1）

基于回测数据优化选股策略，提高胜率和收益率

回测数据（2025-12-10）：
- 选股池：173只符合首板条件的股票
- N形态：11只符合N形态的股票
- 5日胜率：18%（2/11）
- 5日平均收益：-6.42%

作者：基于V1.11优化
版本：V2.1
日期：2025-12-10
"""

import pandas as pd
import numpy as np
import datetime
from jqdata import *

# ==================== 配置参数 ====================

# 默认测试日期（可修改）
# 设置为 'auto' 表示自动使用当前日期（周六周日自动调整为周五）
TEST_DATE = '2026-02-24'  # 格式 '2022-01-01' 或设置为 'auto' 自动使用当前日期

# 监控天数（从T+1到选股日）
MONITOR_DAYS = 5  # 监控最多T+1至T+5日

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
        
        # 打印CSV文件的列名，方便调试
        print(f"  CSV文件列名: {df.columns.tolist()}")
        
        # 检查必要的列是否存在
        if '代码' not in df.columns:
            print(f"    错误：CSV文件中没有'代码'列")
            print(f"    实际列名: {df.columns.tolist()}")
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
        
        print(f"✅ 成功加载人气排行数据：{len(popularity_dict)} 只股票")
        
        return popularity_dict
    
    except FileNotFoundError:
        print(f"⚠️  警告：未找到人气排行数据文件 {file_path}")
        print(f"    将使用全A股作为股票池（不会引入人气排名因子）")
        return {}
    except Exception as e:
        print(f"❌ 错误：加载人气排行数据失败 - {e}")
        print(f"    将使用全A股作为股票池（不会引入人气排名因子）")
        return {}


# 查找过去多少个交易日的涨停板
LOOKBACK_DAYS = 5  # 查找过去5个交易日（12-03、12-04、12-05、12-08、12-09）的涨停板

# 一级筛选池大小
FIRST_LEVEL_POOL_SIZE = 150

# 最终展示标的数量
FINAL_DISPLAY_COUNT = 20

# 涨停筛选参数（基于三合一策略）
LIMIT_UP_PCT = 0.095  # 涨停阈值（9.5%）

# 首板质量参数（基于三合一策略，已放宽）
MIN_AVG_PRICE_INCREASE = 0.05    # 均价涨幅（5%，放宽）
MIN_MONEY = 30000000             # 最小成交额（3亿，放宽）
MAX_MONEY = 5000000000           # 最大成交额（50亿，放宽）
MIN_MARKET_CAP = 3000000000      # 最小总市值（30亿，放宽）
MAX_CIRCULATING_CAP = 50000000000 # 最大流通市值（500亿，放宽）

# N形态参数（V2.0优化版）
MAX_VOLUME_RATIO = 1.8           # T+1日最大量能比（1.8倍）
VOLUME_SHRINK_PCT = 0.90         # 缩量比例（90%，V2.1放宽：从70%提高至90%，适应当前牛市环境）
MIN_FALL_PCT = 0.01              # 最小回调幅度（1%，V2.1放宽：从2%降至1%）
MAX_FALL_PCT = 0.15              # 最大回调幅度（15%，V2.1放宽：从10%提高至15%）
MIN_SCORE = 60                   # 最低评分

# V2.0 新增严格过滤参数
MAX_LOWER_SHADOW_PCT = 0.05      # 最大下影线幅度（5%，过长可能是主力出货）
MIN_VOLUME_SHRINK_FOR_HIGH_SCORE = 0.80  # 高评分（>8分）需要更严格缩量（80%，V2.1放宽：从60%提高至80%）
MIN_MONITOR_DAYS_FOR_HIGH_SCORE = 3      # 高评分（>8分）至少监控3天

# 增强过滤参数
MAX_OPEN_PCT = 0.05              # 最大开盘涨幅（5%，排除一字板）
MIN_UPPER_SHADOW = 0.003         # 最小上影线幅度（0.3%）

# V1.7 新增过滤参数
CONTINUOUS_LIMIT_UP_DAYS = 3     # 连续涨停过滤：只过滤连续涨停>=4天的
MAX_MONTHLY_RISE_PCT = 0.50      # 近一个月涨幅过滤：最大涨幅50%
MONTHLY_TRADING_DAYS = 20        # 近一个月的交易日数（20个交易日）

# 次新股过滤天数
NEW_STOCK_DAYS = 50

# 相对位置窗口
RELATIVE_POSITION_DAYS = 60


# ==================== 辅助过滤函数（V1.7新增） ====================

def is_continuous_limit_up(stock_code, trade_date, max_continuous_days=3):
    """
    检查是否连续涨停（V1.8修改：只过滤四连板及以上）
    
    参数：
        stock_code: 股票代码
        trade_date: 涨停日期
        max_continuous_days: 最大允许连续涨停天数（3，即三连板及以下保留）
    
    返回：
        True: 连续涨停>=4天，需要过滤
        False: 连续涨停<=3天，保留
    """
    try:
        # 获取过去10个交易日的数据（足够检查连续涨停）
        past_days = get_trade_days(end_date=trade_date, count=10)
        
        if len(past_days) == 0:
            return False
        
        # 获取这些交易日的高价、收盘价和涨停价
        df = get_price(stock_code, start_date=past_days[0], end_date=trade_date,
                      frequency='daily',
                      fields=['close', 'high_limit'],
                      panel=False, fill_paused=False)
        
        if df is None or len(df) == 0:
            return False
        
        # 从涨停日（最后一行）开始，向前计算连续涨停的天数
        continuous_count = 0
        for i in range(len(df) - 1, -1, -1):
            row = df.iloc[i]
            # 判断是否涨停（收盘价=涨停价）
            if row['close'] == row['high_limit']:
                continuous_count += 1
            else:
                break  # 中断，不是连续涨停
        
        # 只过滤连续涨停>=4天的
        return continuous_count > max_continuous_days
    
    except Exception as e:
        return False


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
    股票池准备（V2.1版本：集成人气排行因子）
    
    优先使用人气前1000名作为股票池，如果数据不可用则降级为全A股
    
    步骤：
    1. 尝试加载人气排行数据（前1000名）
    2. 如果人气数据存在：
       - 以人气前1000名为初始股票池
       - 过滤ST、停牌、次新股
    3. 如果人气数据不存在：
       - 获取全A股作为初始股票池
       - 过滤科创北（只保留60、00开头）
       - 过滤ST、停牌、次新股
    """
    print("第一步：准备股票池...")
    
    # 尝试加载人气排行数据
    popularity_dict = load_popularity_ranking(date)
    
    # 根据人气排行数据选择初始股票池
    if popularity_dict:
        # 方案1：使用人气前1000名作为初始股票池
        initial_stocks = list(popularity_dict.keys())
        print(f"  使用人气前1000名作为初始股票池: {len(initial_stocks)} 只")
        use_popularity = True
    else:
        # 方案2：降级为全A股
        all_stocks = get_all_securities('stock', date).index.tolist()
        print(f"  全A股数量: {len(all_stocks)} 只")
        
        # 只保留主板（剔除科创板68、创业板30、北交所43/83/87）
        initial_stocks = [stock for stock in all_stocks if stock[:2] in ('60', '00')]
        print(f"  只保留主板（60沪市、00深市）: {len(initial_stocks)} 只")
        use_popularity = False
    
    # 验证股票代码有效性（过滤掉聚宽平台无法识别的股票）
    print(f"\n  [过滤1] 验证股票代码有效性...")
    def is_valid_stock(stock):
        stock_info = get_security_info(stock)
        return stock_info is not None
    
    valid_stocks = [stock for stock in initial_stocks if is_valid_stock(stock)]
    invalid_stocks = [stock for stock in initial_stocks if not is_valid_stock(stock)]
    
    if len(invalid_stocks) > 0:
        print(f"    过滤无效股票代码: {len(invalid_stocks)} 只")
        print(f"    无效股票示例: {invalid_stocks[:5]}")  # 显示前5个无效股票
    print(f"    有效股票数量: {len(valid_stocks)} 只")
    
    # 过滤次新股
    print(f"\n  [过滤2] 过滤次新股（上市{NEW_STOCK_DAYS}天内）...")
    def is_new_stock(stock, date, days):
        stock_info = get_security_info(stock)
        if stock_info is None:
            return False  # 无效股票，不算次新股
        d_date = pd.to_datetime(date).date()
        return (d_date - stock_info.start_date).days <= days
    
    new_stocks = [stock for stock in valid_stocks if is_new_stock(stock, date, NEW_STOCK_DAYS)]
    non_new_stocks = [stock for stock in valid_stocks if not is_new_stock(stock, date, NEW_STOCK_DAYS)]
    
    print(f"    过滤次新股: {len(new_stocks)} 只")
    if len(new_stocks) > 0:
        # 显示一些次新股示例（带上市天数）
        for stock in new_stocks[:3]:
            stock_info = get_security_info(stock)
            days_since_listing = (pd.to_datetime(date).date() - stock_info.start_date).days
            print(f"      {stock}: 上市{days_since_listing}天")
    print(f"    保留非次新股: {len(non_new_stocks)} 只")
    
    # 过滤ST股票（使用get_extras）
    print(f"\n  [过滤3] 过滤ST股票...")
    st_df = get_extras('is_st', non_new_stocks, start_date=date, end_date=date, df=True)
    st_df = st_df.T
    st_df.columns = ['is_st']
    
    st_stocks = list(st_df[st_df['is_st'] == True].index)
    non_st_stocks = list(st_df[st_df['is_st'] == False].index)
    
    print(f"    过滤ST股票: {len(st_stocks)} 只")
    if len(st_stocks) > 0:
        print(f"    ST股票示例: {st_stocks[:5]}")
    print(f"    保留非ST股票: {len(non_st_stocks)} 只")
    
    # 过滤停牌股票（使用get_price）
    print(f"\n  [过滤4] 过滤停牌股票...")
    paused_df = get_price(non_st_stocks, end_date=date, frequency='daily',
                         fields=['paused'], count=1, panel=False, fill_paused=True)
    paused_df = paused_df[paused_df['paused'] == 0]
    paused_stocks = list(set(non_st_stocks) - set(paused_df.code))
    
    print(f"    过滤停牌股票: {len(paused_stocks)} 只")
    if len(paused_stocks) > 0:
        print(f"    停牌股票示例: {paused_stocks[:5]}")
    print(f"    保留交易中股票: {len(paused_df.code)} 只")
    
    print(f"\n  📊 股票池过滤总结:")
    print(f"    初始股票池: {len(initial_stocks)} 只")
    print(f"    → 有效股票: {len(valid_stocks)} 只 (过滤无效: {len(invalid_stocks)}只)")
    print(f"    → 非次新股: {len(non_new_stocks)} 只 (过滤次新: {len(new_stocks)}只)")
    print(f"    → 非ST股票: {len(non_st_stocks)} 只 (过滤ST: {len(st_stocks)}只)")
    print(f"    → 最终股票池: {len(paused_df.code)} 只 (过滤停牌: {len(paused_stocks)}只)")
    filtered_stocks = list(paused_df.code)
    print(f"  过滤停牌后: {len(filtered_stocks)} 只")
    
    # 返回结果（包含人气排名字典）
    if use_popularity:
        return filtered_stocks, popularity_dict
    else:
        return filtered_stocks, {}


# ==================== 第二步：查找过去N日的涨停股票 ====================

def find_limit_up_stocks_lookback(stock_list, end_date, lookback_days=5):
    """
    查找过去N个交易日的涨停股票（V1.6重新实现）
    
    逻辑修正：
    - 不是查找当日涨停，而是查找过去N个交易日的涨停板
    - 对每只涨停股票，应用首板质量过滤
    - 返回格式：[(股票代码, 涨停日期), ...]
    - 不去重，保留所有涨停记录
    """
    print(f"\n第二步：查找{end_date}过去{lookback_days}个交易日的涨停板...")
    
    # 获取过去N+1个交易日（包含选股日）
    all_days = get_trade_days(end_date=end_date, count=lookback_days+1)
    # 只取前lookback_days个（选股日之前的交易日）
    lookback_days_list = all_days[:lookback_days]
    
    print(f"  监控的交易日: {[d.strftime('%Y-%m-%d') for d in lookback_days_list]}")
    
    # 存储所有符合条件的涨停股票：[(股票代码, 涨停日期), ...]
    all_limit_up_stocks = []
    
    # 日期统计
    date_stats = {d.strftime('%Y-%m-%d'): 0 for d in lookback_days_list}
    
    # 循环遍历每个交易日
    for day_idx, trade_date in enumerate(lookback_days_list):
        date_str = trade_date.strftime('%Y-%m-%d')
        print(f"\n  检查 {date_str} 的涨停股票...")
        
        # 第一步：只获取close和high_limit，筛选涨停股票
        df = get_price(stock_list, end_date=date_str, frequency='daily',
                      fields=['close', 'high_limit'],  # 只2个字段
                      count=1, panel=False, fill_paused=False, skip_paused=False)
        
        df = df.dropna()
        
        # 筛选涨停股票（收盘价=涨停价）
        limit_up_df = df[df['close'] == df['high_limit']]
        limit_up_stocks = list(limit_up_df.code)
        
        print(f"    {date_str} 涨停股票数量: {len(limit_up_stocks)} 只")
        
        if len(limit_up_stocks) == 0:
            print(f"    无涨停股票")
            continue
        
        # 第二步：对涨停股票获取详细数据，应用首板质量过滤
        df_detail = get_price(limit_up_stocks, end_date=date_str, frequency='daily',
                              fields=['open', 'close', 'high', 'low', 'volume', 'money'],  # 6个字段
                              count=1, panel=False, fill_paused=False, skip_paused=False)
        
        df_detail = df_detail.dropna()
        
        # 获取ST和停牌股票
        st_df = get_extras('is_st', limit_up_stocks, start_date=date_str, end_date=date_str, df=True)
        if not st_df.empty:
            st_df = st_df.T
            st_df.columns = ['is_st']
            st_stocks = set(st_df[st_df['is_st'] == True].index)
        else:
            st_stocks = set()
        
        paused_df = get_price(limit_up_stocks, end_date=date_str, frequency='daily',
                             fields=['paused'], count=1, panel=False, fill_paused=True)
        if not paused_df.empty:
            paused_stocks = set(paused_df[paused_df['paused'] == 1]['code'].tolist())
        else:
            paused_stocks = set()
        
        # 统计过滤数量（每日单独统计）
        stats = {
            'total': len(limit_up_stocks),
            'st': 0,
            'paused': 0,
            'missing_data': 0,
            'money': 0,
            'avg_price': 0,
            'valuation_empty': 0,
            'market_cap': 0,
            'circulating_cap': 0,
            'rise_low_volume': 0,
            'days_insufficient': 0,  # V1.5新增
            'continuous_limit_up': 0,  # V1.7新增：连续涨停
            'monthly_rise_too_high': 0,  # V1.7新增：近一个月涨幅过高
            'passed': 0
        }
        
        filtered_samples = []
        
        # 遍历涨停股票，应用首板质量过滤
        for stock in limit_up_stocks:
            try:
                # 过滤ST和停牌
                if stock in st_stocks:
                    stats['st'] += 1
                    continue
                if stock in paused_stocks:
                    stats['paused'] += 1
                    continue
                
                # 检查数据完整性
                if stock not in df_detail.code.values:
                    stats['missing_data'] += 1
                    if len(filtered_samples) < 3:
                        filtered_samples.append(f"{stock}: 数据缺失")
                    continue
                
                stock_data = df_detail[df_detail.code == stock].iloc[0]
                
                # 计算均价涨幅
                avg_price_increase = (stock_data['money'] / stock_data['volume'] / stock_data['close'] * 1.1 - 1)
                
                # 成交额过滤
                if stock_data['money'] < MIN_MONEY or stock_data['money'] > MAX_MONEY:
                    stats['money'] += 1
                    if len(filtered_samples) < 3:
                        filtered_samples.append(f"{stock}: 成交额{stock_data['money']/100000000:.2f}亿")
                    continue
                
                # 均价涨幅过滤
                if avg_price_increase < MIN_AVG_PRICE_INCREASE:
                    stats['avg_price'] += 1
                    if len(filtered_samples) < 3:
                        filtered_samples.append(f"{stock}: 均价涨幅{avg_price_increase:.2%}")
                    continue
                
                # 获取市值数据（使用query + get_fundamentals，参考聚官认证代码）
                q = query(
                    valuation.market_cap,
                    valuation.circulating_market_cap
                ).filter(
                    valuation.code == stock
                )
                fundamentals = get_fundamentals(q, date_str)
                
                if fundamentals is None or len(fundamentals) == 0:
                    stats['valuation_empty'] += 1
                    if len(filtered_samples) < 3:
                        filtered_samples.append(f"{stock}: 市值数据为空")
                    continue
                
                market_cap = fundamentals['market_cap'][0]  # 单位：亿元
                circulating_market_cap = fundamentals['circulating_market_cap'][0]  # 单位：亿元
                
                # 市值过滤（注意：get_fundamentals返回的市值单位是亿元）
                if market_cap < MIN_MARKET_CAP / 100000000:
                    stats['market_cap'] += 1
                    if len(filtered_samples) < 3:
                        filtered_samples.append(f"{stock}: 总市值{market_cap:.2f}亿")
                    continue
                if circulating_market_cap > MAX_CIRCULATING_CAP / 100000000:
                    stats['circulating_cap'] += 1
                    if len(filtered_samples) < 3:
                        filtered_samples.append(f"{stock}: 流通市值{circulating_market_cap:.2f}亿")
                    continue
                
                # V1.5 新增：检查涨停日到选股日的交易日数量
                # N形态需要至少T+1和T+2的数据才能判断，所以至少需要2天
                days_to_end = len(get_trade_days(start_date=trade_date, end_date=end_date))
                if days_to_end < 2:  # 只有T+1的数据（即选股日当天），无法判断N形态
                    if len(filtered_samples) < 3:
                        filtered_samples.append(f"{stock}: 监控天数不足({days_to_end}天)")
                    stats['days_insufficient'] += 1
                    continue
                
                # V1.7 新增：检查是否连续涨停
                if is_continuous_limit_up(stock, trade_date, CONTINUOUS_LIMIT_UP_DAYS):
                    if len(filtered_samples) < 3:
                        filtered_samples.append(f"{stock}: 连续涨停")
                    stats['continuous_limit_up'] += 1
                    continue
                
                # V1.7 新增：检查近一个月涨幅是否过高
                if is_monthly_rise_too_high(stock, trade_date, MONTHLY_TRADING_DAYS, MAX_MONTHLY_RISE_PCT):
                    if len(filtered_samples) < 3:
                        filtered_samples.append(f"{stock}: 近一月涨幅过高")
                    stats['monthly_rise_too_high'] += 1
                    continue
                
                # 通过首板质量过滤
                # 修改为不去重，保留所有涨停记录
                all_limit_up_stocks.append((stock, trade_date))
                date_stats[date_str] += 1
                stats['passed'] += 1
            
            except Exception as e:
                stats['rise_low_volume'] += 1
                if len(filtered_samples) < 3:
                    filtered_samples.append(f"{stock}: 异常({str(e)[:30]})")
                continue
        
        # 打印每日统计
        print(f"    统计: 总{stats['total']}, ST{stats['st']}, 停牌{stats['paused']}, "
              f"缺失{stats['missing_data']}, 成交额{stats['money']}, 均价{stats['avg_price']}, "
              f"市值空{stats['valuation_empty']}, 总市值{stats['market_cap']}, 流通市值{stats['circulating_cap']}, "
              f"监控天数不足{stats['days_insufficient']}, 连续涨停{stats['continuous_limit_up']}, "
              f"近月涨幅过高{stats['monthly_rise_too_high']}, 异常{stats['rise_low_volume']}")
        
        if filtered_samples:
            print(f"    通过: {stats['passed']}只，过滤示例: {', '.join(filtered_samples)}")
    
    print(f"\n{'-'*100}")

    print(f"\n  总计: {len(all_limit_up_stocks)}只符合条件的涨停板股票（过去{lookback_days}天，不去重）")
    
    # 按日期统计分布
    print(f"  分布: {', '.join([f'{d}: {date_stats[d]}只' for d in sorted(date_stats.keys())])}")
    
    # 按日期排序
    all_limit_up_stocks.sort(key=lambda x: x[1])
    
    return all_limit_up_stocks


def display_limit_up_details(limit_up_list, end_date):
    """
    详细展示选股池股票信息（支持两种格式）
    
    格式1（选股池）：(股票代码, 涨停日期)
    格式2（N形态）：(股票代码, 涨停日期, 评分, 形态信息字典)
    
    显示内容：
    1. 从哪一天获取数据（涨停日期）
    2. 获取到了什么数据（开高低收、成交量）
    3. 形态识别的结果
    4. 是否合格
    5. 从涨停日至选股日的每一天判别情况
    """
    for idx, item in enumerate(limit_up_list, 1):
        # 兼容三种数据格式
        if len(item) == 2:
            # 格式1：(股票代码, 涨停日期)
            stock_code, limit_up_date = item
            score = None
            pattern_info = None
            popularity_rank = None
        elif len(item) == 4:
            # 格式2：(股票代码, 涨停日期, 评分, 形态信息字典)
            stock_code, limit_up_date, score, pattern_info = item
            popularity_rank = None
        elif len(item) == 5:
            # 格式3：(股票代码, 涨停日期, 评分, 形态信息字典, 人气排名)
            stock_code, limit_up_date, score, pattern_info, popularity_rank = item
        else:
            print(f"\n{idx}. ❌ 数据格式错误")
            continue
        
        limit_up_date_str = limit_up_date.strftime('%Y-%m-%d')
        end_date_str = end_date
        
        # 获取股票数据（从涨停日到选股日）
        df = get_price(stock_code, start_date=limit_up_date_str, end_date=end_date_str,
                      frequency='daily',
                      fields=['open', 'close', 'high', 'low', 'volume', 'money'],
                      panel=False, fill_paused=False)
        
        if df is None or len(df) == 0:
            print(f"\n{idx}. {stock_code} {limit_up_date_str}")
            print(f"   ❌ 无法获取数据")
            continue
        
        # 获取股票名称
        stock_name = get_security_info(stock_code).display_name
        # 格式化股票名称：三个字在中间添加空格
        stock_name_formatted = format_stock_name(stock_name)
        
        # 如果是N形态股票，显示评分
        if score is not None:
            print(f"\n{idx}. {stock_code} {stock_name_formatted} {limit_up_date_str} 涨停（评分: {score:.1f}）")
        else:
            print(f"\n{idx}. {stock_code} {stock_name_formatted} {limit_up_date_str} 涨停")
        print(f"   " + "-"*96)
        
        # 显示T日（涨停日）数据
        t_day = df.iloc[0]
        print(f"   T日（涨停）: 开{t_day['open']:.2f} 高{t_day['high']:.2f} 低{t_day['low']:.2f} "
              f"收{t_day['close']:.2f} 成交{t_day['money']/100000000:.2f}亿")
        
        # 显示T+1至选股日的每一天数据
        for day_idx in range(1, len(df)):
            row = df.iloc[day_idx]
            day_date = df.index[day_idx].strftime('%Y-%m-%d')
            day_name = f"T+{day_idx}" if day_idx <= 5 else f"选股后{day_idx-5}天"
            
            # 判断条件
            if day_idx == 1:
                # T+1日：冲高回落
                surge_check = row['high'] > t_day['high']
                fall_check = row['close'] < t_day['high']
                result = "✓" if (surge_check and fall_check) else "✗"
                print(f"   {day_name} {day_date}: 开{row['open']:.2f} 高{row['high']:.2f} 低{row['low']:.2f} "
                      f"收{row['close']:.2f} | 冲高{'✓' if surge_check else '✗'} 回落{'✓' if fall_check else '✗'} "
                      f"| 冲高回落{result}")
            else:
                # T+2至T+5日：缩量止跌
                # 计算回调幅度
                fall_pct = (t_day['close'] - row['close']) / t_day['close']
                # 计算缩量比例
                volume_ratio = row['volume'] / t_day['volume'] if t_day['volume'] > 0 else 1
                # 计算下影线
                lower_shadow = (row['close'] - row['low']) / row['close']
                
                # 判断条件
                is_shrinking = volume_ratio <= VOLUME_SHRINK_PCT
                is_falling = MIN_FALL_PCT <= fall_pct <= MAX_FALL_PCT
                has_lower_shadow = lower_shadow >= MIN_FALL_PCT
                
                # 日志输出：使用与实际筛选逻辑一致的判断（只要求缩量+回调）
                result = "✓" if (is_shrinking and is_falling) else "✗"
                print(f"   {day_name} {day_date}: 开{row['open']:.2f} 高{row['high']:.2f} 低{row['low']:.2f} "
                      f"收{row['close']:.2f} | 回调{fall_pct*100:.1f}% 缩量{volume_ratio*100:.0f}% "
                      f"下影{lower_shadow*100:.1f}% | 缩量止跌{result}")
        
        # 整体判断
        if len(df) >= 2:
            t1_day = df.iloc[1]
            condition1 = (t1_day['high'] > t_day['high']) and (t1_day['close'] < t_day['high'])
            
            condition2 = False
            if len(df) >= 3:
                for day_idx in range(2, min(7, len(df))):
                    row = df.iloc[day_idx]
                    fall_pct = (t_day['close'] - row['close']) / t_day['close']
                    volume_ratio = row['volume'] / t_day['volume'] if t_day['volume'] > 0 else 1
                    lower_shadow = (row['close'] - row['low']) / row['close']
                    
                    if volume_ratio <= VOLUME_SHRINK_PCT and MIN_FALL_PCT <= fall_pct <= MAX_FALL_PCT:
                        condition2 = True
                        break
            
            final_result = "✓ 合格" if (condition1 and condition2) else "✗ 不合格"
            print(f"   " + "-"*96)
            print(f"   综合判断: T+1冲高回落{'✓' if condition1 else '✗'} | "
                  f"T+2至T+5缩量止跌{'✓' if condition2 else '✗'} | {final_result}")


# ==================== 第三步：筛选N形态 ====================

def find_n_patterns_stock(stock_with_date, end_date, monitor_days=5, current_index=0, total_stocks=0, return_filter_reason=False):
    """
    对单只股票检查是否形成N形态
    
    参数：
        stock_with_date: (股票代码, 涨停日期)
        end_date: 选股日
        monitor_days: 监控天数
        current_index: 当前股票索引
        total_stocks: 总股票数
        return_filter_reason: 是否返回过滤原因（用于统计）
    
    返回：
        如果 return_filter_reason=False: (股票代码, 涨停日期, 评分, 形态信息字典)
        如果 return_filter_reason=True: (股票代码, 涨停日期, 评分, 形态信息字典, 过滤原因, 详细信息字典) 或 None
            详细信息字典包含: score, min_volume_ratio, max_lower_shadow, surge_pct, fall_pct等
    """
    stock_code, limit_up_date = stock_with_date
    limit_up_date_str = limit_up_date.strftime('%Y-%m-%d')
    filter_reason = None
    detail_info = {}  # 用于存储详细信息
    
    # 获取从涨停日到选股日的数据
    df = get_price(stock_code, start_date=limit_up_date_str, end_date=end_date,
                  frequency='daily',
                  fields=['open', 'close', 'high', 'low', 'volume', 'money'],
                  panel=False, fill_paused=False)
    
    if df is None or len(df) < 2:
        filter_reason = 'no_data'
        if return_filter_reason:
            return (stock_code, None, None, None, filter_reason, {})
        return None
    
    # 获取T日（涨停日）数据
    t_day = df.iloc[0]
    
    # 获取T+1日数据
    t1_day = df.iloc[1]
    
    # 条件1：T+1日冲高回落
    condition1_surge = t1_day['high'] > t_day['high']
    condition1_fall = t1_day['close'] < t_day['high']
    condition1 = condition1_surge and condition1_fall
    
    # 条件2：T+2至T+5日缩量止跌（必须选股日当天满足）
    condition2 = False
    max_fall_pct = 0
    min_volume_ratio = 1.0
    max_lower_shadow = 0
    
    if len(df) >= 3:
        for day_idx in range(2, min(monitor_days + 1, len(df))):
            row = df.iloc[day_idx]
            
            # 计算回调幅度
            fall_pct = (t_day['close'] - row['close']) / t_day['close']
            
            # 计算缩量比例
            volume_ratio = row['volume'] / t_day['volume'] if t_day['volume'] > 0 else 1.0
            
            # 计算下影线
            lower_shadow = (row['close'] - row['low']) / row['close']
            
            # 更新最大值
            max_fall_pct = max(max_fall_pct, fall_pct)
            min_volume_ratio = min(min_volume_ratio, volume_ratio)
            max_lower_shadow = max(max_lower_shadow, lower_shadow)
        
        # V2.1 修改：要求选股日当天必须满足缩量止跌条件
        # 获取选股日（最后一天）的数据
        last_day_idx = min(monitor_days, len(df) - 1)
        if last_day_idx >= 2:
            last_row = df.iloc[last_day_idx]
            
            # 重新计算选股日的回调幅度和缩量比例
            fall_pct = (t_day['close'] - last_row['close']) / t_day['close']
            volume_ratio = last_row['volume'] / t_day['volume'] if t_day['volume'] > 0 else 1.0
            
            # 判断选股日当天是否满足缩量止跌
            condition2 = (volume_ratio <= VOLUME_SHRINK_PCT and MIN_FALL_PCT <= fall_pct <= MAX_FALL_PCT)
    
    # 综合判断
    if not condition1:
        filter_reason = 'no_surge_fall'
        if return_filter_reason:
            return (stock_code, None, None, None, filter_reason, detail_info)
        return None
    
    if not condition2:
        filter_reason = 'no_shrink_stop'
        if return_filter_reason:
            return (stock_code, None, None, None, filter_reason, detail_info)
        return None
    
    # V2.0 优化评分模型
    # 基于回测数据分析，调整权重：
    # - 缩量权重提高：从20%提高到40%（成功案例缩量45%、68%）
    # - 回落权重降低：从30%降低到15%（新大洲A回落3.39%但亏损严重）
    # - 下影线权重降低：从30%降低到10%（新大洲A下影10.13%是主力出货）
    # - 冲高权重保持：从20%提高到25%（冲高适中更好）
    # - 新增监控天数加分：监控天数>=3天加分（充分观察）

    score = 0
    
    # 1. 冲高幅度（权重25%，越大越好）
    # 成功案例：振华股份3.57%，百花医药2.14%
    # 失败案例：新大洲A4.93%，安泰集团7.33%
    # 结论：冲高幅度适中更好（2%-5%）
    surge_pct = (t1_day['high'] - t_day['close']) / t_day['close']
    if 0.02 <= surge_pct <= 0.05:  # 2%-5%为最佳区间
        score += surge_pct * 30
    else:
        score += surge_pct * 15  # 超出区间权重降低
    
    # 2. 回落幅度（权重15%，适中更好）
    # 成功案例：振华股份0.35%，百花医药0.65%（很小）
    # 失败案例：华阳新材3.05%，安泰集团6.98%（较大）
    # 结论：回落越小越好
    fall_pct = (t_day['high'] - t1_day['close']) / t_day['high']
    if MIN_FALL_PCT <= fall_pct <= MAX_FALL_PCT:
        # 回落越小加分越多（最多15分）
        score += (MAX_FALL_PCT - fall_pct) / MAX_FALL_PCT * 15
    else:
        score += 0  # 超出区间不加分
    
    # 3. 缩量比例（权重40%，越小越好，关键指标）
    # 成功案例：振华股份45%，百花医药68%（明显缩量）
    # 失败案例：新大洲A86%，深华发A91%（几乎没缩量）
    # 结论：缩量<70%是关键成功因素
    if min_volume_ratio < 0.70:
        score += (0.70 - min_volume_ratio) / 0.70 * 40  # 最多40分
    elif min_volume_ratio < 0.80:
        score += (0.80 - min_volume_ratio) / 0.80 * 20  # 缩量一般，最多20分
    else:
        score += 0  # 缩量不明显，不加分
    
    # 4. 下影线（权重10%，适中更好）
    # 成功案例：振华股份2.73%，百花医药1.43%（适中）
    # 失败案例：新大洲A10.13%（极长，主力出货）
    # 结论：下影线过长是风险信号
    if max_lower_shadow <= 0.03:
        score += max_lower_shadow * 30  # 下影线短，加分较多
    elif max_lower_shadow <= MAX_LOWER_SHADOW_PCT:
        score += max_lower_shadow * 10  # 下影线适中，加分较少
    else:
        score -= (max_lower_shadow - MAX_LOWER_SHADOW_PCT) * 50  # 下影线过长，扣分
    
    # 5. 监控天数（权重10%，充分观察）
    # 成功案例：振华股份3天，百花医药3天
    # 结论：至少监控3天才能判断形态
    if len(df) - 1 >= 3:
        score += 10  # 充分观察，加10分
    elif len(df) - 1 >= 2:
        score += 5   # 观察不足，加5分
    else:
        score += 0   # 观察时间太短，不加分
    
    # 6. 特殊加分项
    # T+1日冲高回落明显（冲高>回落）
    if surge_pct > fall_pct * 2:
        score += 5  # 冲高明显大于回落，加分
    
    # 回调幅度适中（2%-6%）
    if 0.02 <= max_fall_pct <= 0.06:
        score += 3  # 回调适中，加分
    
    # 存储详细信息（用于过滤统计）
    detail_info.update({
        'score': score,
        'min_volume_ratio': min_volume_ratio,
        'max_lower_shadow': max_lower_shadow,
        'surge_pct': surge_pct,
        'fall_pct': fall_pct,
        'max_fall_pct': max_fall_pct
    })
    
    # V2.0 新增：严格过滤条件
    # 基于回测数据，添加更严格的过滤条件，提高胜率
    
    # 1. 过滤下影线过长的股票（可能是主力出货）
    # 失败案例：新大洲A下影10.13%，5日亏损15.05%
    if max_lower_shadow > MAX_LOWER_SHADOW_PCT:
        filter_reason = 'lower_shadow_long'
        if return_filter_reason:
            return (stock_code, None, None, None, filter_reason, detail_info)
        return None  # 下影线>5%，过滤
    
    # 2. 高评分（>8分）需要更严格缩量
    # 失败案例：华阳新材评分10.3但缩量62%，5日亏损7.15%
    if score > 8.0 and min_volume_ratio > MIN_VOLUME_SHRINK_FOR_HIGH_SCORE:
        filter_reason = 'high_score_no_shrink'
        if return_filter_reason:
            return (stock_code, None, None, None, filter_reason, detail_info)
        return None  # 高评分但缩量不严格，过滤
    
    # 3. 低评分（<5分）直接过滤
    # 失败案例：深华发A评分2.4，5日亏损15.71%
    if score < 5.0:
        filter_reason = 'score_too_low'
        if return_filter_reason:
            return (stock_code, None, None, None, filter_reason, detail_info)
        return None  # 评分太低，过滤
    
    # 4. 高评分（>8分）至少监控3天
    # 确保有足够的数据判断形态
    if score > 8.0 and len(df) - 1 < MIN_MONITOR_DAYS_FOR_HIGH_SCORE:
        filter_reason = 'high_score_no_days'
        if return_filter_reason:
            return (stock_code, None, None, None, filter_reason, detail_info)
        return None  # 高评分但监控天数不足，过滤
    
    # 5. 过滤缩量不明显的股票
    # 失败案例：深华发A缩量91%，5日亏损15.71%
    # V2.1 放宽：适应当前牛市环境，从90%放宽至95%
    if min_volume_ratio > 0.95:
        filter_reason = 'no_shrink'
        if return_filter_reason:
            return (stock_code, None, None, None, filter_reason, detail_info)
        return None  # 缩量>95%，几乎没缩量，过滤
    
    # V2.0 新增：技术面动态评估
    # 添加MA、MACD等技术指标评估，提高选股准确性
    try:
        # 获取过去30个交易日的数据（用于计算MA）
        past_30_days = get_trade_days(end_date=limit_up_date, count=30)
        
        if len(past_30_days) >= 20:
            # 获取历史数据
            df_history = get_price(stock_code, start_date=past_30_days[0], end_date=limit_up_date_str,
                                 frequency='daily',
                                 fields=['close', 'volume'],
                                 panel=False, fill_paused=False)
            
            if df_history is not None and len(df_history) >= 20:
                # 计算MA5、MA10、MA20
                df_history['ma5'] = df_history['close'].rolling(window=5).mean()
                df_history['ma10'] = df_history['close'].rolling(window=10).mean()
                df_history['ma20'] = df_history['close'].rolling(window=20).mean()
                
                # 获取最新的MA值（涨停日）
                last_row = df_history.iloc[-1]
                ma5 = last_row['ma5']
                ma10 = last_row['ma10']
                ma20 = last_row['ma20']
                
                # 技术面评估
                # 1. MA趋势向上（MA5 > MA10 > MA20）
                if not pd.isna(ma5) and not pd.isna(ma10) and not pd.isna(ma20):
                    if ma5 > ma10 and ma10 > ma20:
                        score += 3  # MA趋势向上，加分
                    elif ma5 < ma10:
                        score -= 2  # MA趋势向下，扣分
                
                # 2. 价格在MA20上方（强势股）
                if not pd.isna(ma20) and t_day['close'] > ma20:
                    score += 2  # 价格在MA20上方，加分
                elif not pd.isna(ma20) and t_day['close'] < ma20 * 0.95:
                    score -= 5  # 价格低于MA20超过5%，弱势股，扣分
                
                # 3. 成交量分析
                # 涨停日成交量是否放量（>MA5量）
                df_history['vol_ma5'] = df_history['volume'].rolling(window=5).mean()
                vol_ma5 = last_row['vol_ma5']
                
                if not pd.isna(vol_ma5) and t_day['volume'] > vol_ma5 * 1.5:
                    score += 2  # 涨停放量，加分
                elif not pd.isna(vol_ma5) and t_day['volume'] < vol_ma5 * 0.8:
                    score -= 2  # 涨停缩量，扣分
    except Exception as e:
        # 技术面评估失败，不影响选股
        pass
    
    # 1.10 新增：计算未来5日收益率（回测评估用）
    # 买入价格：选股日（end_date）的收盘价
    # df是从涨停日到选股日的数据，最后一行是选股日
    buy_price = df.iloc[-1]['close']
    
    # 获取未来5个交易日的收盘价（选股日之后的交易日，不包括选股日）
    future_returns = []
    try:
        # 获取未来6个交易日（包括选股日），然后取后5个
        future_days = get_trade_days(start_date=end_date, count=6)
        
        if len(future_days) > 1:
            # 获取未来数据（从选股日的下一个交易日开始）
            df_future = get_price(stock_code, start_date=future_days[1], end_date=future_days[-1],
                                 frequency='daily',
                                 fields=['close'],
                                 panel=False, fill_paused=False)
            
            if df_future is not None and len(df_future) > 0:
                # 计算未来1-5日的收益率
                for i in range(min(5, len(df_future))):
                    future_close = df_future.iloc[i]['close']
                    future_return = (future_close - buy_price) / buy_price
                    future_returns.append(future_return)
        
        # 填充不足5天的数据为None
        while len(future_returns) < 5:
            future_returns.append(None)
    except Exception as e:
        # 如果获取未来数据失败，填充None
        while len(future_returns) < 5:
            future_returns.append(None)
    
    # 形态信息
    pattern_info = {
        'stock_code': stock_code,
        'limit_up_date': limit_up_date_str,
        'surge_pct': surge_pct,
        'fall_pct': fall_pct,
        'max_fall_pct': max_fall_pct,
        'min_volume_ratio': min_volume_ratio,
        'max_lower_shadow': max_lower_shadow,
        'monitor_days': len(df) - 1,
        'score': score,
        'future_returns': future_returns  # V1.9新增：未来1-5日收益率
    }
    
    if return_filter_reason:
        return (stock_code, limit_up_date, score, pattern_info, filter_reason, detail_info)
    else:
        return (stock_code, limit_up_date, score, pattern_info)


def find_n_patterns_all(limit_up_list, end_date, monitor_days=5, popularity_dict=None):
    """
    对所有涨停股票筛选N形态（V2.1版本：添加人气排名标注）
    
    参数：
        limit_up_list: [(股票代码, 涨停日期), ...]
        end_date: 选股日
        monitor_days: 监控天数
        popularity_dict: {股票代码: 人气排名} 的字典，可选
    
    返回：
        [(股票代码, 涨停日期, 评分, 形态信息字典, 人气排名), ...]
        如果没有人气排名数据，人气排名为None
    """
    if popularity_dict is None:
        popularity_dict = {}
    
    print(f"\n第三步：筛选N形态...")
    print(f"  待检查股票数: {len(limit_up_list)} 只")
    if popularity_dict:
        print(f"  已加载人气排行数据，将标注人气排名")
    
    n_pattern_stocks = []
    
    # 初始化过滤统计
    filter_stats = {
        'total': len(limit_up_list),
        'no_data': 0,           # 数据不足
        'no_surge_fall': 0,     # 未满足冲高回落
        'no_shrink_stop': 0,    # 未满足缩量止跌
        'lower_shadow_long': 0, # 下影线过长
        'high_score_no_shrink': 0,  # 高评分但缩量不严格
        'score_too_low': 0,     # 评分太低
        'high_score_no_days': 0,   # 高评分但监控天数不足
        'no_shrink': 0,         # 缩量不明显
        'passed': 0             # 通过筛选
    }
    
    # 记录过滤示例
    filter_samples = {
        'no_data': [],
        'no_surge_fall': [],
        'no_shrink_stop': [],
        'lower_shadow_long': [],
        'high_score_no_shrink': [],
        'score_too_low': [],
        'high_score_no_days': [],
        'no_shrink': []
    }
    
    for idx, stock_with_date in enumerate(limit_up_list):
        current_index = idx + 1
        total_stocks = len(limit_up_list)
        
        result = find_n_patterns_stock(
            stock_with_date, 
            end_date, 
            monitor_days,
            current_index,
            total_stocks,
            return_filter_reason=True  # 返回过滤原因
        )
        
        # 解构结果
        if len(result) == 6:  # 返回了过滤原因和详细信息
            stock_code, limit_up_date, score, pattern_info, filter_reason, detail_info = result
        elif len(result) == 5:  # 返回了过滤原因但没有详细信息（兼容旧版本）
            stock_code, limit_up_date, score, pattern_info, filter_reason = result
            detail_info = {}
        else:  # 通过筛选（4个元素）
            stock_code, limit_up_date, score, pattern_info = result
            filter_reason = None
            detail_info = {}
        
        if filter_reason is not None:
            # 记录过滤原因
            filter_stats[filter_reason] += 1
            
            # 记录过滤示例（每个类别最多3个）
            # 只在股票代码有效时记录示例
            if filter_reason in filter_samples and len(filter_samples[filter_reason]) < 3 and stock_code is not None:
                stock_name = get_security_info(stock_code).display_name
                stock_code_short = stock_code.split('.')[0]
                
                # 根据过滤原因生成描述
                if filter_reason == 'no_data':
                    desc = f"{stock_code_short}-{stock_name}"
                elif filter_reason == 'no_surge_fall':
                    desc = f"{stock_code_short}-{stock_name}"
                elif filter_reason == 'no_shrink_stop':
                    desc = f"{stock_code_short}-{stock_name}"
                elif filter_reason == 'lower_shadow_long':
                    shadow_pct = detail_info.get('max_lower_shadow', 0) * 100
                    desc = f"{stock_code_short}-{stock_name}(下影{shadow_pct:.1f}%)"
                elif filter_reason == 'high_score_no_shrink':
                    score_val = detail_info.get('score', 0)
                    vol_ratio = detail_info.get('min_volume_ratio', 0) * 100
                    desc = f"{stock_code_short}-{stock_name}(评分{score_val:.1f},缩量{vol_ratio:.0f}%)"
                elif filter_reason == 'score_too_low':
                    score_val = detail_info.get('score', 0)
                    desc = f"{stock_code_short}-{stock_name}(评分{score_val:.1f})"
                elif filter_reason == 'high_score_no_days':
                    score_val = detail_info.get('score', 0)
                    desc = f"{stock_code_short}-{stock_name}(评分{score_val:.1f})"
                elif filter_reason == 'no_shrink':
                    vol_ratio = detail_info.get('min_volume_ratio', 0) * 100
                    desc = f"{stock_code_short}-{stock_name}(缩量{vol_ratio:.0f}%)"
                else:
                    desc = f"{stock_code_short}-{stock_name}"
                
                filter_samples[filter_reason].append(desc)
        else:
            # 通过筛选
            filter_stats['passed'] += 1
            
            # 添加人气排名
            popularity_rank = popularity_dict.get(stock_code, None)
            
            # 重新组装结果（添加人气排名）
            n_pattern_stocks.append((stock_code, limit_up_date, score, pattern_info, popularity_rank))
    
    # 按评分排序
    n_pattern_stocks.sort(key=lambda x: x[2], reverse=True)
    
    print(f"\n  找到 {len(n_pattern_stocks)} 只符合N形态的股票")
    
    # 打印过滤统计
    print(f"\n  📊 N形态筛选统计:")
    print(f"    待检查总数: {filter_stats['total']} 只")
    print(f"    ├─ 数据不足: {filter_stats['no_data']} 只")
    if filter_samples['no_data']:
        print(f"    │  示例: {', '.join(filter_samples['no_data'][:3])}")
    print(f"    ├─ 未冲高回落: {filter_stats['no_surge_fall']} 只")
    if filter_samples['no_surge_fall']:
        print(f"    │  示例: {', '.join(filter_samples['no_surge_fall'][:3])}")
    print(f"    ├─ 未缩量止跌: {filter_stats['no_shrink_stop']} 只")
    if filter_samples['no_shrink_stop']:
        print(f"    │  示例: {', '.join(filter_samples['no_shrink_stop'][:3])}")
    print(f"    ├─ 下影线过长(>5%): {filter_stats['lower_shadow_long']} 只")
    if filter_samples['lower_shadow_long']:
        print(f"    │  示例: {', '.join(filter_samples['lower_shadow_long'][:3])}")
    print(f"    ├─ 高评分但缩量不严格: {filter_stats['high_score_no_shrink']} 只")
    if filter_samples['high_score_no_shrink']:
        print(f"    │  示例: {', '.join(filter_samples['high_score_no_shrink'][:3])}")
    print(f"    ├─ 高评分但天数不足: {filter_stats['high_score_no_days']} 只")
    if filter_samples['high_score_no_days']:
        print(f"    │  示例: {', '.join(filter_samples['high_score_no_days'][:3])}")
    print(f"    ├─ 评分太低(<5分): {filter_stats['score_too_low']} 只")
    if filter_samples['score_too_low']:
        print(f"    │  示例: {', '.join(filter_samples['score_too_low'][:3])}")
    print(f"    ├─ 缩量不明显(>95%): {filter_stats['no_shrink']} 只")
    if filter_samples['no_shrink']:
        print(f"    │  示例: {', '.join(filter_samples['no_shrink'][:3])}")
    print(f"    └─ ✅ 通过筛选: {filter_stats['passed']} 只")
    
    # 打印详细过滤总结
    filtered_total = filter_stats['no_data'] + filter_stats['no_surge_fall'] + filter_stats['no_shrink_stop'] + \
                    filter_stats['lower_shadow_long'] + filter_stats['high_score_no_shrink'] + \
                    filter_stats['score_too_low'] + filter_stats['no_shrink']
    print(f"\n  📋 过滤总结: {filter_stats['total']}只 → {filter_stats['passed']}只 (过滤{filtered_total}只, 通过率{filter_stats['passed']/filter_stats['total']*100:.1f}%)")
    
    if len(n_pattern_stocks) > 0:
        print(f"\n  📊 N形态评分排名（前{min(FINAL_DISPLAY_COUNT, len(n_pattern_stocks))}只）：基于选股日{end_date}买入的后期涨幅展示")
        print("="*145)
        print(f"  排名 代码-名称        涨停日    冲高%   回落%  回调%  缩量%  下影% 天数 | 评分 | 人气 | 1日%   2日%   3日%   4日%   5日%")
        print("-"*145)
        
        for idx, (stock_code, limit_up_date, score, pattern_info, popularity_rank) in enumerate(n_pattern_stocks[:FINAL_DISPLAY_COUNT], 1):
            stock_name = get_security_info(stock_code).display_name
            # 格式化股票名称：三个字在中间添加空格
            stock_name_formatted = format_stock_name(stock_name)
            
            # 去除股票代码后缀（.XSHG/.XSHE）
            stock_code_short = stock_code.split('.')[0]
            
            # 修改涨停日期格式：2025-12-05 → 25/12/05
            limit_up_date_short = pattern_info['limit_up_date'][2:].replace('-', '/')
            
            # 格式化未来收益率（统一格式，确保对齐）
            future_returns_str = []
            for ret in pattern_info.get('future_returns', []):
                if ret is None:
                    future_returns_str.append('  N/A  ')
                else:
                    # 统一格式：使用:+格式化符号，确保符号和数字之间无空格
                    # 格式化后确保总宽度为7字符（符号+5位数字+%）
                    # 例如：+1.13%、-1.13%、+10.13%、-10.13%
                    formatted = f"{ret*100:+.2f}%"  # 自动添加+/-号
                    # 右对齐，确保所有列宽度一致
                    future_returns_str.append(f"{formatted:>7}")
            
            # 按照用户格式排版，在评分前后添加 | 分隔符
            # 代码和名称用-连接
            stock_display = f"{stock_code_short}-{stock_name_formatted}"
            
            # 格式化人气排名
            if popularity_rank is not None:
                popularity_display = f"{popularity_rank:>4}"
            else:
                popularity_display = "  N/A"
            
            print(f"  {idx:>2} {stock_display:<15} {limit_up_date_short:<8}  "
                  f"{pattern_info['surge_pct']*100:>5.2f}% {pattern_info['fall_pct']*100:>5.2f}%  "
                  f"{pattern_info['max_fall_pct']*100:>5.2f}%  {pattern_info['min_volume_ratio']*100:>5.2f}% "
                  f"{pattern_info['max_lower_shadow']*100:>5.2f}%  "
                  f"{pattern_info['monitor_days']:>2} | {score:>5.1f} | {popularity_display} | "
                  f"{future_returns_str[0]} {future_returns_str[1]} {future_returns_str[2]} {future_returns_str[3]} {future_returns_str[4]}")
        
        print("="*145)
        
        # 详细展示N形态股票（用于查看形态识别逻辑）
        if len(n_pattern_stocks) > 0:
            print(f"\n  📋 详细展示N形态选股逻辑（前{min(10, len(n_pattern_stocks))}只）：")
            print("-"*100)
            display_limit_up_details(n_pattern_stocks[:10], end_date)
            print("-"*100)
    else:
        print(f"  ❌ 未找到N形态，结束流程")
    
    return n_pattern_stocks


# ==================== 主函数 ====================

def main():
    """
    主函数：执行N形态选股策略
    """
    print("-"*100)
    print("N形态选股策略（研究版 V2.1）")
    print("基于回测数据优化：收紧缩量条件、限制下影线、优化评分权重")
    print(f"V2.0优化内容：")
    print(f"  1. 缩量条件：从95%收紧至70%")
    print(f"  2. 下影线限制：最大5%，超过则过滤")
    print(f"  3. 评分权重：缩量40%（提高），下影线10%（降低）")
    print(f"  4. 严格过滤：高评分（>8分）需要缩量<60%，监控天数>=3天")
    print(f"  5. 技术面评估：MA趋势、价格位置、成交量分析")
    print(f"V2.1新增内容：")
    print(f"  6. 集成人气排行因子：优先使用人气前1000名作为股票池")
    print(f"  7. 添加人气排名标注：在选股结果中展示人气排名")
    print(f"  8. 容错机制：人气数据不可用时自动降级为全A股筛选")
    print("-"*100)
    
    # 使用测试日期（支持自动模式）
    if TEST_DATE == 'auto':
        # 自动使用当前日期
        test_date = datetime.datetime.now().strftime('%Y-%m-%d')
        print(f"\n📅 自动模式：使用当前日期 {test_date}")
    else:
        # 使用指定的测试日期
        test_date = TEST_DATE
    
    # V2.0 新增：自动调整周六周日的日期为周五
    original_date = test_date
    test_date = adjust_weekend_date(test_date)
    
    if test_date != original_date:
        print(f"    {original_date} 为非交易日（周六/周日），已调整为最近交易日 {test_date}（周五）")
    
    print(f"📅 选股日期: {test_date}（收盘后）\n")
    
    # 第一步：准备股票池（返回股票池和人气排名字典）
    stock_list, popularity_dict = prepare_stock_list(test_date)
    
    # 第二步：查找过去N日的涨停股票
    limit_up_list = find_limit_up_stocks_lookback(stock_list, test_date, LOOKBACK_DAYS)
    
    # 第三步：筛选N形态（传递人气排名字典）
    n_pattern_stocks = find_n_patterns_all(limit_up_list, test_date, MONITOR_DAYS, popularity_dict)
    
    # 总结
    # 计算综合选股率 = N形态 / 涨停板
    if len(limit_up_list) > 0:
        selection_rate = (len(n_pattern_stocks) / len(limit_up_list)) * 100
    else:
        selection_rate = 0
    print(f"选股完成: ")
    print(f"  股票池: {len(stock_list)} 只 涨停板（过去{LOOKBACK_DAYS}天）: {len(limit_up_list)} 只 N形态: {len(n_pattern_stocks)} 只 综合选股率: {selection_rate:.1f}%")
    
    # 展示最终选股列表（显示详细信息）
    if len(n_pattern_stocks) > 0:
        print(f"\n  最终选股列表：")
        print("-" * 100)
        for idx, (stock_code, limit_up_date, score, pattern_info, popularity_rank) in enumerate(n_pattern_stocks, 1):
            stock_name = get_security_info(stock_code).display_name
            # 格式化股票名称：三个字在中间添加空格
            stock_name_formatted = format_stock_name(stock_name)
            stock_code_short = stock_code.split('.')[0]
            
            # 获取选股日的价格数据
            try:
                df_price = get_price(stock_code, start_date=test_date, end_date=test_date,
                                  frequency='daily',
                                  fields=['open', 'close'],
                                  panel=False, fill_paused=False)
                
                if df_price is not None and len(df_price) > 0:
                    open_price = df_price.iloc[0]['open']
                    close_price = df_price.iloc[0]['close']
                    change_pct = (close_price - open_price) / open_price * 100
                else:
                    open_price = 0.0
                    close_price = 0.0
                    change_pct = 0.0
            except Exception as e:
                open_price = 0.0
                close_price = 0.0
                change_pct = 0.0
            
            # 格式化与N形态评分排名列表一致
            stock_display = f"{stock_code_short}-{stock_name_formatted}"
            
            # 格式化人气排名
            if popularity_rank is not None:
                popularity_display = f" #{popularity_rank}"
            else:
                popularity_display = ""
            
            print(f"   {idx:>2} {stock_display:<15} {popularity_display:<6}  开:{open_price:>5.2f}  收:{close_price:>5.2f}  涨幅:{change_pct:>6.2f}%  评分:{score:>5.1f}")
        print("-" * 100)
    
    return n_pattern_stocks


if __name__ == "__main__":
    main()
