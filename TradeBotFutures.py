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

        total   = trades.get('total', {}).get('closed', 0)
        won     = trades.get('won', {}).get('total', 0)
        lost    = trades.get('lost', {}).get('total', 0)
        winrate = (won / total * 100) if total > 0 else 0

        print(f"📊 {symbol} Backtest Results:")
        print(f"   Total Trades : {total}")
        print(f"   ✅ Won       : {won}")
        print(f"   ❌ Lost      : {lost}")
        print(f"   🎯 Win Rate  : {winrate:.1f}%")

        timeout = get_timeout(time)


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
                            df = pd.concat([df, new_row]).tail(500)
                            updated = True

                for task in pending:
                    task.cancel()

                #if not updated:
                #    print(f"🔄 {symbol} waiting for new data...")

                if updated:
                    print(df.tail(5))
                    cerebro = bt.Cerebro()
                    cerebro.addstrategy(MyStrategy, telegram_client=teleg, live_data=True, Symbol=symbol)

                    data_feed = bt.feeds.PandasData(dataname=df)

                    cerebro.adddata(data_feed, name=time)

                    print(f"🚀 Running strategy update for {symbol}/{time} (Cash: {current_cash}) ")
                    cerebro.run()
                    current_cash = cerebro.broker.get_cash()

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

