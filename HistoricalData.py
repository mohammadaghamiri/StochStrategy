import pandas as pd
import ccxt
import aiohttp

# Fetch historical data from Binance REST API
@staticmethod
def fetch_historical_data(symbol, timeframe, limit):
    try:
        exchange = ccxt.binance({
            'options': {'defaultType': 'future'}  # تغییر بازار به فیوچرز 
        })
        ohlcv = exchange.fetch_ohlcv(symbol, timeframe, limit=limit)

        df = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
        df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
        df.set_index('timestamp', inplace=True)
        df = df.iloc[:-1]
        print(f"✅ Fetched {len(df)} historical candles from Binance.")
        return df
    except Exception as e:
        print(f"❌ Error fetching historical data: {e}")
        return pd.DataFrame()

@staticmethod    
async def ensure_data_is_up_to_date(symbol, timeframe, df,limit):
    """ بررسی و اطمینان از به‌روز بودن داده‌ها """
    latest_kline = await fetch_latest_kline(symbol, timeframe)

    if latest_kline:
        latest_timestamp = latest_kline["timestamp"]

        if df.empty or df.index[-1].timestamp() * 1000 < latest_timestamp:
            print("🔄 Data is outdated, fetching new data...")
            df = fetch_historical_data(symbol, timeframe,limit)  # دریافت مجدد داده‌ها
        else:
            print("✅ Data is up to date!")

@staticmethod
async def fetch_latest_kline(symbol, timeframe):
    """ دریافت آخرین کندل از Binance API """
    #url = f"https://fapi.binance.com/futures/data/openInterestHist?symbol={symbol}&period={timeframe}&limit=1"
    url = f"https://fapi.binance.com/fapi/v1/klines?symbol={symbol}&interval={timeframe}&limit=1"
   
    async with aiohttp.ClientSession() as session:
        async with session.get(url) as response:
            data = await response.json()
            if data and len(data) >= 2:
                kline = data[-2]  # کندل بسته‌شده ماقبل آخر
                return {
                    "timestamp": int(kline[0]),
                    "open": float(kline[1]),
                    "high": float(kline[2]),
                    "low": float(kline[3]),
                    "close": float(kline[4]),
                    "volume": float(kline[5])
                }
    return None
