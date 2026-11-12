"""
Donchian 55/20, LONG only: 1h candles compared with the 4h reference, same code, same period.

  Entry : close breaks the highest high of the last 55 candles (enter at the NEXT open)
  Stop  : initial = entry - 3 x ATR(20)
  Exit  : trailing stop = lowest low of the last 20 candles, never lowered. No take profit.

Rules are fixed in advance (1h = same numbers as 4h, only the candle changes).
Run once, do NOT tune after looking at the output.

Costs: COST_PCT round trip (fee + slippage) in R. Funding is NOT included.
A cost-sensitivity table is printed because 1h is much more fee-sensitive than 4h.

Data: data/{COIN}_4h.csv already exists from the earlier scripts. The first run downloads
~60k 1h candles per coin (12 coins) -> can take 10-20 minutes, then it is cached.

Install:  pip install ccxt pandas numpy
Run    :  python trend_backtest_1h.py
"""
import os
import time

import numpy as np
import pandas as pd

COINS = ['BTC', 'ETH', 'BNB', 'SOL', 'XRP', 'ADA', 'DOGE', 'LINK', 'LTC', 'AVAX', 'DOT', 'TRX']
START = '2019-09-01'
SPLIT_DATE = '2023-01-01'
COST_PCT = 0.15
WARMUP_DAYS = 30                 # same calendar warm-up for every variant
COST_GRID = [0.10, 0.15, 0.30]   # percent round trip, for the sensitivity table

HOURS = {'4h': 4, '1h': 1}

VARIANTS = {
    '4h 55/20 (ref)': dict(tf='4h', entry_n=55, exit_n=20, atr_n=20, stop_atr=3.0),
    '1h 55/20':       dict(tf='1h', entry_n=55, exit_n=20, atr_n=20, stop_atr=3.0),
}
REF = '4h 55/20 (ref)'


def fetch(coin, tf):
    os.makedirs('data', exist_ok=True)
    path = f'data/{coin}_{tf}.csv'
    if os.path.exists(path):
        return pd.read_csv(path, index_col=0, parse_dates=True)

    import ccxt
    ex = ccxt.binanceusdm()
    symbol = f'{coin}/USDT:USDT'
    candle_ms = HOURS[tf] * 3600 * 1000
    since = ex.parse8601(START + 'T00:00:00Z')
    rows = []
    while True:
        batch = ex.fetch_ohlcv(symbol, tf, since=since, limit=1000)
        if not batch:
            break
        rows += batch
        since = batch[-1][0] + candle_ms
        if len(batch) < 1000:
            break
        time.sleep(ex.rateLimit / 1000)

    df = pd.DataFrame(rows, columns=['ts', 'open', 'high', 'low', 'close', 'volume'])
    df['ts'] = pd.to_datetime(df['ts'], unit='ms')
    df = df.drop_duplicates('ts').set_index('ts').sort_index()
    df = df.iloc[:-1]               # drop the unfinished candle
    df.to_csv(path)
    print(f'  downloaded {coin} {tf}: {len(df)} candles')
    return df


def backtest(df, coin, name, cfg):
    hours = HOURS[cfg['tf']]
    d = df.copy()
    prev_close = d['close'].shift(1)
    tr = pd.concat([d['high'] - d['low'], (d['high'] - prev_close).abs(),
                    (d['low'] - prev_close).abs()], axis=1).max(axis=1)
    atr = tr.rolling(cfg['atr_n']).mean().values
    hh_entry = d['high'].rolling(cfg['entry_n']).max().shift(1).values
    ll_exit = d['low'].rolling(cfg['exit_n']).min().values

    o, l, c = d['open'].values, d['low'].values, d['close'].values
    idx = d.index

    sig = np.asarray(c > hh_entry, dtype=bool).copy()
    sig[:int(WARMUP_DAYS * 24 / hours)] = False

    trades, pos = [], None

    def close_trade(px, date, reason):
        trades.append({
            'variant': name, 'coin': coin, 'entry_date': pos['date'], 'exit_date': date,
            'hours': pos['bars'] * hours, 'reason': reason,
            'stop_pct': pos['risk'] / pos['entry'] * 100,
            'gross': (px - pos['entry']) / pos['risk'],     # R before costs
            'cu': pos['entry'] / pos['risk'] / 100,         # R lost per 1% of round-trip cost
        })

    for i in range(1, len(d)):
        if pos is None and sig[i - 1] and not np.isnan(atr[i - 1]):
            risk = cfg['stop_atr'] * atr[i - 1]
            pos = {'entry': o[i], 'risk': risk, 'stop': o[i] - risk, 'date': idx[i], 'bars': 0}

        if pos is None:
            continue

        pos['bars'] += 1
        if l[i] <= pos['stop']:
            close_trade(min(o[i], pos['stop']), idx[i], 'STOP')   # gap fills at the open
            pos = None
            continue

        if not np.isnan(ll_exit[i]):
            pos['stop'] = max(pos['stop'], ll_exit[i])

    if pos is not None:
        close_trade(c[-1], idx[-1], 'END')

    t = pd.DataFrame(trades, columns=['variant', 'coin', 'entry_date', 'exit_date', 'hours',
                                      'reason', 'stop_pct', 'gross', 'cu'])
    t['r'] = t['gross'] - COST_PCT * t['cu']
    return t


