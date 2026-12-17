"""Quant Flow • offline intraday research using only the Python standard library."""

import argparse
import csv
import hashlib
import json
import math
import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parent
SAMPLE = ROOT / "sample.csv"
FIELDS = "time open high low close volume taker_buy open_interest".split()


@dataclass(frozen=True)
class Bar:
    time: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    taker_buy: float
    open_interest: float


def generate(path):
    rng = random.Random(402)
    price = 100
    oi = 5000
    with path.open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(FIELDS)
        for i in range(90 * 24):
            t = datetime(2025, 1, 1) + timedelta(hours=i)
            new = price * math.exp(rng.gauss(0.0006 * math.sin(i / 35), 0.006))
            vol = rng.randint(100, 1000)
            oi += rng.randint(-45, 45)
            w.writerow(
                [
                    t.isoformat(),
                    round(price, 5),
                    round(max(price, new) * 1.002, 5),
                    round(min(price, new) * 0.998, 5),
                    round(new, 5),
                    vol,
                    rng.randint(0, vol),
                    oi,
                ]
            )
            price = new


def read(path):
    bars = []
    with path.open(newline="") as f:
        reader = csv.reader(f)
        if next(reader, None) != FIELDS:
            raise ValueError("Unexpected CSV header")
        for row in reader:
            t = datetime.fromisoformat(row[0])
            nums = list(map(float, row[1:]))
            b = Bar(t, *nums)
            if (
                t.tzinfo
                or t.minute
                or t.second
                or t.microsecond
                or (bars and t - bars[-1].time != timedelta(hours=1))
            ):
                raise ValueError(f"Expected contiguous UTC hours at {t}")
            if not (
                all(map(math.isfinite, nums))
                and 0 < b.low <= min(b.open, b.close) <= max(b.open, b.close) <= b.high
                and b.volume >= b.taker_buy >= 0
                and b.open_interest > 0
            ):
                raise ValueError(f"Invalid bar at {t}")
            bars.append(b)
    if not bars:
        raise ValueError("Empty input")
    return bars


def indicators(window):
    volume = sum(b.volume for b in window)
    return (
        sum(2 * b.taker_buy - b.volume for b in window) / volume if volume else 0,
        window[-1].open_interest / window[0].open_interest - 1,
    )


def signal(window, rule):
    last = window[-1].close
    if rule == "Channel":
        if last > max(b.high for b in window[:-1]):
            return 1
        if last < min(b.low for b in window[:-1]):
            return -1
        return 0
    if rule == "Flow":
        flow, growth = indicators(window)
        return (1 if flow > 0 else -1) if growth > 0 and abs(flow) > 0.15 else 0
    raise ValueError(rule)


def run(bars, rule, fee_bps=5, risk=0.005):
    if not (0 <= fee_bps <= 100 and 0 < risk <= 0.02):
        raise ValueError("Check risk and cost inputs")
    cash = 10000.0
    fee = fee_bps / 10000
    trades = []
    curve = [cash]
    daily = {}
    pos = None
    last_day = None
    for i, b in enumerate(bars):
        day = b.time.date().isoformat()
        if (
            pos is None
            and i >= 12
            and b.time.hour < 22
            and last_day != day
            and cash > 0
        ):
            window = bars[i - 12 : i]
            side = signal(window, rule)
            if side:
                distance = 2 * mean(x.high - x.low for x in window)
                if 0 < distance < b.open:
                    q = min(cash / b.open, cash * risk / distance)
                    pos = (i, side, b.open, q, b.open - side * distance)
                    last_day = day
        mark = cash
        if pos:
            start, side, price, q, stop = pos
            hit = b.low <= stop if side > 0 else b.high >= stop
            exit_price = (
                (min(stop, b.open) if side > 0 else max(stop, b.open))
                if hit
                else b.close
            )
            pnl = q * (side * (exit_price - price) - fee * (price + exit_price))
            mark = cash + pnl
            if hit or b.time.hour == 23 or i - start >= 5:
                cash = mark
                trades.append(
                    dict(
                        entry=bars[start].time.isoformat(),
                        exit_bar=b.time.isoformat(),
                        side="Long" if side > 0 else "Short",
                        price=price,
                        exit_price=exit_price,
                        units=q,
                        net=pnl,
                        reason="Stop"
                        if hit
                        else "Session"
                        if b.time.hour == 23
                        else "Time",
                    )
                )
                pos = None
        curve.append(mark)
        daily[day] = mark
    peak = curve[0]
    dd = 0
    for v in curve:
        peak = max(v, peak)
        dd = max(dd, 1 - v / peak)
    return dict(
        curve=curve,
        drawdown=dd,
        trades=trades,
        daily=daily,
        position="Flat" if not pos else "Long" if pos[1] > 0 else "Short",
    )


