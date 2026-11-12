"""
Short-side candidates to run alongside the LONG-only 4h Donchian (55/20).

  LONG 55/20 (base)   : your current strategy (reference, long only).
  SHORT mirror (ref)  : exact mirror. Entry = close breaks the lowest low of 55 candles,
                        stop = 3 x ATR(20) above entry, trailing exit = highest high of 20 candles.
                        Earlier tests showed ~0 edge for this one, it is only the reference.
  SHORT bear-regime   : same mirror, but ONLY when close < EMA(1200 candles ~ 200 days).
                        Idea: short only inside a real bear market, never short dips of a bull market.

Rules are fixed in advance. Run once, do NOT tune after looking at the output.
Costs: COST_PCT round trip in R. Funding is NOT included (shorts can pay or receive it).
All variants skip the first WARMUP candles of each coin (same period for everyone).

Important: the bear-regime short is judged on very few bear periods (mainly 2022 and parts of
2025/2026), so even a good result is weak evidence. The by-year table shows what matters to you:
what the short adds in the years where the long strategy makes little.

Uses the same data/ cache as the other scripts.

Install:  pip install ccxt pandas numpy
Run    :  python trend_backtest_4h_short.py
"""
import os
import time

import numpy as np
import pandas as pd

COINS = ['BTC', 'ETH', 'BNB', 'SOL', 'XRP', 'ADA', 'DOGE', 'LINK', 'LTC', 'AVAX', 'DOT', 'TRX']
START = '2019-09-01'
SPLIT_DATE = '2023-01-01'
COST_PCT = 0.15
EMA_N = 1200
WARMUP = 1200

TF = '4h'
CANDLE_MS = 4 * 3600 * 1000

VARIANTS = {
    'LONG 55/20 (base)':  dict(side=1,  regime=False, entry_n=55, exit_n=20, atr_n=20, stop_atr=3.0),
    'SHORT mirror (ref)': dict(side=-1, regime=False, entry_n=55, exit_n=20, atr_n=20, stop_atr=3.0),
    'SHORT bear-regime':  dict(side=-1, regime=True,  entry_n=55, exit_n=20, atr_n=20, stop_atr=3.0),
}
BASE = 'LONG 55/20 (base)'
SHORT_CAND = 'SHORT bear-regime'


def fetch(coin):
    os.makedirs('data', exist_ok=True)
    path = f'data/{coin}_{TF}.csv'
    if os.path.exists(path):
        return pd.read_csv(path, index_col=0, parse_dates=True)

    import ccxt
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
    df = df.iloc[:-1]
    df.to_csv(path)
    return df


def backtest(df, coin, name, cfg):
    d = df.copy()
    side = cfg['side']
    prev_close = d['close'].shift(1)
    tr = pd.concat([d['high'] - d['low'], (d['high'] - prev_close).abs(),
                    (d['low'] - prev_close).abs()], axis=1).max(axis=1)
    atr = tr.rolling(cfg['atr_n']).mean().values
    hh_entry = d['high'].rolling(cfg['entry_n']).max().shift(1).values
    ll_entry = d['low'].rolling(cfg['entry_n']).min().shift(1).values
    hh_exit = d['high'].rolling(cfg['exit_n']).max().values
    ll_exit = d['low'].rolling(cfg['exit_n']).min().values
    ema = d['close'].ewm(span=EMA_N, adjust=False).mean().values

    o, h, l, c = d['open'].values, d['high'].values, d['low'].values, d['close'].values
    idx = d.index

    if side == 1:
        sig = c > hh_entry
    else:
        sig = c < ll_entry
        if cfg['regime']:
            sig = sig & (c < ema)
    sig = np.asarray(sig, dtype=bool).copy()
    sig[:WARMUP] = False

    trades, pos = [], None

    def close_trade(px, date, reason):
        gross = side * (px - pos['entry']) / pos['risk']
        cost = COST_PCT / 100 * pos['entry'] / pos['risk']
        trades.append({'variant': name, 'coin': coin, 'entry_date': pos['date'],
                       'exit_date': date, 'bars': pos['bars'], 'reason': reason,
                       'r': gross - cost})

    for i in range(1, len(d)):
        if pos is None and sig[i - 1] and not np.isnan(atr[i - 1]):
            risk = cfg['stop_atr'] * atr[i - 1]
            pos = {'entry': o[i], 'risk': risk, 'stop': o[i] - side * risk,
                   'date': idx[i], 'bars': 0}

        if pos is None:
            continue

        pos['bars'] += 1
        if side == 1:
            hit = l[i] <= pos['stop']
            px = min(o[i], pos['stop'])         # gap through the stop fills at the open
        else:
            hit = h[i] >= pos['stop']
            px = max(o[i], pos['stop'])
        if hit:
            close_trade(px, idx[i], 'STOP')
            pos = None
            continue

        if side == 1 and not np.isnan(ll_exit[i]):
            pos['stop'] = max(pos['stop'], ll_exit[i])
        elif side == -1 and not np.isnan(hh_exit[i]):
            pos['stop'] = min(pos['stop'], hh_exit[i])

    if pos is not None:
        close_trade(c[-1], idx[-1], 'END')

    return pd.DataFrame(trades, columns=['variant', 'coin', 'entry_date', 'exit_date',
                                         'bars', 'reason', 'r'])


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
    data = {}
    for coin in COINS:
        try:
            data[coin] = fetch(coin)
        except Exception as e:
            print(f'{coin}: fetch failed ({e})')

    split = pd.Timestamp(SPLIT_DATE)
    results = {}
    for name, cfg in VARIANTS.items():
        t = pd.concat([backtest(df, coin, name, cfg) for coin, df in data.items()],
                      ignore_index=True)
        results[name] = t
        safe = ''.join(ch if ch.isalnum() else '_' for ch in name)
        t.to_csv(f'trades_short_{safe}.csv', index=False)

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
        }

    print('\n################ COMPARISON ################')
    print(pd.DataFrame(summary).T.to_string())

    # what you actually care about: total R per year, long alone vs long + bear short
    yr = lambda t: t.groupby(t['exit_date'].dt.year)['r'].sum()
    table = pd.DataFrame({
        'LONG base': yr(results[BASE]),
        'SHORT mirror (ref)': yr(results['SHORT mirror (ref)']),
        'SHORT bear-regime': yr(results[SHORT_CAND]),
    }).fillna(0)
    table['LONG + bear short'] = table['LONG base'] + table['SHORT bear-regime']
    print('\n################ TOTAL R BY EXIT YEAR ################')
    print(table.round(1).to_string())

    m = lambda t: t.groupby(t['exit_date'].dt.to_period('M'))['r'].sum()
    a, b = m(results[BASE]), m(results[SHORT_CAND])
    months = a.index.union(b.index)
    corr = a.reindex(months, fill_value=0).corr(b.reindex(months, fill_value=0))
    print(f'\nMonthly R correlation LONG base vs SHORT bear-regime: {corr:.2f}')
    print('\nAccept the short only if: positive exp BEFORE and AFTER the split, most coins PF>1, '
          'it adds R in the weak years of the table, and it does not live on 1-2 trades '
          '(see R w/o top10). Otherwise keep long only - that is a valid result.')


if __name__ == '__main__':
    main()