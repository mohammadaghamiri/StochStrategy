"""
4h trend following (Donchian breakout) on Binance USDT perpetuals, two fixed variants.

  A: same logic as the daily test, periods scaled to 4h candles (6 candles = 1 day)
     entry 330 candles (55 days), exit 120 candles (20 days), ATR 120 candles,
     stop = 7 x ATR(4h)  (~ 3 x daily ATR, since daily range ~ 2.4 x 4h range)
  B: short periods, entry 55 candles (~9 days), exit 20 candles (~3 days),
     ATR 20 candles, stop = 3 x ATR(4h)

Rules are identical to the daily script: signal on close, entry at NEXT open,
trailing stop = lowest low / highest high of the exit window, never loosened,
gap-through-stop fills at the open, COST_PCT round trip subtracted in R.
Funding rate is NOT included.

Run the variants once, do not tune afterwards.

Install:  pip install ccxt pandas numpy
Run    :  python trend_backtest_4h.py
"""
import os
import time

import ccxt
import numpy as np
import pandas as pd

COINS = ['BTC', 'ETH', 'BNB', 'SOL', 'XRP', 'ADA', 'DOGE', 'LINK', 'LTC', 'AVAX', 'DOT', 'TRX']
START = '2019-09-01'
SPLIT_DATE = '2023-01-01'
COST_PCT = 0.15                 # round trip: 0.1 fee + 0.05 slippage

TF = '4h'
CANDLE_MS = 4 * 3600 * 1000
CANDLES_PER_DAY = 6

VARIANTS = {
    'A (330/120)': dict(entry_n=330, exit_n=120, atr_n=120, stop_atr=7.0),
    'B (55/25)':   dict(entry_n=55,  exit_n=20,  atr_n=20,  stop_atr=3.0),
}


def fetch(coin):
    os.makedirs('data', exist_ok=True)
    path = f'data/{coin}_{TF}.csv'
    if os.path.exists(path):
        return pd.read_csv(path, index_col=0, parse_dates=True)

    ex = ccxt.binanceusdm()
    symbol = f'{coin}/USDT:USDT'
    since = ex.parse8601(START + 'T00:00:00Z')
    rows = []
    while True:
        batch = ex.fetch_ohlcv(symbol, TF, since=since, limit=1000)
        if not batch:
            break
        rows += batch
        since = batch[-1][0] + CANDLE_MS
        if len(batch) < 1000:
            break
        time.sleep(ex.rateLimit / 1000)

    df = pd.DataFrame(rows, columns=['ts', 'open', 'high', 'low', 'close', 'volume'])
    df['ts'] = pd.to_datetime(df['ts'], unit='ms')
    df = df.drop_duplicates('ts').set_index('ts').sort_index()
    df = df.iloc[:-1]           # drop the unfinished candle
    df.to_csv(path)
    return df


