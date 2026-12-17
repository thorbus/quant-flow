# Quant Flow

**Replay hourly futures data, compare two entry rules, and measure how trading costs change the results.** Quant Flow builds a standalone interactive HTML report using Python’s standard library. It works offline with no API keys or brokerage connection.

[Quick start](#quick-start) · [Paper replay](#paper-replay) · [Data format](#data-format) · [Model assumptions](#model-assumptions) · [MIT license](LICENSE)

![Channel strategy dashboard with the synthetic equity curve, simulated drawdown, bootstrap range and closed trades](docs/channel.png)

## Quick start

Use Python 3.10 or newer and a modern browser. No dependencies to install.

```sh
git clone https://github.com/thorbus/quant-flow.git
cd quant-flow
python3 quantflow.py
python3 -m unittest -v
```

Open **report.html** locally. Switch between **Channel** and **Flow**, then move across the equity chart to inspect any completed hour. The ledger lists closed trades newest first. Open positions are marked at the latest close.

Want to isolate the cost of turnover? Run these commands and compare the two reports.

```sh
python3 quantflow.py --fee-bps 0 --out gross.html
python3 quantflow.py --fee-bps 10 --out net.html
```

## Reproducible example

The bundled [synthetic CSV](sample.csv) contains 2,160 hourly bars over 90 days generated with seed 402. Both examples start independently with 10,000 quote units and charge five basis points per side. Both lose money in the sample.

| Rule | Closed trades | Ending equity | Net return |
| --- | ---: | ---: | ---: |
| Channel | 89 | 9,560.05 | −4.40% |
| Flow | 73 | 9,471.91 | −5.28% |

**Channel** follows a close above or below the preceding 11 bars’ range. **Flow** follows signed taker volume when its absolute imbalance exceeds 15% and open interest rises over a 12-bar window. Both rules read only completed bars. Add a rule in `signal()` and register it in the CLI and dashboard to compare it under the same assumptions.

<details>
<summary>See the Flow strategy dashboard</summary>

![Synthetic Flow strategy report](docs/flow.png)

</details>

## Architecture

```mermaid
flowchart LR
    A[Hourly CSV] --> B[Validate bars]
    B --> C[Channel and Flow]
    B --> P[Paper checkpoint]
    P --> C
    C --> D[Position sizing]
    D --> E[Execution and fees]
    E --> F[Hourly equity and trade ledger]
    F --> G[Daily block bootstrap]
    F --> H[HTML dashboard]
    G --> H
```

## Paper replay

Supply a growing CSV of **completed** hourly candles. On the first call the existing history provides warm-up data. Future runs replay everything appended after that initial boundary. The JSON checkpoint stores the boundary, a history digest and costs. Repeating an unchanged input gives the same result. Use one writer per checkpoint and a new checkpoint if you revise history or change the cost assumption.

Try a two-stage feed locally with the bundled sample on macOS or Linux.

```sh
head -n 49 sample.csv > feed.csv
python3 quantflow.py feed.csv --paper checkpoint.json --out paper.html
sed -n '50,121p' sample.csv >> feed.csv
python3 quantflow.py feed.csv --paper checkpoint.json --out paper.html
```

Refresh **paper.html** after each run. You supply updated data and invoke the command for each refresh. The simulator has no order routing or background market feed. Reports contain your supplied prices and simulated trades. Keep local inputs and reports out of public commits.

## Data format

```csv
time,open,high,low,close,volume,taker_buy,open_interest
2025-01-01T00:00:00,100,102,99,101,800,450,5100
```

Provide one instrument per file, consecutive UTC hour starts without timezone suffixes, positive OHLC prices and positive open interest. Volume and taker buy quantity must use the same units. Use at least 12 rows for paper warm-up. Signed flow is the sum of twice taker buys minus total volume divided by aggregate volume. A zero-volume window has zero imbalance. Open interest change compares the final observation with the first.

## Model assumptions

- At most one entry per UTC day, at the next bar’s open before 22:00 UTC. Exit after six bars, at the daily close, or at the stop, whichever occurs first.
- Planned stop risk is 0.5% of equity before costs. Stop distance is twice the mean high–low range over 12 bars. Exposure is capped at account equity. Gap stops use the worse opening price.
- Equity includes estimated exit costs. Maximum drawdown uses hourly marks and can miss intrabar losses. Trading costs apply to both sides. Fractional positions are allowed. Funding, liquidation, contract lots, order queues, latency and market impact are omitted.
- Monte Carlo resampling draws contiguous seven-day blocks with replacement to the same horizon, using 1,000 paths and seed 31. The report shows the 5th, 50th and 95th percentiles. Partial days count as daily marks. These scenarios describe the supplied sample only.

Educational simulation. Synthetic performance provides no evidence of a live trading edge.

## Development

Run `python3 -m unittest -v` before submitting changes. Tests cover input validation, order flow, stop gaps, future data isolation, ledger reconciliation, deterministic resampling and paper replay. Regenerate the sample with `python3 -c "import quantflow as q; q.generate(q.SAMPLE)"`.

Released under the [MIT license](LICENSE).
