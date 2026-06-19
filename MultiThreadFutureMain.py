import asyncio
from TradeBotFutures import run_strategy_for_symbol  # تابعی که از کد فعلیت استخراج می‌کنیم
import os



symbols = ['BTCUSDT']
timeFrame =[['15m','1h']]

async def main():
    tasks = []
    for symbol in symbols:
        for timeframe in timeFrame:
            tasks.append(asyncio.create_task(run_strategy_for_symbol(symbol,timeframe[0],timeframe[1])))
    await asyncio.gather(*tasks)

if __name__ == "__main__":
    if os.getenv("RUN_BOT", "true").lower() == "true":
        asyncio.run(main())
    else:
        print("Bot is disabled by environment variable.")

