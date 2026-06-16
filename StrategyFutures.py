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
        ('stoch_k', 8),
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
        
        self.data_klein = self.datas[0]        
        self.data_gross = self.datas[1]

         # 📌 تعریف اندیکاتورها
        self.ema9_klein = bt.indicators.EMA(self.data_klein, period=self.params.ema_9)
        self.ema20_klein = bt.indicators.EMA(self.data_klein,period=self.params.ema_20)
        self.ema50_klein = bt.indicators.EMA(self.data_klein,period=self.params.ema_50)
        self.ema9_gross = bt.indicators.EMA(self.data_gross, period=self.params.ema_9)
        self.ema20_gross = bt.indicators.EMA(self.data_gross, period=self.params.ema_20)
        self.ema50_gross = bt.indicators.EMA(self.data_gross, period=self.params.ema_50)
        self.ema200_klein = bt.indicators.EMA(self.data_klein,period=self.params.ema_200)
        self.ema200_gross = bt.indicators.EMA(self.data_gross,period=self.params.ema_200)
        self.macd_klein = bt.indicators.MACD(
            period_me1=self.params.macd_fast,
            period_me2=self.params.macd_slow,
            period_signal=self.params.macd_signal
        )
        self.macd_exit = bt.indicators.MACD(
            period_me1=self.params.macd_fast_exit,
            period_me2=self.params.macd_slow_exit,
            period_signal=self.params.macd_signal_exit
        )
        self.rsi_gross = bt.indicators.RSI(self.data_gross.close, period=14)
        self.rsi_klein = bt.indicators.RSI(self.data_klein.close, period=14)
        self.histo = self.macd_klein.macd - self.macd_klein.signal
        self.stoch_klein = bt.indicators.Stochastic(
            self.data_klein,
            period=self.params.stoch_k,
            period_dfast=self.params.stoch_d,
            period_dslow=self.params.stoch_slowing,
            movav=bt.indicators.SMA

        )
        self.stoch_gross = bt.indicators.Stochastic(
            self.data_gross,
            period=self.params.stoch_1h_k,
            period_dfast=self.params.stoch_d,
            period_dslow=self.params.stoch_slowing,
            movav=bt.indicators.SMA

        )
        self.crossover_macd_klein = bt.ind.CrossOver(self.macd_klein.macd, self.macd_klein.signal)
        self.crossover_macd_exit = bt.ind.CrossOver(self.macd_exit.macd, self.macd_exit.signal)
        #Ema Crossovers
        self.crossover_ema920 = bt.ind.CrossOver(self.ema9_klein,self.ema20_klein)
        self.crossover_ema950 = bt.ind.CrossOver(self.ema9_klein,self.ema50_klein)
        self.crossover_ema9200 = bt.ind.CrossOver(self.ema9_klein,self.ema200_klein)
        self.crossover_ema2050 = bt.ind.CrossOver(self.ema20_klein,self.ema50_klein)
        self.crossover_ema20200 = bt.ind.CrossOver(self.ema20_klein,self.ema200_klein)


        self.last_signal_bar = -self.params.delay_bars  # آخرین سیگنال معتبر
        self.telegram = telegram_client  # ارسال پیام به تلگرام
        self.live_data = live_data
        self.Symbol = Symbol
        if live_data:
            self.index_gross = 0
            self.index_klein = -1
        else:
            self.index_gross = -1
            self.index_klein = 0

        self.max_delay = self.get_max_delay(self.data_klein._name,1.3)  # ← خروجی: timedelta(seconds=30)
        self.reason = "empty"


        self.dataclose = self.data_klein.close
        self.datahigh = self.data_klein.high
        self.datalow = self.data_klein.low

        self.order = None 
        self.current_entry_price = float('nan') 


    def notify_order(self, order):
        if order.status in [order.Submitted, order.Accepted]:
            return 

        if order.status in [order.Completed]:
            if order.isbuy():
                self.log(f'BUY EXECUTED, Price: {order.executed.price:.2f}, Cost: {order.executed.value:.2f}, Comm: {order.executed.comm:.2f}')
                self.current_entry_price = order.executed.price
            elif order.issell():
                self.log(f'SELL EXECUTED, Price: {order.executed.price:.2f}, Cost: {order.executed.value:.2f}, Comm: {order.executed.comm:.2f}')
                self.current_entry_price = order.executed.price 

            self.order = None 
        elif order.status in [order.Canceled, order.Margin, order.Rejected]:
            #self.log(f'Order Canceled/Margin/Rejected: {order.status}')
            self.order = None

    def notify_trade(self, trade):
        if not trade.isclosed:
            return
        #self.log(f'OPERATION PROFIT, GROSS {trade.pnl:.2f}, NET {trade.pnlcomm:.2f}')

    def log(self, txt, dt=None):
        dt = dt or self.data_klein.datetime.datetime(0)
        asyncio.create_task(self.telegram.send_telegram_message(f'{dt.isoformat()}, {txt}',self.live_data))
        #print(f'{dt.isoformat()}, {txt}')

   
    def next(self):
        try:
            # Ensure there is data available
            # بررسی حداقل داده‌های موردنیاز برای اندیکاتورها
            if (len(self.data_klein) < self.params.ema_50 or
                # not hasattr(self, 'ema200_gross') or 
                 len(self.data_gross) < self.params.ema_200 or 
                 #not hasattr(self, 'ema200_klein') or 
                 len(self.data_klein) < self.params.ema_200):
                return
            
            current_price = self.data_klein.close[self.index_klein]
            current_datetime = self.data_klein.datetime.datetime(0)
            now= datetime.utcnow();
            if current_datetime.strftime('%Y-%m-%d %H:%M') == '2025-07-18 20:45':
                x=2
            if self.live_data:
                delay = now - current_datetime

                if delay > self.max_delay:
                    return
                else:
                    print(f"run strategy at {current_datetime} for {self.Symbol}/{self.data_klein._name}")

            self.reason =""
            
           
            entry_long_condition = (
                self.has_stoch_bullish_cross()
            )

            entry_short_condition = (
                self.has_stoch_bearish_cross()
            )
            
            # --- Handle Entries ---
            if entry_long_condition:
                self.log(f'BUY CREATE, {self.dataclose[self.index_klein]:.2f}')
                
            elif entry_short_condition:
                self.log(f'SELL CREATE, {self.dataclose[self.index_klein]:.2f}')

           
        except Exception as e:
            print(f"❌ Error in next() method: {e}")


    def has_stoch_bullish_cross(self):
        
        k_prev = self.stoch_klein.percK[self.index_klein-1]
        d_prev = self.stoch_klein.percD[self.index_klein-1]
        k_curr = self.stoch_klein.percK[self.index_klein ]
        d_curr = self.stoch_klein.percD[self.index_klein]

        # کراس رو به بالا: قبلاً K < D بوده، الان K > D شده
        return k_prev < d_prev and k_curr >= d_curr and k_prev <20 and d_prev < 20

        
    def has_stoch_bearish_cross(self):

        k_prev = self.stoch_klein.percK[self.index_klein-1]
        d_prev = self.stoch_klein.percD[self.index_klein-1]
        k_curr = self.stoch_klein.percK[self.index_klein ]
        d_curr = self.stoch_klein.percD[self.index_klein]

            # کراس رو به بالا: قبلاً K < D بوده، الان K > D شده
        return k_prev > d_prev and k_curr <= d_curr and k_prev > 80 and d_prev > 80


    def get_max_delay(self,timeframe_str,multiplier: float = 1.3) -> timedelta:
        tf_map = {'m': 60, 'h': 3600, 'd': 86400}
        unit = timeframe_str[-1]
        value = int(timeframe_str[:-1])
        base_seconds = value * tf_map[unit]
        max_delay_seconds = int(base_seconds * multiplier)
        return timedelta(seconds=max_delay_seconds)
    
