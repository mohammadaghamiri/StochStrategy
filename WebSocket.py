import websockets
import json
import asyncio
from datetime import datetime, timedelta



# WebSocket for new data
@staticmethod
async def binance_websocket(symbol, timeframe, data_queue):
    #url = f"wss://fstream.binance.com/stream?streams={symbol.lower()}@kline_{timeframe}"
    url = f"wss://stream.binance.com:9443/ws/{symbol.lower()}@kline_{timeframe}"

    
    while True:  # Loop برای Reconnect در صورت قطع شدن
        print(f"🌐 Connecting to Binance WebSocket: {url}")

        try:
            async with websockets.connect(url, ping_interval=60,ping_timeout=20) as ws:
                print("✅ WebSocket connected!")

                while True:
                    try:
                        response = await asyncio.wait_for(ws.recv(), timeout=60)  # 10 ثانیه Timeout
                        data = json.loads(response)

                        if 'k' in data:
                            kline = data['k']
                            #print(f"➔ Live Price for {symbol}: {kline['c']}")
                            if kline['x']:  # کندل بسته شده
                                new_data = [
                                    kline['t'], float(kline['o']), float(kline['h']), float(kline['l']), float(kline['c']), float(kline['v'])
                                ]
                                await data_queue.put(new_data)
                                print(f"🔹 WebSocket {symbol}/{timeframe} received: {new_data}")  # بررسی دریافت داده

                                #print(f"📈 Kline closed: {kline['c']} at {datetime.fromtimestamp(kline['t'] / 1000)}")

                    except asyncio.TimeoutError:
                        print("⚠️ No data received, sending ping...")
                        await ws.ping()  # ارسال پینگ برای جلوگیری از قطع شدن
                    except (asyncio.CancelledError, websockets.exceptions.ConnectionClosed):
                        print("❌ WebSocket connection closed, reconnecting...")
                        break  # خروج از حلقه داخلی، تلاش مجدد برای اتصال
                    except Exception as e:
                        print(f"❌ Unexpected error in WebSocket: {e}")
                        break  # هر خطای غیرمنتظره باعث تلاش مجدد می‌شود

        except Exception as e:
            print(f"❌ WebSocket error: {e}, reconnecting in 5s...")
            await asyncio.sleep(5)  # صبر برای Reconnect
