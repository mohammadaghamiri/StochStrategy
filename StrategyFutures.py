import backtrader as bt
import asyncio
from datetime import datetime, timedelta
import pandas as pd
import math # Import math module for math.nan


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

    )


    
    def __init__(self, telegram_client=None, live_data=False,Symbol=''):
        
        self.data = self.datas[0]        

         # 📌 تعریف اندیکاتورها
        self.ema9 = bt.indicators.EMA(self.data, period=self.params.ema_9)
        self.ema20 = bt.indicators.EMA(self.data,period=self.params.ema_20)
        self.ema50 = bt.indicators.EMA(self.data,period=self.params.ema_50)
        self.ema200 = bt.indicators.EMA(self.data,period=self.params.ema_200)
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
    
        self.crossover_macd = bt.ind.CrossOver(self.macd.macd, self.macd.signal)
        self.crossover_macd_exit = bt.ind.CrossOver(self.macd_exit.macd, self.macd_exit.signal)
        #Ema Crossovers
        self.crossover_ema920 = bt.ind.CrossOver(self.ema9,self.ema20)
        self.crossover_ema950 = bt.ind.CrossOver(self.ema9,self.ema50)
        self.crossover_ema9200 = bt.ind.CrossOver(self.ema9,self.ema200)
        self.crossover_ema2050 = bt.ind.CrossOver(self.ema20,self.ema50)
        self.crossover_ema20200 = bt.ind.CrossOver(self.ema20,self.ema200)

        self.Lowest_low = bt.indicators.Lowest(self.data.low, period = 5)
        self.highest_high = bt.indicators.Highest(self.data.high, period = 5)

        self.last_signal_bar = -self.params.delay_bars  # آخرین سیگنال معتبر
        self.telegram = telegram_client  # ارسال پیام به تلگرام
        self.live_data = live_data
        self.Symbol = Symbol
        if live_data:
            self.index = 0
        else:
            self.index = 0

        self.max_delay = self.get_max_delay(self.data._name,1.3)  # ← خروجی: timedelta(seconds=30)
        self.reason = "empty"


        self.dataclose = self.data.close
        self.datahigh = self.data.high
        self.datalow = self.data.low

        self.order = None 
        self.current_entry_price = float('nan') 

    def notify_trade(self, trade):
        if not trade.isclosed:
            return
        #self.log(f'OPERATION PROFIT, GROSS {trade.pnl:.2f}, NET {trade.pnlcomm:.2f}')

    def log(self, txt, dt=None):
        dt = dt or self.data.datetime.datetime(0)
        asyncio.create_task(self.telegram.send_telegram_message(f'{dt.isoformat()}, {txt}',self.live_data))
        #print(f'{dt.isoformat()}, {txt}')

   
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
                self.has_stoch_bullish_cross() and self.data.close[self.index] > self.ema200[self.index] and self.data.close[self.index] > self.ema50[self.index] and self.is_candel_green()
            )

            entry_short_condition = (
                self.has_stoch_bearish_cross() and self.data.close[self.index] < self.ema200[self.index] and self.data.close[self.index] < self.ema50[self.index] and self.is_candel_red()
            )
            
            # --- Handle Entries ---
            if entry_long_condition:
                if self.Symbol == 'BTCUSDT':
                    sl = self.Lowest_low[self.index] -100
                if self.Symbol == 'ETHUSDT':
                    sl = self.Lowest_low[self.index] - 5
                if self.Symbol == 'SOLUSDT':
                    sl = self.Lowest_low[self.index] - 0.1

                size = (10*self.data.close[self.index])/(self.data.close[self.index]-sl)
                self.log(f'{self.Symbol}: LONG,Entry= {self.dataclose[self.index]:.2f}, Size= {size:.2f}, SL= {sl:.2f}')
                
            elif entry_short_condition:
                if self.Symbol == 'BTCUSDT':
                    sl = self.highest_high[self.index] + 100
                if self.Symbol == 'ETHUSDT':
                    sl = self.highest_high[self.index] + 5
                if self.Symbol == 'SOLUSDT':
                    sl = self.highest_high[self.index] + 0.1

                size = (10*self.data.close[self.index])/(sl -self.data.close[self.index])
                self.log(f' {self.Symbol}: SHORT,Entry= {self.dataclose[self.index]:.2f},  Size= {size:.2f}, SL= {sl:.2f}')



           
        except Exception as e:
            print(f"❌ Error in next() method: {e}")

    def is_candel_red(self):
        return self.data.close[self.index] < self.data.open[self.index]
    
    def is_candel_green(self):
        return self.data.close[self.index] > self.data.open[self.index]
    
    def has_stoch_bullish_cross(self):
        
        k_prev = self.stoch.percK[self.index-1]
        d_prev = self.stoch.percD[self.index-1]
        k_curr = self.stoch.percK[self.index ]
        d_curr = self.stoch.percD[self.index]

        # کراس رو به بالا: قبلاً K < D بوده، الان K > D شده
        return k_prev < d_prev and k_curr >= d_curr and k_prev <20 and d_prev < 20

        
    def has_stoch_bearish_cross(self):

        k_prev = self.stoch.percK[self.index-1]
        d_prev = self.stoch.percD[self.index-1]
        k_curr = self.stoch.percK[self.index ]
        d_curr = self.stoch.percD[self.index]

            # کراس رو به بالا: قبلاً K < D بوده، الان K > D شده
        return k_prev > d_prev and k_curr <= d_curr and k_prev > 80 and d_prev > 80


    def get_max_delay(self,timeframe_str,multiplier: float = 1.3) -> timedelta:
        tf_map = {'m': 60, 'h': 3600, 'd': 86400}
        unit = timeframe_str[-1]
        value = int(timeframe_str[:-1])
        base_seconds = value * tf_map[unit]
        max_delay_seconds = int(base_seconds * multiplier)
        return timedelta(seconds=max_delay_seconds)
    
