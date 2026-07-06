import backtrader as bt
import asyncio
from datetime import datetime, timedelta
import pandas as pd
import math # Import math module for math.nan
import ccxt


import numpy as np

# Define the trading strategy
class MyStrategy(bt.Strategy):
    params = (
        ('ema_9', 9),
        ('ema_20', 20),
        ('ema_50', 50),
        ('ema_200', 200),
        ('macd_fast', 6),
        ('macd_slow', 19),
        ('macd_signal', 4),
        ('macd_fast_exit', 5),
        ('macd_slow_exit', 13),
        ('macd_signal_exit', 4),
        ('stoch_k', 14),
        ('stoch_d', 3),
        ("stoch_slowing", 3),
        ('stoch_1h_k', 11),
        ('stoch_overbought', 70),
        ('stoch_oversold', 30),
        ('risk_reward', 2.0),  # مقدار ثابت (۲ یا ۳ برابر استاپ)
        ('delay_bars', 1),  # تاخیر برای ورود به معامله
        ('timeframe_seconds', 3600), # پیش فرض 1 ساعت
        ('di_length', 14),      
        ('profit_target_multiple', 1.0),
        ('stop_loss_multiple', 0.5),
        ('box_lookback', 20),
        ('enable_direction', 0), # 0: Both, 1: Long, -1: Short
        ('atr_period', 14),      # دوره استاندارد ATR
        ('atr_multiplier', 1.0), # ضریب فاصله حد ضرر
    )


    
    def __init__(self, telegram_client=None, live_data=False,Symbol='', futures_data=None):
        
        self.data = self.datas[0]        
        self.Symbol = Symbol
        self.futures_data = futures_data

        self.ok = 0
        self.nok = 0
        self.active_trade = None  # {'type': 'long', 'entry': x, 'sl': x, 'tp': x}

         # 📌 تعریف اندیکاتورها
        self.ema9 = bt.indicators.EMA(self.data, period=self.params.ema_9)
        self.ema20 = bt.indicators.EMA(self.data,period=self.params.ema_20)
        self.ema50 = bt.indicators.EMA(self.data,period=self.params.ema_50)
        self.ema200 = bt.indicators.EMA(self.data,period=self.params.ema_200)
        self.sma50 = bt.ind.SMA(self.data, period=50)
        self.macd = bt.indicators.MACD(
            period_me1=self.params.macd_fast,
            period_me2=self.params.macd_slow,
            period_signal=self.params.macd_signal
        )
        self.macd_exit = bt.indicators.MACD(
            period_me1=self.params.macd_fast_exit,
            period_me2=self.params.macd_slow_exit,
            period_signal=self.params.macd_signal_exit
        )
        self.rsi = bt.indicators.RSI(self.data.close, period=14)
        self.histo = self.macd.macd - self.macd.signal

        self.stoch = bt.indicators.Stochastic(
            self.data,
            period=self.params.stoch_k,
            period_dfast=self.params.stoch_d,
            period_dslow=self.params.stoch_slowing,
            movav=bt.indicators.SMA

        )
        self.atr = bt.indicators.ATR(self.data, period=self.p.atr_period)
        self.crossover_macd = bt.ind.CrossOver(self.macd.macd, self.macd.signal)
        self.crossover_macd_exit = bt.ind.CrossOver(self.macd_exit.macd, self.macd_exit.signal)
        #Ema Crossovers
        self.crossover_ema920 = bt.ind.CrossOver(self.ema9,self.ema20)
        self.crossover_ema950 = bt.ind.CrossOver(self.ema9,self.ema50)
        self.crossover_ema9200 = bt.ind.CrossOver(self.ema9,self.ema200)
        self.crossover_ema2050 = bt.ind.CrossOver(self.ema20,self.ema50)
        self.crossover_ema20200 = bt.ind.CrossOver(self.ema20,self.ema200)

        self.Lowest_low = bt.indicators.Lowest(self.data.low, period = 1)
        self.highest_high = bt.indicators.Highest(self.data.high, period = 1)
        self.adx = bt.indicators.ADX(self.data, period=self.params.di_length)
        self.recent_support = min(self.data.low.array[-50:])
        self.recent_resistance = max(self.data.high.array[-50:])
        self.last_signal_bar = -self.params.delay_bars  # آخرین سیگنال معتبر
        self.telegram = telegram_client  # ارسال پیام به تلگرام
        self.live_data = live_data
        if live_data:
            self.index = 0
        else:
            self.index = 0

        self.max_delay = self.get_max_delay(self.data._name,1.3)  # ← خروجی: timedelta(seconds=30)
        self.reason = "empty"


        self.dataclose = self.data.close
        self.datahigh = self.data.high
        self.datalow = self.data.low
        if self.Symbol == 'BTCUSDT':
            self.telorans =  10
        if self.Symbol == 'ETHUSDT':
            self.telorans = 1
        if self.Symbol == 'SOLUSDT':
            self.telorans =  0.01

        

        self.order = None 
        self.current_entry_price = float('nan') 

    def notify_trade(self, trade):
        if not trade.isclosed:
            return
        #self.log(f'OPERATION PROFIT, GROSS {trade.pnl:.2f}, NET {trade.pnlcomm:.2f}')

    def log(self, txt, dt=None):
        dt = dt or self.data.datetime.datetime(0)
        if self.live_data:
            asyncio.create_task(self.telegram.send_telegram_message(f'{dt.isoformat()}, {txt}',self.live_data))
        else:
            print(f'{dt.isoformat()}, {txt}')

   
    def next(self):
        try:
            # Ensure there is data available
            # بررسی حداقل داده‌های موردنیاز برای اندیکاتورها
            if (len(self.data) < self.params.ema_50 or
                 len(self.data) < self.params.ema_200):
                return
            
            current_price = self.data.close[self.index]
            current_datetime = self.data.datetime.datetime(0)
            now= datetime.utcnow();
           
            if self.live_data:
                delay = now - current_datetime

                if delay > self.max_delay:
                    return
                else:
                    print(f"run strategy at {current_datetime} for {self.Symbol}/{self.data._name}")

            self.reason =""
              
            entry_long_condition = (
                self.buy_poolback()
                #self.new_buy() 
            )

            entry_short_condition = (
                self.sell_pullback() 
               #( self.new_sell())
                
            )
            if self.active_trade:
                self.check_trade_result()
                return
            
            # --- Handle Entries ---
            
            if entry_long_condition:            
                sl = self.Lowest_low[self.index]
                close = self.data.close[self.index]
                    
                sl = sl -self.telorans
                tp = close+ 2 * (close - sl)

                self.active_trade = {
                    'type': 'long',
                    'entry': close,
                    'sl': sl,
                    'tp': tp
                }
                size = (9*close)/(close-sl)
                self.log(f'{self.Symbol}: LONG,Entry= {close:.2f}, Size= {size:.2f}, SL= {sl:.2f}, TP= {tp:.2f}')
                
            elif entry_short_condition:

                sl =self.highest_high[self.index]
                close = self.data.close[self.index]

                sl = sl + self.telorans
                tp = close - 2 * (sl - close)
                self.active_trade = {
                    'type': 'short',
                    'entry': close,
                    'sl': sl,
                    'tp': tp
                }

                size = (10*close)/(sl -close)
                self.log(f' {self.Symbol}: SHORT,Entry= {close:.2f},  Size= {size:.2f}, SL= {sl:.2f}, TP= {tp:.2f}')



           
        except Exception as e:
            print(f"❌ Error in next() method: {e}")

    def is_candel_red(self,i):
        return self.data.close[i] < self.data.open[i]
    
    def is_candel_green(self,i):
        return self.data.close[i] > self.data.open[i]

    def is_stable_uptrend(self): 
        return(
            self.ema9[self.index-1] > self.ema20[self.index-1] and
            self.ema9[self.index-2] > self.ema20[self.index-2] and
            self.ema9[self.index-3] > self.ema20[self.index-3] and
            self.ema9[self.index-4] > self.ema20[self.index-4] and
            self.ema9[self.index-5] > self.ema20[self.index-5] and
            self.ema9[self.index-6] > self.ema20[self.index-6] and
            self.ema9[self.index-7] > self.ema20[self.index-7]
        )
    def is_before_Cross_up(self):
        return (self.crossover_ema920[self.index-1] >0 
                or self.crossover_ema920[self.index-2] >0
                or self.crossover_ema920[self.index-3] >0
                or self.crossover_ema920[self.index-4] >0
                or self.crossover_ema920[self.index-5] >0
                #or self.crossover_ema920[self.index-6] >0
                #or self.crossover_ema920[self.index-7] >0
        )
    
    def buy_poolback(self):
        return  (
                self.crossover_ema920[self.index-1] >0 
                 and self.data.close[self.index] > self.sma50[self.index] 
                 and self.is_candel_red(self.index)
               
        )

    def sell_pullback(self):
        return (
                self.crossover_ema920[self.index-1] <0 
                 and self.data.close[self.index] < self.sma50[self.index] 
                 and self.is_candel_green(self.index)
        )

    def new_buy(self):
        return(
                self.is_stable_uptrend() and
                self.ema20[self.index] > self.ema50[self.index] and
                self.ema50[self.index-1] < self.ema50[self.index] and
                self.ema50[self.index] >self.sma50[self.index] and

                self.is_candel_green(self.index) and
                self.data.open[self.index] > self.ema20[self.index] and

                self.is_candel_red(self.index-1) and
                self.data.low[self.index-1] <= self.ema20[self.index-1] + self.telorans  and

                self.is_candel_red(self.index-2) and
                self.data.close[self.index-2] > self.ema20[self.index] 

                
            )

    def new_sell(self) :
        return(
                self.ema20[self.index] < self.ema50[self.index] and
                self.ema50[self.index-1] > self.ema50[self.index] and
                self.ema50[self.index] < self.sma50[self.index] and

                self.is_candel_red(self.index) and
                self.data.open[self.index] < self.ema20[self.index] and

                self.is_candel_green(self.index-1) and
                self.data.high[self.index-1] >= self.ema20[self.index-1] - self.telorans and

                self.is_candel_green(self.index-2) and
                self.data.close[self.index-2] < self.ema20[self.index] 
            )


    def get_max_delay(self,timeframe_str,multiplier: float = 1.3) -> timedelta:
        tf_map = {'m': 60, 'h': 3600, 'd': 86400}
        unit = timeframe_str[-1]
        value = int(timeframe_str[:-1])
        base_seconds = value * tf_map[unit]
        max_delay_seconds = int(base_seconds * multiplier)
        return timedelta(seconds=max_delay_seconds)
    
    def check_trade_result(self):
        if not self.active_trade:
            return

        high = self.data.high[self.index-1]
        low = self.data.low[self.index-1]
        trade = self.active_trade

        if trade['type'] == 'long':
            if low <= trade['sl']:
                self.nok += 1
                self.log(f'❌ LONG NOK | Total: OK={self.ok} NOK={self.nok}')
                self.active_trade = None
            elif high >= trade['tp']:
                self.ok += 1
                self.log(f'✅ LONG OK  | Total: OK={self.ok} NOK={self.nok}')
                self.active_trade = None

        elif trade['type'] == 'short':
            if high >= trade['sl']:
                self.nok += 1
                self.log(f'❌ SHORT NOK | Total: OK={self.ok} NOK={self.nok}')
                self.active_trade = None
            elif low <= trade['tp']:
                self.ok += 1
                self.log(f'✅ SHORT OK  | Total: OK={self.ok} NOK={self.nok}')
                self.active_trade = None

    def stop(self):
        total = self.ok + self.nok
        winrate = (self.ok / total * 100) if total > 0 else 0
        print(f"\n📊 {self.Symbol} Results:")
        print(f"   ✅ OK      : {self.ok}")
        print(f"   ❌ NOK     : {self.nok}")
        print(f"   📈 WinRate : {winrate:.1f}%")
