from Telegram import Telegram
from StrategyFutures import MyStrategy
import HistoricalData
import WebSocket as webSocket
import asyncio
import backtrader as bt
import pandas as pd

COLUMNS = ['timestamp', 'open', 'high', 'low', 'close', 'volume']


def make_row(new_data):
    row = pd.DataFrame([new_data], columns=COLUMNS)
    row['timestamp'] = pd.to_datetime(row['timestamp'], unit='ms')
    row.set_index('timestamp', inplace=True)
    return row


def run_cerebro(df, df_gross, time_klein, time_gross, teleg, symbol, live, cash):
    cerebro = bt.Cerebro()
    cerebro.addstrategy(MyStrategy, telegram_client=teleg, live_data=live, Symbol=symbol)
    cerebro.adddata(bt.feeds.PandasData(dataname=df.copy()), name=time_klein)
    cerebro.adddata(bt.feeds.PandasData(dataname=df_gross.copy()), name=time_gross)
    cerebro.broker.set_cash(cash)
    cerebro.broker.setcommission(commission=0.001)
    cerebro.run()
    return cerebro.broker.get_value()


async def queue_listener(queue, df_ref, label, symbol, ready_event, update_callback):
    """هر بار که کندل بسته شد، callback رو صدا میزنه"""
    while True:
        try:
            new_data = await queue.get()
            row = make_row(new_data)
            df_ref.append(row)  # ← فقط اضافه میکنه، callback آپدیت میده
            print(f"📥 New candle [{symbol} - {label}]: close={new_data[4]}")
            await update_callback(label, row)
            queue.task_done()
        except Exception as e:
            print(f"❌ queue_listener error [{label}]: {e}")


async def run_strategy_for_symbol(symbol, time_klein, time_gross):
    teleg = Telegram()
    symbol_ccxt = symbol

    # --- دیتای تاریخی ---
    df = HistoricalData.fetch_historical_data(symbol, time_klein, 1500)
    df_gross = HistoricalData.fetch_historical_data(symbol, time_gross, 500)

    if df.empty or df_gross.empty:
        print(f"❌ No historical data for {symbol}")
        return

    await HistoricalData.ensure_data_is_up_to_date(symbol_ccxt, time_klein, df, 1500)
    await HistoricalData.ensure_data_is_up_to_date(symbol_ccxt, time_gross, df_gross, 500)

    print(df.tail(3))
    print(df_gross.tail(3))

    # --- backtest اولیه ---
    print(f"🚀 Running initial backtest for {symbol}...")
    current_cash = run_cerebro(df, df_gross, time_klein, time_gross, teleg, symbol, False, 1_000_000_000)
    print(f"💰 Cash after backtest: {current_cash}")

    # --- queue ها ---
    data_queue = asyncio.Queue()
    data_queue_1h = asyncio.Queue()

    # --- WebSocket tasks ---
    asyncio.create_task(webSocket.binance_websocket(symbol.lower(), time_klein, data_queue))
    asyncio.create_task(webSocket.binance_websocket(symbol.lower(), time_gross, data_queue_1h))

    # --- state مشترک ---
    state = {"df": df, "df_gross": df_gross, "cash": current_cash}
    lock = asyncio.Lock()

    async def on_new_candle(label, row):
        async with lock:
            if label == time_klein:
                state["df"] = pd.concat([state["df"], row]).tail(400)
            else:
                state["df_gross"] = pd.concat([state["df_gross"], row]).tail(400)

            print(f"🚀 Running live strategy [{symbol} - {label}]...")
            state["cash"] = run_cerebro(
                state["df"], state["df_gross"],
                time_klein, time_gross,
                teleg, symbol, True, state["cash"]
            )

    # --- listener ها ---
    await asyncio.gather(
        queue_listener(data_queue, [], time_klein, symbol, None, on_new_candle),
        queue_listener(data_queue_1h, [], time_gross, symbol, None, on_new_candle),
    )


def get_timeout(timeframe_str):
    tf_map = {'m': 60, 'h': 3600, 'd': 86400}
    unit = timeframe_str[-1]
    count = int(timeframe_str[:-1])
    return count * tf_map[unit] + 60