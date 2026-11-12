from Telegram import Telegram
from StrategyFutures import MyStrategy
import HistoricalData
import WebSocket as webSocket
import asyncio
import backtrader as bt
from datetime import datetime
import pandas as pd
import ccxt
import nest_asyncio 


async def run_strategy_for_symbol(symbol,time):
    try:
        teleg = Telegram()
        await teleg.send_telegram_message(f"🚀 Bot started for {symbol}",live_data=True)

        symbol_ccxt = symbol.replace("USDC", "/USDC:USDC").replace("USDT", "/USDT:USDT")

        data_queue = asyncio.Queue()
       # data_queue_gross = asyncio.Queue()
        df = HistoricalData.fetch_historical_data(symbol, time, 8760)
        #df_gross = HistoricalData.fetch_historical_data(symbol, time_gross, 500)

        if df.empty:
            print(f"❌ No historical data for {symbol}")
            return

        df = await HistoricalData.ensure_data_is_up_to_date(symbol_ccxt, time, df)

        # WebSocket tasks
        asyncio.create_task(webSocket.binance_websocket(symbol.lower(), time, data_queue))

        # Initial run
        cerebro = bt.Cerebro()
        cerebro.addstrategy(MyStrategy, telegram_client=teleg, live_data=False,Symbol=symbol)

        data_feed = bt.feeds.PandasData(dataname=df)

        cerebro.adddata(data_feed, name=time)
        cerebro.addanalyzer(bt.analyzers.TradeAnalyzer, _name='trades')

        
        print(f"🚀 Running initial backtest for {symbol}...")
      
        results = cerebro.run()

        # آمار بگیر:
        strat = results[0]
        trades = strat.analyzers.trades.get_analysis()

        timeout = get_timeout(time)
        period = 0
        print(df.tail(5))


        while True:
            try:
                
                updated = False
                task1 = asyncio.create_task(data_queue.get())
                done, pending = await asyncio.wait(
                    [task1],
                    return_when=asyncio.FIRST_COMPLETED,
                    timeout=60
                )

                for task in done:
                    new_data = task.result()
                    if new_data:
                        # تشخیص داده بر اساس task
                        if task == task1:
                            new_row = pd.DataFrame([new_data], columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
                            new_row['timestamp'] = pd.to_datetime(new_row['timestamp'], unit='ms')
                            new_row.set_index('timestamp', inplace=True)
                            #df = pd.concat([df, new_row]).tail(500)
                            updated = True

                for task in pending:
                    task.cancel()

                #if not updated:
                #    print(f"🔄 {symbol} waiting for new data...")

                if updated:
                    cerebro = bt.Cerebro()
                    await asyncio.sleep(5) 
                    futures_data = HistoricalData.fetch_historical_data(symbol, time, 2,is_live=True)
                    
                    df = pd.concat([df, futures_data])
                    df = df[~df.index.duplicated(keep='last')].sort_index().tail(1500)

                    cerebro.addstrategy(MyStrategy, telegram_client=teleg, live_data=True, Symbol=symbol,futures_data=futures_data)
                    data_feed = bt.feeds.PandasData(dataname=df)

                    cerebro.adddata(data_feed, name=time)
                    period += 1
                    if period % 8 == 0:
                        await teleg.send_telegram_message(f'{symbol}/ {df.index[-8:].tolist()}', live_data=True)
                        period=0
                    else:
                        print(f'{symbol}/ {df.tail(4)}')

                    cerebro.run()

            except Exception as e:
                print(f"❌ Error in main loop for {symbol}: {e}")

    except Exception as e:
        import traceback
        print(f"❌ Critical error: {e}")
        print(traceback.format_exc())   


def get_timeout(timeframe_str):
    tf_map = {'m': 60, 'h': 3600, 'd': 86400}
    unit = timeframe_str[-1]
    count = int(timeframe_str[:-1])
    return count * tf_map[unit] + 60  # یک دقیقه بافر

async def run_old_period_backtest(symbol, timeframe, years_ago,total_candles=8760, old_period_candles=8760):
    """
    تست استراتژی روی دوره قدیمی‌تر که قبلاً ندیدیش
    total_candles: کل کندل‌هایی که می‌گیره (مثلاً 17520 = 2 سال)
    old_period_candles: چند تا از اول، به عنوان دوره قدیمی جدا میشه (مثلاً 8760 = 1 سال)
    """
    try:

        print(f"\n{'='*50}")
        print(f"🔍 Old Period Backtest for {symbol}")
        print(f"{'='*50}\n")

        df = HistoricalData.fetch_historical_data(symbol, timeframe, total_candles* years_ago)
        if df.empty:
            print(f"❌ No historical data for {symbol}")
            return

        old_df = df.iloc[:old_period_candles].copy()
        print(f"📅 Old period range: {old_df.index[0]} → {old_df.index[-1]}")
        print(f"📊 Old period candles: {len(old_df)}\n")

        cerebro = bt.Cerebro()
        cerebro.addstrategy(MyStrategy, telegram_client=None, live_data=False, Symbol=symbol)


        data_feed = bt.feeds.PandasData(dataname=old_df)
        cerebro.adddata(data_feed, name=timeframe)
        cerebro.run()

    except Exception as e:
        import traceback
        print(f"❌ Critical error: {e}")
        print(traceback.format_exc()) 

def tf_to_seconds(tf_str: str) -> int:
    tf_map = {'m': 60, 'h': 3600, 'd': 86400}
    unit = tf_str[-1]
    value = int(tf_str[:-1])
    return value * tf_map[unit]


async def run_old_period_backtest_Multi(symbol, timeframe, timeframe_gross, years_ago,
                                    total_candles=8760, old_period_candles=8760,
                                    warmup_bars=250):
    """
    تست استراتژی روی دوره قدیمی‌تر - نسخه با sync درست بین دو تایم‌فریم
    warmup_bars: تعداد کندل اضافه‌ی لازم قبل از start_date برای معتبر شدن اندیکاتورهایی
                 مثل EMA200/SMA200 (روی هر دو تایم‌فریم)
    """
    try:
        print(f"\n{'='*50}")
        print(f"🔍 Old Period Backtest for {symbol}")
        print(f"{'='*50}\n")

        main_tf_sec = tf_to_seconds(timeframe)
        gross_tf_sec = tf_to_seconds(timeframe_gross)
        ratio = gross_tf_sec / main_tf_sec  # هر کندل گراس معادل چند کندل مین‌ه

        # کندل‌های مین‌ (پایین) لازم: دوره‌ی تست + warmup
        main_candles_needed = old_period_candles + warmup_bars
        # کندل‌های گراس لازم: همون بازه‌ی زمانی رو پوشش بده + warmup خودش، با کمی حاشیه‌ی اطمینان
        gross_candles_needed = int((main_candles_needed / ratio) + warmup_bars) + 50

        fetch_buffer = 20  # حاشیه اطمینان برای off-by-one و کندل‌های ناقص

        df = HistoricalData.fetch_historical_data(symbol, timeframe, max(total_candles * years_ago, main_candles_needed+ fetch_buffer))
        df_gross = HistoricalData.fetch_historical_data(symbol, timeframe_gross, max(total_candles * years_ago, gross_candles_needed+ fetch_buffer))
        #print(df.index[:5])       # چند ردیف اول 15m
        #print(df_gross.index[:5]) # چند ردیف اول 1h

        #print(f'{symbol}/ {df.tail(5)}')
        #print(f'{symbol}/ {df_gross.tail(5)}')
        if df.empty or df_gross.empty:
            print(f"❌ No historical data for {symbol}")
            return

        if len(df) < main_candles_needed:
            print(f"⚠️ Not enough {timeframe} candles: need {main_candles_needed}, got {len(df)}")
            return

        # --- دوره‌ی تست واقعی (بعد از warm-up) ---
        warmup_df = df.iloc[:warmup_bars].copy()
        old_df = df.iloc[warmup_bars: warmup_bars + old_period_candles].copy()

        start_date = old_df.index[0]
        end_date = old_df.index[-1]
        warmup_start_date = warmup_df.index[0] if not warmup_df.empty else start_date

        # --- دیتای گراس: از warmup_start_date تا end_date ---
        old_df_gross = df_gross[(df_gross.index >= warmup_start_date) & (df_gross.index <= end_date)].copy()

        if old_df_gross.empty:
            print(f"❌ No overlapping {timeframe_gross} data for {symbol} in range {warmup_start_date} → {end_date}")
            return

        # چک اینکه گراس واقعاً قبل از start_date داده‌ی کافی برای warm-up داره
        gross_bars_before_start = len(old_df_gross[old_df_gross.index < start_date])
        if gross_bars_before_start < 200:
            print(f"⚠️ Warning: only {gross_bars_before_start} {timeframe_gross} candles before test start "
                  f"(need ~200 for SMA200_gross to be valid) — early signals may be unreliable")

        print(f"📅 Test period:        {start_date} → {end_date}  ({len(old_df)} candles, {timeframe})")
        print(f"📅 Gross feed range:   {old_df_gross.index[0]} → {old_df_gross.index[-1]}  ({len(old_df_gross)} candles, {timeframe_gross})")
        print(f"📊 Warm-up bars used:  {warmup_bars} ({timeframe}) / {gross_bars_before_start} ({timeframe_gross})\n")

        # --- Cerebro ---
        cerebro = bt.Cerebro()
        cerebro.addstrategy(MyStrategy, telegram_client=None, live_data=False, Symbol=symbol)

        # فید مین‌ باید شامل warmup + دوره‌ی تست باشه تا اندیکاتورهاش سر دوره‌ی تست معتبر باشن
        full_main_df = df.iloc[:warmup_bars + old_period_candles].copy()

        data_feed = bt.feeds.PandasData(dataname=full_main_df)
        data_feed_gross = bt.feeds.PandasData(dataname=old_df_gross)
        cerebro.adddata(data_feed, name=timeframe)
        cerebro.adddata(data_feed_gross, name=timeframe_gross)
        cerebro.run()

    except Exception as e:
        import traceback
        print(f"❌ Critical error: {e}")
        print(traceback.format_exc())  