def stats(t):
    if len(t) == 0:
        return {'trades': 0, 'win%': 0, 'avgWin': 0, 'avgLoss': 0, 'totalR': 0,
                'exp': 0, 'PF': 0, 'maxDD_R': 0}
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
        'exp': round(r.mean(), 3),
        'PF': round(wins / losses, 2) if losses > 0 else np.inf,
        'maxDD_R': round((eq.cummax() - eq).max(), 1),
    }


def main():
    results = {}
    for name, cfg in VARIANTS.items():
        print(f'loading {name} ...')
        parts = []
        for coin in COINS:
            try:
                df = fetch(coin, cfg['tf'])
            except Exception as e:
                print(f'  {coin} {cfg["tf"]}: fetch failed ({e})')
                continue
            parts.append(backtest(df, coin, name, cfg))
        t = pd.concat(parts, ignore_index=True)
        results[name] = t
        safe = ''.join(ch if ch.isalnum() else '_' for ch in name)
        t.to_csv(f'trades_1h_vs_4h_{safe}.csv', index=False)

    split = pd.Timestamp(SPLIT_DATE)
    summary = {}
    for name, t in results.items():
        before, after = t[t['entry_date'] < split], t[t['entry_date'] >= split]
        per_coin = {c: stats(g) for c, g in t.groupby('coin')}
        years = (t['exit_date'].max() - t['entry_date'].min()).days / 365 if len(t) else 1
        s, sb, sa = stats(t), stats(before), stats(after)
        summary[name] = {
            'trades/yr': round(s['trades'] / years), 'win%': s['win%'],
            'avgWin': s['avgWin'], 'avgLoss': s['avgLoss'],
            'exp': s['exp'], 'PF': s['PF'], 'totalR': s['totalR'], 'maxDD_R': s['maxDD_R'],
            'exp_before': sb['exp'], 'PF_before': sb['PF'],
            'exp_after': sa['exp'], 'PF_after': sa['PF'],
            f'coins PF>1 (of {len(per_coin)})': sum(1 for x in per_coin.values() if x['PF'] > 1),
            'R w/o top10': round(t['r'].sort_values().iloc[:-10].sum(), 1) if len(t) > 10 else 0,
            'median hold (days)': round(t['hours'].median() / 24, 1) if len(t) else 0,
            'median stop %': round(t['stop_pct'].median(), 2) if len(t) else 0,
        }

    print('\n################ COMPARISON ################')
    print(pd.DataFrame(summary).T.to_string())

    print('\n################ FEE SENSITIVITY (expectancy R per trade / total R) ################')
    rows = {}
    for name, t in results.items():
        rows[name] = {f'cost {c:.2f}%': f"{(t['gross'] - c * t['cu']).mean():+.3f} / "
                                        f"{(t['gross'] - c * t['cu']).sum():+.0f}"
                      for c in COST_GRID}
    print(pd.DataFrame(rows).T.to_string())

    print('\n################ TOTAL R BY EXIT YEAR ################')
    yr = {n: t.groupby(t['exit_date'].dt.year)['r'].sum() for n, t in results.items()}
    print(pd.DataFrame(yr).fillna(0).round(1).to_string())

    print('\nAccept 1h only if: exp and PF clearly better or equal to the 4h reference BEFORE and '
          'AFTER the split, most coins PF>1, still positive at the higher cost (0.30%), and '
          'not living on a few trades. Otherwise stay on 4h - that is a valid result.')


if __name__ == '__main__':
    main()