# Currency Flipper V2: official hourly market research

This replaces the previous historical graph and its misleading profit calculations.

## Data and limitations

- Primary numerical source: GGG's public completed hourly Currency Exchange digest, `https://web.poecdn.com/api/currency-exchange/poe2/<hour>`.
- Human-readable currency metadata and active leagues: POE2Scout public Leagues and SnapshotPairs APIs.
- No access to actual live buy/sell quotes or live order-book depth, so **the app cannot claim that a trade is currently profitable or executable**.
- Gold costs are excluded, explicitly marked in the overlay. Historical stock is not current stock.
- No account login, screen reading, memory reading, keyboard automation, or trades are performed.

## Screening behavior

The scanner compares three **independent** pair markets, not implied reverse prices of a single pair. For each leg, it uses the least favorable of the two hourly exchange-rate extremes, then applies another 2% adverse allowance. Quantities are rounded downward to whole units. Every leg must stay below 10% of traded hourly volume and 50% of the *minimum recorded hourly stock*. Missing names, extremes, traded volumes, stock, and ambiguous markets are rejected. Results are capped at 40% ROI to suppress obvious anomalies, and snapshots older than four hours are refused.

These settings are intentionally strict. Often no rows will be displayed. An empty result is more honest than a false profit.

## Research and license notes

The following public projects informed the **design**, not source-code copying:

- [POE2 Market Arbitrage Desk](https://github.com/Ifan24/poe2-market-arbitrage-desk), MIT-licensed, separate market books, liquidity, integer trade planning and gold-efficiency design.
- [PoE2 Currency Overlay](https://github.com/POE2-VibeTools/poe2-currency-overlay), GPL-3.0. We have not incorporated its code.
- [DivineFlip](https://github.com/Tomasz-Szkonter/DivineFlip-APP), observed hourly price-extreme and two-way-liquidity approach; the repository has no declared license, so we have not copied source.
- [GGG official Currency Exchange docs](https://www.pathofexile.com/developer/docs/reference#currencyexchange).

All new Python code is independently authored. Synthetic unit tests cover positive/negative cases and fail-closed behavior. Actual in-game validation remains necessary.
