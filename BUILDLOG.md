# Build log: Memecoin Heatmap

Everything below was observed live from the CoinGecko Pro API on 4 Dec 2026. Times are UTC.

## 1. Probing the API (~15:20–15:24 UTC)

- `/onchain/categories` returns **170 categories** over 5 pages of 50. The narrative-relevant ids exist: `dog`, `doge`, `inu`, `cat`, `pepe`, `ai`, `ai-agents`, `donald-trump`, `celebrity`, `elon`, `anime`, `chinese`, `tiktok-memes`, `pump-fun`, `letsbonkfun-launchpad` and others.
- Category-level numbers (`h24_volume_usd`, `volume_change_percentage`) are **all chains**. For example `pump-fun` showed $190.0M of 24h volume and `dog` $20.5M. Those can't be used as Solana numbers.
- `/onchain/categories/{id}/pools?network=solana` **ignores `network`**. Page 1 of `dog` had 3 of 20 pools on other chains (eth, robinhood). The app filters on the `solana_` id prefix instead.
- That endpoint only gives `h24_volume_usd`, no 1h/6h volume. Allowed sorts include `h24_volume_usd_desc`, `h24_tx_count_desc` and `pool_created_at_desc`. `h6_volume_usd_desc` returns HTTP 400.
- `/onchain/networks/solana/pools/multi/{addresses}` has the per-window data: `volume_usd` m5…h24, buys, sells and unique traders per window. The app batches 30 addresses per call.
- First snapshot: **897 Solana pools from 46 categories, 123 API calls, 8.6 s cold**. Later cold builds took ~5.3 s.

## 2. Data quality: what had to be designed around

- **Near-empty pools with huge reported volume.** In the first `dog` page (~15:22 UTC), `Emmy / SOL` (pumpswap) reported $2,001,887 of 24h volume on a $1,578 reserve. Several other `dog` pools reported $383K–$766K of 24h volume with reserves under $0.01.
- **Reserves bigger than believable** (~15:27 UTC): `DOGE / USDC` (raydium-clmm) reported a $814.4M reserve against an $839.7M FDV and $179K of 24h volume. `ANSEM / USDC` showed $310.9M vs $318.8M FDV, and `ELON / SOL` showed a $13.6M reserve vs a $336 FDV. Left in, these made Dog's "liquidity" $1.25B and drove the liquidity weighting.
  - First rule: reserve > 50% of FDV. It flagged **345 pools**, far too many, because a freshly graduated memecoin legitimately holds much of its supply in one pool.
  - Final rule: a $1M+ reserve worth ≥ 90% of FDV, or any reserve > 2× FDV. That flags **21–22 pools** and is the one the app uses.
- **One micro-cap can carry a narrative.** Celebrity & KOL showed +26.3% liquidity-weighted 24h while its median token was −3.3%. The cause was "ANSEM The Black Scammer", +2,317.5% on a $34.5K pool (~15:29 UTC). Fix: average token moves as log returns, and drop tokens whose pool is younger than the window, since they report change since launch. After the fix: +1.6% weighted, −3.6% median.

## 3. The recorded snapshot: 2026-12-04 15:32:43 UTC ($10k floor unless noted)

All videos show this one snapshot. The server ran with `MH_SNAPSHOT_TTL=7200` so every clip matches.

- 894 Solana pools in the snapshot, 46 categories, 123 upstream calls, built in 5.24 s.
- Tracked meme DEX volume, 24h: **$86.97M**; last hour: **$4.80M**. 258 pools and 198 tokens above the floor.
- **Rotating in (1h):** Gaming & cards had **11.0%** of 1h flow vs **4.2%** of 24h (**+6.8pp**). It was led by CARDS (Collector Crypt): $527.5K of 1h volume, $3.63M in 24h.
- **Rotating out (1h):** Cat had **1.0%** of 1h flow vs **5.2%** of 24h (**−4.2pp**).
- **Strongest 24h:** Pump.fun launches **+6.4%** liquidity-weighted, **+3.4%** median. **Weakest:** Bonk.fun launches **−13.1%** liquidity-weighted.
- CoinGecko "Solana Meme" category (all venues): **$1.76B** market cap, **−5.7%** in 24h, $506.29M 24h volume.
- **Share of reported 24h volume from pools under $1k reserve:**
  - DeSci 91% of $1.27M
  - Other animals 91% of $61.80M
  - Celebrity & KOL 90% of $73.52M
  - Anime 89% of $1.90M
  - **Dog 84% of $114.78M**
  - Bonk.fun launches 65% of $7.94M
  - Frog / Pepe 0% of $8.17M
- **Dog drill-down:** 18 tokens across 22 pools above the floor (104 Solana pools tracked).
  - Biggest pool left out: `QI / SOL` (pumpswap), reserve <$0.01, FDV $126.7K, **$16.05M** reported 24h volume, 36,097 txns, 16h old.
  - Next: `BUFFETTINU / SOL` with $12.65M and `SQI / SOL` with $11.53M, both with reserve <$0.01.
- **Same snapshot, no floor:** tracked volume becomes **$370.90M** across 870 pools. Pump.fun launches then "rotates in" +19.1pp and Celebrity & KOL "out" −17.4pp. That's noise from near-empty pools, which is why the default floor is $10k.
- **$50k floor:** $60.34M over 132 pools. Gaming & cards is still the top rotation, at +8.3pp.

## 4. Build notes

- FastAPI backend (`app/main.py`), one cached snapshot (4 min TTL, stale-on-error), static frontend (`static/`), Vercel-ready like the sister projects.
- 5 offline unit tests for the maths (`tests/test_logic.py`).
- Key handling: read from `COINGECKO_API_KEY` server-side only. `run_local.sh` can copy it from another env var (`KEY_VAR=...`) without printing it.