def bootstrap(daily, paths=1000):
    levels = [10000, *daily.values()]
    returns = [b / a for a, b in zip(levels, levels[1:])]
    if len(returns) < 7:
        return None
    rng = random.Random(31)
    outcomes = []
    for _ in range(paths):
        sample = []
        while len(sample) < len(returns):
            i = rng.randrange(len(returns) - 6)
            sample.extend(returns[i : i + 7])
        outcomes.append(math.prod(sample[: len(returns)]) - 1)
    outcomes.sort()
    return [outcomes[int(paths * p)] for p in (0.05, 0.5, 0.95)]


def digest(bars):
    return hashlib.sha256(repr(bars).encode()).hexdigest()


def paper(bars, file, fee):
    if file.exists():
        prior = json.loads(file.read_text())
        n = prior["count"]
        if len(bars) < n or digest(bars[:n]) != prior["digest"] or fee != prior["fee"]:
            raise ValueError("History or fees changed. Use a new state path.")
        anchor = prior["anchor"]
    else:
        if len(bars) < 12:
            raise ValueError("Provide 12 warm-up bars")
        anchor = len(bars)
    return anchor, dict(count=len(bars), digest=digest(bars), anchor=anchor, fee=fee)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("csv", type=Path, nargs="?", default=SAMPLE)
    p.add_argument("--fee-bps", type=float, default=5)
    p.add_argument("--paper", type=Path, help="Persistent paper checkpoint file")
    p.add_argument("--out", type=Path, default=Path("report.html"))
    args = p.parse_args()
    if len({x.resolve() for x in [args.csv, args.out, args.paper] if x}) != 2 + int(
        bool(args.paper)
    ):
        p.error("Choose distinct paths")
    bars = read(args.csv)
    start = 0
    if args.paper:
        start, state = paper(bars, args.paper, args.fee_bps)
        bars = bars[start - 12 :]
    report = dict(
        source="Synthetic sample"
        if args.csv.resolve() == SAMPLE.resolve()
        else "Local CSV",
        mode="Paper" if args.paper else "Backtest",
        fee=args.fee_bps,
        through=(bars[-1].time + timedelta(hours=1)).isoformat(),
        models={},
    )
    for rule in ["Channel", "Flow"]:
        result = run(bars, rule, args.fee_bps)
        if args.paper:
            result["curve"] = result["curve"][12:]
            result["daily"] = {
                b.time.date().isoformat(): x
                for b, x in zip(bars[12:], result["curve"][1:])
            }
        result["range"] = bootstrap(result["daily"])
        report["models"][rule] = result
        print(
            rule,
            len(result["trades"]),
            "closed",
            round(result["curve"][-1], 2),
            result["position"],
        )
    payload = json.dumps(report, allow_nan=False).replace("<", "\\u003c")
    args.out.write_text(
        (ROOT / "dashboard.html.in")
        .read_text(encoding="utf8")
        .replace("__REPORT__", payload),
        encoding="utf8",
    )
    if args.paper:
        temp = args.paper.with_name(args.paper.name + ".tmp")
        with temp.open("x") as f:
            json.dump(state, f)
        temp.replace(args.paper)


if __name__ == "__main__":
    main()
