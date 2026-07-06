import pandas as pd
import ccxt
import aiohttp

    
@staticmethod
def fetch_historical_data(symbol, timeframe, limit=1500, is_live=False):
    try:
        exchange = ccxt.binance({
            'options': {'defaultType': 'future'}
        })
        all_ohlcv = []
        remaining = limit
        since = None
        tf_ms = _timeframe_to_ms(timeframe)
        
        while remaining > 0:
            batch = min(remaining, 1000)
            ohlcv = exchange.fetch_ohlcv(
                symbol,
                timeframe,
                limit=batch,
                since=since
            )
            if not ohlcv:
                break
            all_ohlcv = ohlcv + all_ohlcv
            remaining -= len(ohlcv)
            since = ohlcv[0][0] - (batch * tf_ms)
        
        df = pd.DataFrame(
            all_ohlcv,
            columns=['timestamp', 'open', 'high', 'low', 'close', 'volume']
        )
        df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
        df.set_index('timestamp', inplace=True)
        df = df[~df.index.duplicated(keep='last')]
        
        # ✓ فقط اگه not live، incomplete کندل رو حذف کن
            # آخرین کندل = incomplete
        df = df.iloc[:-1]
        # Live: همه رو نگه دار!
        
        print(f"✅ Fetched {len(df)} candles.")
        return df
        
    except Exception as e:
        print(f"❌ Error fetching historical data: {e}")
        return pd.DataFrame()
@staticmethod
async def fetch_latest_kline(symbol, timeframe):
    url = f"https://fapi.binance.com/futures/data/openInterestHist?symbol={symbol}&period={timeframe}&limit=1"
    #url = f"https://fapi.binance.com/fapi/v1/klines?symbol={symbol}&interval={timeframe}&limit=1"

    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url) as response:
                data = await response.json()
                if data:
                    kline = data[0]
                    return {
                        "timestamp": int(kline[0]),
                        "open":      float(kline[1]),
                        "high":      float(kline[2]),
                        "low":       float(kline[3]),
                        "close":     float(kline[4]),
                        "volume":    float(kline[5])
                    }
    except Exception as e:
        print(f"❌ Error fetching latest kline: {e}")
    return None

@staticmethod
async def ensure_data_is_up_to_date(symbol, timeframe, df):
    latest_kline = await fetch_latest_kline(symbol, timeframe)
    if latest_kline:
        latest_timestamp = latest_kline["timestamp"]
        if df.empty or df.index[-1].timestamp() * 1000 < latest_timestamp:
            print("🔄 Data is outdated, fetching new data...")
            df = fetch_historical_data(symbol, timeframe)
        else:
            print("✅ Data is up to date!")
    return df

@staticmethod
def _timeframe_to_ms(timeframe):
    mapping = {
        '1m':  60_000,
        '5m':  300_000,
        '15m': 900_000,
        '1h':  3_600_000,
        '4h':  14_400_000,
        '1d':  86_400_000
    }
    return mapping.get(timeframe, 3_600_000)

@staticmethod
def fetch_futures_current_candle( symbol, timeframe):
    """آخرین کندل futures رو بگیر"""
    exchange = ccxt.binance({'options': {'defaultType': 'future'}})
    
    ohlcv = exchange.fetch_ohlcv(symbol, timeframe, limit=1)
    # ohlcv: [timestamp, open, high, low, close, volume]
    
    return {
        'open': ohlcv[0][1],
        'high': ohlcv[0][2],
        'low': ohlcv[0][3],
        'close': ohlcv[0][4]
    }