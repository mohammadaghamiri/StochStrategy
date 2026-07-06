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
        await teleg.send_telegram_message(f"🚀 Bot started for {symbol}",live_data=False)

        symbol_ccxt = symbol.replace("USDC", "/USDC:USDC").replace("USDT", "/USDT:USDT")

        data_queue = asyncio.Queue()

        df = HistoricalData.fetch_historical_data(symbol, time, 8760)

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
        first = True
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
                    if first:
                        #df = df.iloc[:-1]
                        futures_data = HistoricalData.fetch_historical_data(symbol, time, 2,is_live=True)
                    else:
                        futures_data = HistoricalData.fetch_historical_data(symbol, time, 2,is_live=True)
                    first = False
                    df = pd.concat([df, futures_data]).tail(500)

                    cerebro.addstrategy(MyStrategy, telegram_client=teleg, live_data=True, Symbol=symbol,futures_data=futures_data)
                    data_feed = bt.feeds.PandasData(dataname=df)

                    cerebro.adddata(data_feed, name=time)
                    print(df.tail(5))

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
