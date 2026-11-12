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
        ('di_length', 20),      
        ('profit_target_multiple', 1.0),
        ('stop_loss_multiple', 0.5),
        ('box_lookback', 20),
        ('enable_direction', 0), # 0: Both, 1: Long, -1: Short
        ('atr_period', 20),      # دوره استاندارد ATR
        ('atr_multiplier', 3.5), #3.5# ضریب فاصله حد ضرر
        ('rsi_period', 14),        # دوره RSI
        ('zz_deviation', 5.0),
        ('zz_depth', 12),
        ('sl_buffer', 0.75),        # فاصله از EMA برای حد ضرر
        ('sl_max_atr', 4.0),       # حداکثر فاصله حد ضرر بر حسب ATR
    )


    
    def __init__(self, telegram_client=None, live_data=False,Symbol='', futures_data=None):
        
        self.data = self.datas[0]   
        #self.data_gross = self.datas[1]  # داده‌های اصلی (برای محاسبه سود و زیان)     
        self.Symbol = Symbol
        self.futures_data = futures_data

        self.ok = 0
        self.nok = 0
        self.be = 0
        self.semok = 0
        self.semnok = 0
        self.active_trade = None  # {'type': 'long', 'entry': x, 'sl': x, 'tp': x}

         # 📌 تعریف اندیکاتورها
        self.ema9 = bt.indicators.EMA(self.data, period=self.params.ema_9)
        self.ema20 = bt.indicators.EMA(self.data,period=self.params.ema_20)
        self.ema50 = bt.indicators.EMA(self.data,period=self.params.ema_50)
        self.ema200 = bt.indicators.EMA(self.data,period=self.params.ema_200)
        self.sma50 = bt.ind.SMA(self.data, period=50)
        self.sma200 = bt.ind.SMA(self.data, period=200) 
        self.sma60 = bt.ind.SMA(self.data, period=60)
        #self.sma200_gross = bt.ind.SMA(self.data_gross, period=200) 
        #self.sma60_gross = bt.ind.SMA(self.data_gross, period=60)

        self.sma9 = bt.ind.SMA(self.data, period=9)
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
        self.rsi = bt.indicators.RSI(self.data.close, period=self.params.rsi_period)
        self.rsi_sma = bt.indicators.SMA(self.rsi, period=self.params.rsi_period)
        self.histo = self.macd.macd - self.macd.signal

        self.stoch = bt.indicators.Stochastic(
            self.data,
            period=self.params.stoch_k,
            period_dfast=self.params.stoch_d,
            period_dslow=self.params.stoch_slowing,
            movav=bt.indicators.SMA

        )
        self.atr = bt.indicators.ATR(self.data, period=self.p.atr_period)
        self.atr_avg = bt.indicators.SMA(self.atr, period=50)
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
        self.adx = bt.indicators.ADX(self.data, period=self.params.di_length)
        self.recent_support = min(self.data.low.array[-50:])
        self.recent_resistance = max(self.data.high.array[-50:])
        self.last_signal_bar = -self.params.delay_bars  # آخرین سیگنال معتبر
        self.telegram = telegram_client  # ارسال پیام به تلگرام
        self.live_data = live_data
        if live_data:
            self.index = 0
            self.index_gross = 0
        else:
            self.index = 0
            self.index_gross = -1

        self.max_delay = self.get_max_delay(self.data._name,1.3)  # ← خروجی: timedelta(seconds=30)
        self.reason = "empty"
        self.avg_volume = bt.indicators.SMA(self.data.volume, period=14)


        self.dataclose = self.data.close
        self.datahigh = self.data.high
        self.datalow = self.data.low
        if self.Symbol == 'BTCUSDT':
            self.telorans =  100
        if self.Symbol == 'ETHUSDT':
            self.telorans = 1
        if self.Symbol == 'SOLUSDT':
            self.telorans =  0.01

        self.rr = 3
        self.rr_target1= 2

        self.order = None 
        self.current_entry_price = float('nan') 
        self.r_list = []   # R-e har trade

    def notify_trade(self, trade):
        if not trade.isclosed:
            return
        #self.log(f'OPERATION PROFIT, GROSS {trade.pnl:.2f}, NET {trade.pnlcomm:.2f}')

    def log(self, txt, dt=None,dt_gross=None):
        dt = dt or self.data.datetime.datetime(self.index)
        #dt_gross = dt_gross or self.data_gross.datetime.datetime(self.index_gross)
        if self.live_data:
            asyncio.create_task(self.telegram.send_telegram_message(f'{dt.isoformat()}, {txt}',self.live_data))
        else:
            print(f'{dt.isoformat()},{txt}')

   
    def next(self):
        try:
            # Ensure there is data available
            # بررسی حداقل داده‌های موردنیاز برای اندیکاتورها
            if (len(self.data) < self.params.ema_50 or
                 len(self.data) < self.params.ema_200 #or
                #len(self.data_gross) < self.params.ema_200
                ):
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
              
            
            if self.active_trade:
                self.check_trade_result()
                if self.active_trade:
                    return
            
            # --- Handle Entries ---
            
            if self.entry_long_condition:   
             
                close = self.data.close[self.index]
                    
                sl = close -(self.atr[self.index] * self.params.atr_multiplier)   # SL پایین‌تر
                #sl = self.Lowest_low - self.telorans
                sl = self.calc_sl('long', close)
                tp = close+ self.rr * (close - sl)
                target1 = close + self.rr_target1 * (close - sl)  # نقطه‌ی RR=1 (برای حرکت SL به breakeven)

                self.active_trade = {
                    'type': 'long',
                    'entry': close,
                    'sl': sl,
                    'tp': tp,
                    'target1': target1,        # ← جدید
                    'moved_to_be': False,
                    'risk': close - sl, 
                }
                size = (9*close)/(close-sl)
                self.log(f'{self.Symbol}: LONG,Entry= {close:.2f}, Size= {size:.2f}, SL= {sl:.2f}, TP= {tp:.2f}')
                
            elif self.entry_short_condition:
         
                
                close = self.data.close[self.index]

                sl = close + (self.atr[self.index] * self.params.atr_multiplier) # SL پایین‌تر
                #sl = self.highest_high + self.telorans
                sl = self.calc_sl('short', close)
                tp = close - self.rr * (sl - close)
                target1 = close - self.rr_target1 * (sl - close)  # نقطه‌ی RR=1 (برای حرکت SL به breakeven)

                self.active_trade = {
                    'type': 'short',
                    'entry': close,
                    'sl': sl,
                    'tp': tp,
                    'target1': target1,        # ← جدید
                    'moved_to_be': False ,
                    'risk': sl - close,
                }

                size = (9*close)/(sl -close)
                self.log(f'{self.Symbol}: SHORT,Entry= {close:.2f},  Size= {size:.2f}, SL= {sl:.2f}, TP= {tp:.2f}')



           
        except Exception as e:
            print(f"❌ Error in next() method: {e}")
    @property       
    def entry_long_condition(self):
        return self.buy_spread() 
      
    @property
    def entry_short_condition(self):
        return self.sell_spread() and False
  
    def is_candel_red(self,i):
        return self.data.close[i] < self.data.open[i]
    
    def is_candel_green(self,i):
        return self.data.close[i] > self.data.open[i]

    def stoch_cross_down(self,index):
        return (
            #(self.stoch.percK[index-1] > 80 and self.stoch.percK[index] < 80) 
            #or (self.stoch.percK[index-1] > 70 and self.stoch.percK[index] < 70) 
            self.stoch.percK[index-1] >  self.stoch.percD[index-1] and
                self.stoch.percK[index] < self.stoch.percD[index] and 
                    self.stoch.percK[index-1] > 80
        )
   
    def stoch_cross_up(self,index):
        return (
            #(self.stoch.percK[index-1] < 20 and self.stoch.percK[index] > 20) 
            #or (self.stoch.percK[index-1] < 30 and self.stoch.percK[index] > 30) 
            self.stoch.percK[index-1] <  self.stoch.percD[index-1] and
              self.stoch.percK[index] > self.stoch.percD[index] and 
                self.stoch.percK[index-1] < 20
            
        )
    
    def buy_poolback(self):
        return  (
                self.crossover_ema920[self.index-1] >0 
                 and self.data.close[self.index] > self.sma50[self.index] 
                 and self.ema20[self.index-1] > self.sma50[self.index-1]
                 #and self.data.open[self.index] > self.sma50[self.index] 
                 and self.is_candel_red(self.index)
               
        )

    def sell_pullback(self):
        return (
                self.crossover_ema920[self.index-1] <0 
                 and self.data.close[self.index] < self.sma50[self.index] 
                 #and self.data.open[self.index] < self.sma50[self.index] 
                and self.ema20[self.index-1] < self.sma50[self.index-1]
                 and self.is_candel_green(self.index)
        )

    def new_buy(self):
        return(
                (self.adx[self.index] > 25 and self.stoch_cross_up(self.index) and self.data.close[self.index]>self.ema200[self.index]) #is trending
                 or (self.adx[self.index] < 20 and self.stoch_cross_up(self.index))
               
            )

    def new_sell(self) :
        return(
                 (self.adx[self.index] > 25 and self.stoch_cross_down(self.index) and self.data.close[self.index]<self.ema200[self.index]) #is trending
                 or (self.adx[self.index] < 20 and self.stoch_cross_down(self.index))
               
            )

    def buy_1d(self):
        return (
            self.crossover_ema2050[self.index]>0  
            and self.is_candel_green(self.index)
            and abs(self.ema20[self.index] - self.ema50[self.index]) / self.ema50[self.index] > 0.003  # فاصله EMA20 و EMA50 حداقل 0.1٪ باشد

        )
    def sell_1d(self):
        return (
            self.crossover_ema2050[self.index]<0  
            and self.is_candel_red(self.index)
            and abs(self.ema20[self.index] - self.ema50[self.index]) / self.ema50[self.index] > 0.003  # فاصله EMA20 و EMA50 حداقل 0.1٪ باشد
        )
    def buy_spread(self):
        i = self.index
        N = 5  # cross tooye 5 candle-e akhar
        crossed_recently = any(self.crossover_ema2050[j] > 0 for j in range(i - N + 1, i + 1))
        spread = (self.ema20[i] - self.ema50[i]) / self.ema50[i]
        return (
            crossed_recently
            and spread > 0.01          # alan fasele gerefte
            and self.is_candel_green(i)
        )
    def sell_spread(self):
        i = self.index
        spread = (self.ema20[i] - self.ema50[i]) / self.ema50[i]
        prev_spread = (self.ema20[i-1] - self.ema50[i-1]) / self.ema50[i-1]
        return (
            spread < -0.005
            and prev_spread >= -0.005
            and self.is_candel_red(i)
        )
    def calc_sl(self, side, close):
        atr = self.atr[self.index]
        ema = self.ema20[self.index]
        buf = self.params.sl_buffer        # parametr-e jadid
        max_d = self.params.sl_max_atr     # parametr-e jadid
        min_d = 1.0 * atr

        if side == 'long':
            dist = close - (ema - buf * atr)
            dist = max(min_d, min(dist, max_d * atr))
            return close - dist
        else:
            dist = (ema + buf * atr) - close
            dist = max(min_d, min(dist, max_d * atr))
            return close + dist 
    def get_max_delay(self,timeframe_str,multiplier: float = 1.3) -> timedelta:
        tf_map = {'m': 60, 'h': 3600, 'd': 86400}
        unit = timeframe_str[-1]
        value = int(timeframe_str[:-1])
        base_seconds = value * tf_map[unit]
        max_delay_seconds = int(base_seconds * multiplier)
        return timedelta(seconds=max_delay_seconds)

    def check_trade_result_archiv(self):
        if not self.active_trade:
            return

        high = self.data.high[self.index]
        low = self.data.low[self.index]
        trade = self.active_trade

        if trade['type'] == 'long':
            # حرکت مطلوب برای long یعنی High بالا بره
            if not trade['moved_to_be'] and high >= trade['target1']:
                trade['sl'] = trade['entry']
                trade['moved_to_be'] = True

            if low <= trade['sl']:
                if trade['moved_to_be']:
                    self.be += 1
                    self.log(f"➖ LONG BE | Total: OK={self.ok} NOK={self.nok} BE={self.be}")
                else:
                    self.nok += 1
                    diff = trade['sl'] - low
                    self.log(f"❌ LONG NOK | difference: {diff} Total: OK={self.ok} NOK={self.nok}")
                self.active_trade = None
            elif high >= trade['tp']:
                self.ok += 1
                self.log(f"✅ LONG OK  | Total: OK={self.ok} NOK={self.nok}")
                self.active_trade = None

        elif trade['type'] == 'short':
            # حرکت مطلوب برای short یعنی Low پایین بره
            if not trade['moved_to_be'] and low <= trade['target1']:
                trade['sl'] = trade['entry']
                trade['moved_to_be'] = True

            if high >= trade['sl']:
                if trade['moved_to_be']:
                    self.be += 1
                    self.log(f"➖ SHORT BE | Total: OK={self.ok} NOK={self.nok} BE={self.be}")
                else:
                    self.nok += 1
                    diff = high - trade['sl']
                    self.log(f"❌ SHORT NOK | difference: {diff} Total: OK={self.ok} NOK={self.nok}")
                self.active_trade = None
            elif low <= trade['tp']:
                self.ok += 1
                self.log(f"✅ SHORT OK  | Total: OK={self.ok} NOK={self.nok}")
                self.active_trade = None

    def check_trade_result_old(self):
        if not self.active_trade:
            return

        high = self.data.high[self.index]
        low = self.data.low[self.index]
        close = self.data.close[self.index]
       # entry = trade['entry'] 
        trade = self.active_trade

        #print(f"Checking: High={high}, TP={trade['tp']}, SL={trade['sl']}")

        if trade['type'] == 'long':
            if low <= trade['sl']:
                self.nok += 1
                self.log(f'❌ LONG NOK | difference: {trade['sl']-low} Total: OK={self.ok} NOK={self.nok} semNOK={self.semnok} semOK={self.semok}')
                self.active_trade = None
            elif high >= trade['tp']:
                self.ok += 1
                self.log(f'✅ LONG OK  | Total: OK={self.ok} NOK={self.nok} semNOK={self.semnok} semOK={self.semok}')
                self.active_trade = None
            elif self.entry_short_condition:
                if trade['entry']  > close:  # اگر قیمت فعلی پایین‌تر از قیمت ورود long است
                    self.semnok += 1
                    self.log(f'❌ LONG semNOK | difference: {trade['entry'] -close} Total: OK={self.ok} NOK={self.nok} semNOK={self.semnok} semOK={self.semok}')
                    self.active_trade = None
                else:
                    self.semok += 1
                    self.log(f'✅ LONG semOK | difference: {close-trade['entry'] } Total: OK={self.ok} NOK={self.nok} SEMOK={self.semok} semNOK={self.semnok} semOK={self.semok}')
                    self.active_trade = None

        elif trade['type'] == 'short':
            if high >= trade['sl']:
                self.nok += 1
                self.log(f'❌ SHORT NOK | difference: {high - trade['sl']} Total: OK={self.ok} NOK={self.nok} semNOK={self.semnok} semOK={self.semok}')
                self.active_trade = None
            elif low <= trade['tp']:
                self.ok += 1
                self.log(f'✅ SHORT OK  | Total: OK={self.ok} NOK={self.nok} semNOK={self.semnok} semOK={self.semok}')
                self.active_trade = None
            elif self.entry_long_condition:
                if trade['entry']  < close: # اگر قیمت فعلی بالاتر از قیمت ورود short است
                    self.semnok += 1
                    self.log(f'❌ LONG semNOK | difference: {close-trade['entry'] } Total: OK={self.ok} NOK={self.nok} semNOK={self.semnok} semOK={self.semok}')
                    self.active_trade = None
                else:
                    self.semok += 1
                    self.log(f'✅ LONG semOK | difference: {trade['entry'] -close} Total: OK={self.ok} NOK={self.nok} SEMOK={self.semok} semNOK={self.semnok} semOK={self.semok}')
                    self.active_trade = None

    def check_trade_result(self):
        trade = self.active_trade
        if not trade:
            return

        high = self.data.high[self.index]
        low = self.data.low[self.index]
        close = self.data.close[self.index]

        is_long = trade['type'] == 'long'
        side = trade['type'].upper()
        risk = trade['risk']

        hit_sl = low <= trade['sl'] if is_long else high >= trade['sl']
        hit_tp = high >= trade['tp'] if is_long else low <= trade['tp']
        opposite = self.entry_short_condition if is_long else self.entry_long_condition
        # age entry_*_condition ro @property nakardi: opposite = ... () bezar

        if hit_sl:
            r = -1.0
            self.nok += 1
            label = f'❌ {side} NOK'
        elif hit_tp:
            r = self.rr
            self.ok += 1
            label = f'✅ {side} OK'
        elif opposite:
            pnl = (close - trade['entry']) if is_long else (trade['entry'] - close)
            r = pnl / risk
            if r > 0:
                self.semok += 1
                label = f'✅ {side} semOK'
            else:
                self.semnok += 1
                label = f'❌ {side} semNOK'
        else:
            return   # trade hanooz baze

        self.r_list.append(r)
        self.log(f'{label} | R={r:+.2f} | OK={self.ok} NOK={self.nok} '
                f'semOK={self.semok} semNOK={self.semnok}')
        self.active_trade = None

    def stop(self):
        if self.live_data:
            return

        rs = self.r_list
        n = len(rs)
        wins = [r for r in rs if r > 0]
        losses = [r for r in rs if r < 0]

        total_r = sum(rs)
        winrate = len(wins) / n * 100 if n else 0
        gross_win = sum(wins)
        gross_loss = abs(sum(losses))
        profit_factor = gross_win / gross_loss if gross_loss > 0 else float('inf')
        avg_r = total_r / n if n else 0

        # max drawdown bar hasbe R
        equity, peak, max_dd = 0.0, 0.0, 0.0
        for r in rs:
            equity += r
            peak = max(peak, equity)
            max_dd = max(max_dd, peak - equity)

        print(f"\n📊 {self.Symbol} Results:")
        print(f"   Trades        : {n}")
        print(f"   ✅ OK / semOK  : {self.ok} / {self.semok}")
        print(f"   ❌ NOK / semNOK: {self.nok} / {self.semnok}")
        print(f"   📈 WinRate     : {winrate:.1f}%  (hame-ye trade-ha)")
        print(f"   Total R       : {total_r:+.2f}")
        print(f"   Avg R / trade : {avg_r:+.2f}")
        print(f"   Profit Factor : {profit_factor:.2f}")
        print(f"   Max Drawdown  : {max_dd:.2f} R")
        
    def stop_old(self):
        total = self.ok + self.nok + self.be
        winrate = (self.ok / total * 100) if total > 0 else 0
        if not self.live_data:
            print(f"\n📊 {self.Symbol} Results:")
            print(f"   ✅ OK      : {self.ok}")
            print(f"   ➖ BE      : {self.be}")
            print(f"   ❌ NOK     : {self.nok}")
            print(f"   ❌ semNOK     : {self.semnok}")
            print(f"   ✅ semOK     : {self.semok}")
            print(f"   📈 WinRate : {winrate:.1f}%")