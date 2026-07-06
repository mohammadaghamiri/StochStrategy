import asyncio
from TradeBotFutures import run_strategy_for_symbol  # تابعی که از کد فعلیت استخراج می‌کنیم
from TradeBotFutures import run_old_period_backtest
import os



#symbols = ['BTCUSDT','ETHUSDT','SOLUSDT']
symbols = ['BNBUSDT']
timeFrame =['15m']

async def main():
    tasks = []
    tasks.append(asyncio.create_task(run_strategy_for_symbol('BTCUSDT','1h')))
    tasks.append(asyncio.create_task(run_strategy_for_symbol('ETHUSDT','1h')))
    tasks.append(asyncio.create_task(run_strategy_for_symbol('SOLUSDT','1h')))
    # تست روی دوره قدیمی (یک‌بار، قبل از شروع live)
    years_ago = 5  # تعداد سال‌هایی که می‌خوایم به عقب برگردیم
    #tasks.append(asyncio.create_task(run_old_period_backtest('BTCUSDT', '1h',years_ago)))
    #tasks.append(asyncio.create_task(run_old_period_backtest('ETHUSDT', '1h',years_ago)))
    #tasks.append(asyncio.create_task(run_old_period_backtest('SOLUSDT', '1h',years_ago)))
    

   # for symbol in symbols:
    #    for timeframe in timeFrame:
     #       tasks.append(asyncio.create_task(run_strategy_for_symbol(symbol,timeframe)))
    await asyncio.gather(*tasks)

if __name__ == "__main__":
    if os.getenv("RUN_BOT", "true").lower() == "true":
        asyncio.run(main())
    else:
        print("Bot is disabled by environment variable.")

