import asyncio
from TradeBotFutures import run_strategy_for_symbol  # تابعی که از کد فعلیت استخراج می‌کنیم
import os



#symbols = ['BTCUSDT','ETHUSDT','SOLUSDT']
symbols = ['BNBUSDT']
timeFrame =['15m']

async def main():
    tasks = []
    tasks.append(asyncio.create_task(run_strategy_for_symbol('BTCUSDT','1h')))
    tasks.append(asyncio.create_task(run_strategy_for_symbol('ETHUSDT','15m')))
    tasks.append(asyncio.create_task(run_strategy_for_symbol('SOLUSDT','15m')))

   # for symbol in symbols:
    #    for timeframe in timeFrame:
     #       tasks.append(asyncio.create_task(run_strategy_for_symbol(symbol,timeframe)))
    await asyncio.gather(*tasks)

if __name__ == "__main__":
    if os.getenv("RUN_BOT", "true").lower() == "true":
        asyncio.run(main())
    else:
        print("Bot is disabled by environment variable.")

