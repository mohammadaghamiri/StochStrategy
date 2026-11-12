import asyncio
import csv
import os
from datetime import datetime, timedelta

import backtrader as bt


class MyStrategy(bt.Strategy):
    """
    4h trend following, LONG only.

      Signal : close > highest high of the previous `entry_n` candles
      Entry  : MARKET right after the signal candle closes (backtest: next candle open)
      Stop   : initial = entry - stop_atr * ATR(atr_n, simple average)
      Exit   : trailing stop = lowest low of last `exit_n` candles, never lowered. No take profit.

    Live mode: a new Cerebro is created on every new candle, so the class keeps no state between runs.
    It replays the whole feed every time (deterministic) and only sends Telegram messages / writes CSV
    rows for events on the newest CLOSED candle. Give it enough history (>= 1000 candles).

    CSV (live only): one row per event (signal, trail, exit) appended to `csv_path`.
    The last 3 columns (my_fill, my_exit, my_notes) are empty on purpose: fill them by hand.
    """

    params = (
        ('entry_n', 55),
        ('exit_n', 20),
        ('atr_n', 20),
        ('stop_atr', 3.0),
        ('risk_usd', 5.0),         # money you accept to lose per trade
        ('capital', 230.0),        # used only for the "notional > capital" warning
        ('min_notional', 20.0),    # generic warning, check the real min notional per coin
        ('cost_pct', 0.15),        # round trip fee + slippage, only used in backtest R
        ('fresh_factor', 0.3),     # candle counts as "new" for up to 0.3 x timeframe after its close
        ('verbose', False),        # backtest: print every entry/exit
        ('csv_path', 'signals_log.csv'),
    )

    CSV_COLUMNS = ['logged_at_utc', 'candle_open_utc', 'symbol', 'event', 'price', 'stop',
                   'stop_dist', 'qty', 'notional', 'risk_usd', 'r', 'bars', 'entry_virtual',
                   'my_fill', 'my_exit', 'my_notes']

    _sent = set()   # class level: survives the new strategy instance created on every live candle

    def __init__(self, telegram_client=None, live_data=False, Symbol='', futures_data=None):
        self.Symbol = Symbol
        self.telegram = telegram_client
        self.live_data = live_data
        self.futures_data = futures_data
        self.tf = self.tf_to_timedelta(self.data._name)     # data name is the timeframe, e.g. '4h'

        d = self.data
        self.atr = bt.ind.ATR(d, period=self.p.atr_n, movav=bt.ind.SMA)
        self.hh_entry = bt.ind.Highest(d.high, period=self.p.entry_n)
        self.ll_exit = bt.ind.Lowest(d.low, period=self.p.exit_n)

        self.pos = None          # {'entry','risk','stop','bars'}
        self.pending = False     # signal seen on previous candle, enter at this candle's open
        self.r_list = []

    # ---------- helpers ----------
    @staticmethod
    def tf_to_timedelta(tf_str):
        tf_map = {'m': 60, 'h': 3600, 'd': 86400}
        return timedelta(seconds=int(tf_str[:-1]) * tf_map[tf_str[-1]])

    @staticmethod
    def fmt(x):
        return f'{x:,.2f}' if x >= 100 else (f'{x:.4f}' if x >= 1 else f'{x:.6f}')

    def is_fresh(self):
        """True only in live mode and only for the newest closed candle."""
        if not self.live_data:
            return False
        bar_close = self.data.datetime.datetime(0) + self.tf
        return bar_close <= datetime.utcnow() <= bar_close + self.tf * self.p.fresh_factor

    def write_csv(self, event, candle_time, row):
        try:
            path = self.p.csv_path
            new_file = (not os.path.exists(path)) or os.path.getsize(path) == 0
            clean = {k: (round(v, 8) if isinstance(v, float) else v) for k, v in row.items()}
            clean.update({
                'logged_at_utc': datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S'),
                'candle_open_utc': candle_time.strftime('%Y-%m-%d %H:%M'),
                'symbol': self.Symbol,
                'event': event,
            })
            with open(path, 'a', newline='', encoding='utf-8') as f:
                w = csv.DictWriter(f, fieldnames=self.CSV_COLUMNS, restval='')
                if new_file:
                    w.writeheader()
                w.writerow(clean)
        except Exception as e:
            print(f'CSV write failed for {self.Symbol}: {e}')

    def emit(self, event, text, fresh, row=None):
        dt = self.data.datetime.datetime(0)
        if self.live_data:
            if not fresh:
                return
            key = (self.Symbol, dt, event)
            if key in MyStrategy._sent:
                return                      # already handled for this candle
            if len(MyStrategy._sent) > 5000:
                MyStrategy._sent.clear()
            MyStrategy._sent.add(key)
            if self.telegram is not None:
                asyncio.create_task(self.telegram.send_telegram_message(text, self.live_data))
            if row is not None:
                self.write_csv(event, dt, row)
        elif self.p.verbose:
            print(f'{dt.isoformat()}, {text}')

    def signal_numbers(self):
        ref = self.data.close[0]
        dist = self.p.stop_atr * self.atr[0]
        qty = self.p.risk_usd / dist
        return {'price': ref, 'stop': ref - dist, 'stop_dist': dist,
                'qty': qty, 'notional': qty * ref, 'risk_usd': self.p.risk_usd}

    def signal_message(self, n):
        msg = (f'🟢 {self.Symbol} 4h LONG SIGNAL\n'
               f'1) Buy MARKET now (~ {self.fmt(n["price"])})\n'
               f'2) Baad az fill: STOP MARKET (reduce-only) roye {self.fmt(n["stop"])}\n'
               f'Stop distance: {self.fmt(n["stop_dist"])} ({n["stop_dist"] / n["price"] * 100:.1f}%)\n'
               f'Risk: ${n["risk_usd"]:.2f} | Qty: {n["qty"]:.6g} | Notional: ${n["notional"]:.1f}')
        if n['notional'] > self.p.capital:
            msg += (f'\n⚠️ Notional bishtar az capital ({self.p.capital:.0f}$): '
                    f'ahrom lazem ast. Skip kon ya risk ra kam kon.')
        if n['notional'] < self.p.min_notional:
            msg += '\n⚠️ Notional kam ast, min notional coin ra check kon.'
        return msg

    # ---------- main loop ----------
    def next(self):
        if len(self) <= self.p.entry_n:
            return

        d = self.data
        bar_time = d.datetime.datetime(0)
        if self.live_data and bar_time + self.tf > datetime.utcnow():
            return                          # candle still forming, ignore it
        fresh = self.is_fresh()

        # 1) pending entry at this candle's open
        if self.pos is None and self.pending:
            self.pending = False
            risk = self.p.stop_atr * self.atr[-1]
            entry = d.open[0]
            self.pos = {'entry': entry, 'risk': risk, 'stop': entry - risk, 'bars': 0}
            self.emit('open', f'{self.Symbol}: LONG opened at {self.fmt(entry)}, '
                              f'stop {self.fmt(entry - risk)}', False)

        # 2) stop check, then trailing update
        if self.pos is not None:
            p = self.pos
            p['bars'] += 1
            if d.low[0] <= p['stop']:
                px = min(d.open[0], p['stop'])      # gap through the stop fills at the open
                r = (px - p['entry']) / p['risk'] - self.p.cost_pct / 100 * p['entry'] / p['risk']
                self.r_list.append(r)
                self.emit('exit',
                          f'🔴 {self.Symbol}: STOP HIT ~ {self.fmt(px)} | R={r:+.2f} | {p["bars"]} candles.\n'
                          f'Agar stop dar exchange bud, position baste shode.', fresh,
                          row={'price': px, 'stop': p['stop'], 'r': r,
                               'bars': p['bars'], 'entry_virtual': p['entry']})
                self.pos = None
            else:
                new_stop = max(p['stop'], self.ll_exit[0])
                if new_stop > p['stop']:
                    old = p['stop']
                    p['stop'] = new_stop
                    self.emit('trail',
                              f'🔼 {self.Symbol}: MOVE STOP UP to {self.fmt(new_stop)} (was {self.fmt(old)})',
                              fresh, row={'price': d.close[0], 'stop': new_stop})

        # 3) new signal (checked at the close, entry happens at the next open)
        if self.pos is None and not self.pending and d.close[0] > self.hh_entry[-1]:
            self.pending = True
            n = self.signal_numbers()
            self.emit('signal', self.signal_message(n), fresh, row=n)

    # ---------- report ----------
    def stop(self):
        if self.live_data:
            return
        rs = self.r_list
        n = len(rs)
        wins = [r for r in rs if r > 0]
        gross_win = sum(wins)
        gross_loss = abs(sum(r for r in rs if r <= 0))
        equity = peak = max_dd = 0.0
        for r in rs:
            equity += r
            peak = max(peak, equity)
            max_dd = max(max_dd, peak - equity)

        print(f'\n{self.Symbol} Results (LONG only):')
        print(f'   Trades        : {n}')
        print(f'   WinRate       : {len(wins) / n * 100 if n else 0:.1f}%')
        print(f'   Total R       : {sum(rs):+.2f}')
        print(f'   Expectancy    : {sum(rs) / n if n else 0:+.3f} R / trade')
        print(f'   Profit Factor : {gross_win / gross_loss if gross_loss else float("inf"):.2f}')
        print(f'   Max Drawdown  : {max_dd:.2f} R')