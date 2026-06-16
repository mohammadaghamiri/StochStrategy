import asyncio
import json
import ssl
import websockets


@staticmethod
async def binance_websocket(symbol, timeframe, data_queue):
    # تمیز کردن نام جفت‌ارز
    clean_symbol = (
        symbol.upper()
        .replace("/", "")
        .replace(":USDT", "")
        .replace(":USDC", "")
        .lower()
    )

    # آدرس رسمی بایننس فیوچرز
    url = f"wss://fstream.binance.com/ws/{clean_symbol}@kline_{timeframe}"

    # SSL امن (بدون غیرفعال کردن تأیید گواهی)
    ssl_context = ssl.create_default_context()

    while True:
        print(f"🌐 Connecting to Binance Futures WebSocket: {url}")
        try:
            async with websockets.connect(
                url,
                ping_interval=30,
                ping_timeout=10,
                ssl=ssl_context
            ) as ws:
                print(f"✅ Connected: {clean_symbol} ({timeframe})")

                async for response in ws:
                    try:
                        print(f"RAW: {response[:80]}")  # ← این رو اول از همه بذار

                        data = json.loads(response)

                        if "k" not in data:
                            continue

                        kline = data["k"]
                        print(
                            f"➔ [{clean_symbol} - {timeframe}] "
                            f"Price: {kline['c']} | Closed: {kline['x']}"
                        )

                        if kline["x"]:  # فقط کندل بسته‌شده
                            new_data = [
                                kline["t"],
                                float(kline["o"]),
                                float(kline["h"]),
                                float(kline["l"]),
                                float(kline["c"]),
                                float(kline["v"]),
                            ]
                            await data_queue.put(new_data)
                            print(f"🔹 Candle closed [{clean_symbol}/{timeframe}]: {new_data}")

                    except json.JSONDecodeError as e:
                        print(f"❌ JSON parse error: {e}")
                    except KeyError as e:
                        print(f"❌ Missing key in kline data: {e}")
                    except Exception as e:
                        print(f"❌ Unexpected message error: {e}")

        except websockets.exceptions.ConnectionClosedOK:
            print("⚠️ Connection closed cleanly, reconnecting in 5s...")
            await asyncio.sleep(5)
        except websockets.exceptions.ConnectionClosedError as e:
            print(f"⚠️ Connection closed with error ({e}), reconnecting in 5s...")
            await asyncio.sleep(5)
        except asyncio.CancelledError:
            print("🛑 WebSocket task cancelled.")
            raise  # باید re-raise بشه
        except OSError as e:
            # خطای DNS یا شبکه
            print(f"❌ Network/DNS error: {e}")
            print("💡 Check your internet connection or use a VPN.")
            await asyncio.sleep(10)
        except Exception as e:
            print(f"❌ Unexpected error: {e}, reconnecting in 5s...")
            await asyncio.sleep(5)