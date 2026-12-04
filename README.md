# Memecoin Heatmap

**Which Solana memecoin narrative is getting the flow right now?**

Memecoin Heatmap groups Solana memecoins into narratives (dog, cat, frog, AI, political, celebrity, internet culture, anime, launchpads and more). It shows price, DEX volume, flow share, rotation and buy share for each one over 1h, 6h and 24h. Click a narrative to see the tokens and pools behind it, including the pools left out because their reported volume isn't backed by real liquidity.

Built for the Superteam × CoinGecko **Long Tail** hackathon. Data by [CoinGecko API](https://www.coingecko.com/en/api).

![heatmap](docs/screenshots/01-heatmap.png)

## What you get

- **Narrative heatmap**: 14 narratives × price change (liquidity-weighted or median), DEX volume, flow share, rotation (1h share minus 24h share), buy share and near-empty volume share. Click a column to sort.
- **Rotation bars**: which narratives gained or lost share of tracked Solana meme volume in the last hour.
- **Where the 24h volume really sits**: the share of each narrative's reported 24h volume that comes from pools with under $1k reserve.
- **Drill-down**: top tokens and top pools per narrative, the CoinGecko category ids behind it, and all-chain CoinGecko category context (market cap, 24h change). It also lists every pool left out of the heatmap and why.
- **Liquidity floor** (Any / $1k / $10k / $50k) and a **price metric** toggle. Deep links work, for example `/?n=dog&floor=50000`.

## How it works

| Step | CoinGecko endpoint | Used for |
|---|---|---|
| 1 | `GET /onchain/categories/{category_id}/pools` (sort `h24_volume_usd_desc`, 2 pages) | Top 40 pools of each GeckoTerminal category in a narrative. The endpoint returns every chain, so only `solana_` pools are kept. |
| 2 | `GET /onchain/networks/solana/pools/multi/{addresses}` (30 per call) | 1h / 6h / 24h volume, buys, sells, price change, reserve, FDV per pool |
| 3 | `GET /coins/categories` | All-chain CoinGecko category context (for example Dog-Themed, Solana Meme) |

One snapshot is about 46 categories, ~890 Solana pools and ~123 API calls, and takes about 5–9 s cold. It is cached for 4 minutes, so every view and toggle reuses it.

**The maths**
- A pool counts if its reserve is at or above the floor and the reserve is believable. A $1M+ reserve worth 90%+ of the token's whole FDV, or any reserve above 2× FDV, is left out and listed.
- Pools are grouped by base token. A token's price change comes from its deepest pool. A token whose pool is younger than the window sits that window out.
- Narrative price = liquidity-weighted mean of token moves, averaged as log returns, or the plain median.
- Flow share = narrative volume ÷ volume of all distinct tracked pools in that window. Rotation = 1h share − 24h share (pp).

**Limits.** This samples each category's 40 busiest pools, not every pool on Solana. CoinGecko has no stored narrative history, so the windows are rolling per-pool windows. Category tags come from CoinGecko, so one pool can sit in two narratives and shares can add up to more than 100%. Reported volume in near-empty pools is shown as reported. Not financial advice.

## Run locally

```bash
uv venv -p 3.12 .venv && uv pip install -p .venv/bin/python -r requirements.txt
cp env.example .env          # put your own CoinGecko Pro key in .env (never commit it)
.venv/bin/uvicorn app.main:app --port 8796
# open http://127.0.0.1:8796
```

The key is read from `COINGECKO_API_KEY` (env var or `.env`). It is only used server-side. It is never sent to the browser, logged or returned. `/api/health` reports `key_configured: true/false`, never the key itself.

API: `/api/health`, `/api/narratives`, `/api/heatmap?floor=10000`, `/api/narrative/{id}?floor=10000`.

Tests: `uv pip install -p .venv/bin/python pytest && .venv/bin/python -m pytest -q`

## Deploy on Vercel

1. Import the repo in Vercel (framework preset: Other). `pyproject.toml` points Vercel at `app.main:app`.
2. Add `COINGECKO_API_KEY` under Project → Settings → Environment Variables, then redeploy.

## Videos

`scripts/record.py` records the real running app with the Chrome screencast. `scripts/make_videos.py` cuts it into the X clips and the demo. Every number on a card is checked against what was on screen (`media/src/scenes.json`). Media is gitignored.

## Credits

Data by CoinGecko API (onchain categories via GeckoTerminal). CoinGecko logos from the official brand kit, used for attribution only (see `static/brand/README.md`). Fonts: Inter and JetBrains Mono (OFL).