def backtest(df, coin, p):
    d = df.copy()
    prev_close = d['close'].shift(1)
    tr = pd.concat([d['high'] - d['low'],
                    (d['high'] - prev_close).abs(),
                    (d['low'] - prev_close).abs()], axis=1).max(axis=1)
    atr = tr.rolling(p['atr_n']).mean().values
    hh_entry = d['high'].rolling(p['entry_n']).max().shift(1).values
    ll_entry = d['low'].rolling(p['entry_n']).min().shift(1).values
    ll_exit = d['low'].rolling(p['exit_n']).min().values
    hh_exit = d['high'].rolling(p['exit_n']).max().values

    o, h, l, c = d['open'].values, d['high'].values, d['low'].values, d['close'].values
    idx = d.index
    long_sig = c > hh_entry
    short_sig = c < ll_entry

    trades, pos = [], None

    def close_trade(pos, px, date, reason):
        s = pos['side']
        gross = s * (px - pos['entry']) / pos['risk']
        cost = COST_PCT / 100 * pos['entry'] / pos['risk']
        trades.append({'coin': coin, 'side': 'long' if s == 1 else 'short',
                       'entry_date': pos['date'], 'exit_date': date,
                       'bars': pos['bars'], 'stop_pct': pos['risk'] / pos['entry'] * 100,
                       'reason': reason, 'r': gross - cost})

    for i in range(1, len(d)):
        if pos is None and not np.isnan(atr[i - 1]) and not np.isnan(hh_entry[i - 1]):
            side = 1 if long_sig[i - 1] else (-1 if short_sig[i - 1] else 0)
            if side:
                risk = p['stop_atr'] * atr[i - 1]
                pos = {'side': side, 'entry': o[i], 'risk': risk,
                       'stop': o[i] - side * risk, 'date': idx[i], 'bars': 0}

        if pos is None:
            continue

        s = pos['side']
        pos['bars'] += 1
        hit = l[i] <= pos['stop'] if s == 1 else h[i] >= pos['stop']
        if hit:
            px = min(o[i], pos['stop']) if s == 1 else max(o[i], pos['stop'])
            close_trade(pos, px, idx[i], 'STOP')
            pos = None
            continue

        trail = ll_exit[i] if s == 1 else hh_exit[i]
        if not np.isnan(trail):
            pos['stop'] = max(pos['stop'], trail) if s == 1 else min(pos['stop'], trail)

    if pos is not None:
        close_trade(pos, c[-1], idx[-1], 'END')

    return pd.DataFrame(trades)


def stats(t):
    if len(t) == 0:
        return {'trades': 0}
    t = t.sort_values('exit_date')
    r = t['r']
    wins, losses = r[r > 0].sum(), -r[r <= 0].sum()
    eq = r.cumsum()
    return {
        'trades': len(r),
        'win%': round((r > 0).mean() * 100, 1),
        'avgWin': round(r[r > 0].mean(), 2) if (r > 0).any() else 0,
        'avgLoss': round(r[r <= 0].mean(), 2) if (r <= 0).any() else 0,
        'totalR': round(r.sum(), 1),
        'exp/trade': round(r.mean(), 3),
        'PF': round(wins / losses, 2) if losses > 0 else np.inf,
        'maxDD_R': round((eq.cummax() - eq).max(), 1),
    }


def main():
    data = {}
    for coin in COINS:
        try:
            data[coin] = fetch(coin)
            print(f'{coin}: {len(data[coin])} candles')
        except Exception as e:
            print(f'{coin}: fetch failed ({e})')

    split = pd.Timestamp(SPLIT_DATE)
    per_coin = {}
    pooled = {}

    for name, p in VARIANTS.items():
        t = pd.concat([backtest(df, coin, p) for coin, df in data.items()], ignore_index=True)
        t.to_csv(f"trades_4h_{name.split()[0]}.csv", index=False)

        print(f'\n################ VARIANT {name} ################')
        per_coin[name] = pd.DataFrame({c: stats(g) for c, g in t.groupby('coin')}).T[['trades', 'win%', 'totalR', 'PF']]

        groups = {
            'ALL': t,
            f'BEFORE {SPLIT_DATE}': t[t['entry_date'] < split],
            f'AFTER {SPLIT_DATE}': t[t['entry_date'] >= split],
            'LONG only': t[t['side'] == 'long'],
            'SHORT only': t[t['side'] == 'short'],
        }
        print(pd.DataFrame({k: stats(v) for k, v in groups.items()}).T.to_string())

        print('\nRobustness:')
        r_sorted = t['r'].sort_values()
        print(f"  total R               : {t['r'].sum():.1f}")
        print(f"  total R without top 10: {r_sorted.iloc[:-10].sum():.1f}")
        print(f"  median holding        : {t['bars'].median() / CANDLES_PER_DAY:.1f} days")
        print(f"  median stop distance  : {t['stop_pct'].median():.1f}% of price")
        by_year = t.groupby(t['exit_date'].dt.year)['r'].agg(['count', 'sum']).round(1)
        print('  by exit year (count, total R):')
        print(by_year.to_string())

    print('\n=== PER COIN (trades, win%, totalR, PF) ===')
    for name, tbl in per_coin.items():
        print(f'\n{name}')
        print(tbl.to_string())


if __name__ == '__main__':
    main()