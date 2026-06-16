import ccxt, asyncio

async def poll_price(symbol):
    exchange = ccxt.binance()
    while True:
        ticker = exchange.fetch_ticker(symbol)
        print(f"Price: {ticker['last']}")
        await asyncio.sleep(60)  # هر دقیقه

asyncio.run(poll_price("BTC/USDT"))