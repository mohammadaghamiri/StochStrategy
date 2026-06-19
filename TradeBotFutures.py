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


async def run_strategy_for_symbol(symbol,time_klein,time_gross):
    try:
        teleg = Telegram()
        await teleg.send_telegram_message(f"🚀 Bot started for {symbol}",live_data=True)

        symbol_ccxt = symbol.replace("USDC", "/USDC:USDC").replace("USDT", "/USDT:USDT")

        data_queue = asyncio.Queue()
        data_queue_1h = asyncio.Queue()

        df = HistoricalData.fetch_historical_data(symbol, time_klein, 1500)
        df_gross = HistoricalData.fetch_historical_data(symbol, time_gross, 500)

        if df.empty or df_gross.empty:
            print(f"❌ No historical data for {symbol}")
            return

        await HistoricalData.ensure_data_is_up_to_date(symbol_ccxt, time_klein, df)
        await HistoricalData.ensure_data_is_up_to_date(symbol_ccxt, time_gross, df_gross)

        # WebSocket tasks
        asyncio.create_task(webSocket.binance_websocket(symbol.lower(), time_klein, data_queue))
        asyncio.create_task(webSocket.binance_websocket(symbol.lower(), time_gross, data_queue_1h))

        # Initial run
        cerebro = bt.Cerebro()
        cerebro.addstrategy(MyStrategy, telegram_client=teleg, live_data=False,Symbol=symbol)

        data_feed = bt.feeds.PandasData(dataname=df)
        data_feed_1h = bt.feeds.PandasData(dataname=df_gross)

        cerebro.adddata(data_feed, name=time_klein)
        cerebro.adddata(data_feed_1h, name=time_gross)
        cerebro.broker.set_cash(100.0)
        cerebro.broker.setcommission(commission=0.001)
        
        print(f"🚀 Running initial backtest for {symbol}...")
        cerebro.run()
        current_cash = cerebro.broker.get_cash()

        timeout_klein = get_timeout(time_klein)
        timeout_gross = get_timeout(time_gross)


        while True:
            try:
                updated = False
                task1 = asyncio.create_task(data_queue.get())
                task2 = asyncio.create_task(data_queue_1h.get())
                done, pending = await asyncio.wait(
                    [task1, task2],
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
                            df = pd.concat([df, new_row]).tail(400)
                            updated = True
                        elif task == task2:
                            new_row_1h = pd.DataFrame([new_data], columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
                            new_row_1h['timestamp'] = pd.to_datetime(new_row_1h['timestamp'], unit='ms')
                            new_row_1h.set_index('timestamp', inplace=True)
                            df_gross = pd.concat([df_gross, new_row_1h]).tail(400)
                            updated = True

                for task in pending:
                    task.cancel()

                #if not updated:
                #    print(f"🔄 {symbol} waiting for new data...")

                if updated:
                    print(df.tail(5))
                    print(df_gross.tail(5))
                    cerebro = bt.Cerebro()
                    cerebro.addstrategy(MyStrategy, telegram_client=teleg, live_data=True, Symbol=symbol)

                    data_feed = bt.feeds.PandasData(dataname=df)
                    data_feed_1h = bt.feeds.PandasData(dataname=df_gross)

                    cerebro.adddata(data_feed, name=time_klein)
                    cerebro.adddata(data_feed_1h, name=time_gross)
                    cerebro.broker.set_cash(current_cash)
                    cerebro.broker.setcommission(commission=0.001)

                    print(f"🚀 Running strategy update for {symbol}/{time_klein} (Cash: {current_cash}) ")
                    cerebro.run()
                    current_cash = cerebro.broker.get_cash()

            except Exception as e:
                print(f"❌ Error in main loop for {symbol}: {e}")

    except Exception as e:
        print(f"❌ Critical error: {e}")          


def get_timeout(timeframe_str):
    tf_map = {'m': 60, 'h': 3600, 'd': 86400}
    unit = timeframe_str[-1]
    count = int(timeframe_str[:-1])
    return count * tf_map[unit] + 60  # یک دقیقه بافر

