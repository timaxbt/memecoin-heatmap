"""Memecoin Heatmap backend.

Sector / narrative rotation across Solana memecoins, built only on the CoinGecko
Pro API. The API key is read from the environment (or a local .env file), used
server-side only, and never sent to the browser, logged or returned.

How a snapshot is built (every number traces back to a CoinGecko response):
  1. /onchain/categories/{id}/pools  -> top pools by 24h volume for each
     GeckoTerminal category that belongs to a narrative (dog, cat, AI ...).
     That endpoint returns pools from every chain, so we keep only ids that
     start with "solana_".
  2. /onchain/networks/solana/pools/multi/{addresses} -> per-window volume
     (h1, h6, h24), buys/sells and price change for those Solana pools.
  3. /coins/categories -> all-chain CoinGecko category context (market cap,
     24h change) shown next to each narrative.
Everything else is arithmetic on those numbers and is labelled as such.
"""
from __future__ import annotations

import asyncio
import math
import os
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent.parent
BASE_URL = "https://pro-api.coingecko.com/api/v3"
NETWORK = "solana"
WINDOWS = ("h1", "h6", "h24")
WINDOW_HOURS = {"h1": 1, "h6": 6, "h24": 24}
PAGES_PER_CATEGORY = 2          # 20 pools per page, sorted by 24h volume (all chains)
MULTI_BATCH = 30                # addresses per /pools/multi call
SNAPSHOT_TTL = int(os.environ.get("MH_SNAPSHOT_TTL", "240"))  # seconds; raise locally to freeze one snapshot while recording
DRAINED_RESERVE = 1_000.0       # pools below this reserve are flagged "near-empty"
RESERVE_FDV_MAX = 0.9           # a $1M+ pool holding >=90% of its token's FDV is not believable depth
RESERVE_FDV_MIN_USD = 1_000_000
FLOORS = (0, 1_000, 10_000, 50_000)
DEFAULT_FLOOR = 10_000
# tokens that are the "money" side of a pair, never a narrative token
QUOTE_MINTS = {
    "So11111111111111111111111111111111111111112",   # wSOL
    "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",  # USDC
    "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY4fT4N6V6ivp9jN",  # USDT
}

# Narrative -> GeckoTerminal onchain category ids. Ids were checked against
# /onchain/categories on 4 Dec 2026. `exclude` removes pools already counted
# in a more specific narrative (so "Other animals" is not just dogs again).
NARRATIVES: list[dict[str, Any]] = [
    {"id": "dog", "label": "Dog", "group": "Animals", "categories": ["dog", "doge", "inu", "kabosu-family"], "cg_category": "dog-themed-coins"},
    {"id": "cat", "label": "Cat", "group": "Animals", "categories": ["cat"], "cg_category": "cat-themed-coins"},
    {"id": "frog", "label": "Frog / Pepe", "group": "Animals", "categories": ["pepe"], "cg_category": "frog-themed-coins"},
    {"id": "animal", "label": "Other animals", "group": "Animals", "categories": ["animal", "ape", "hamster", "chicken", "whale", "the-zoo"], "cg_category": "zoo-themed", "exclude": ["dog", "cat", "frog"]},
    {"id": "ai", "label": "AI & agents", "group": "Tech", "categories": ["ai", "ai-agents", "terminal-of-truths"], "cg_category": "ai-meme-coins"},
    {"id": "desci", "label": "DeSci", "group": "Tech", "categories": ["desci", "pathogen-themed"], "cg_category": "desci-meme"},
    {"id": "political", "label": "Political", "group": "Culture", "categories": ["donald-trump", "kamala-harris", "joe-biden", "us-presidential-election-2024", "geopolitics", "countries"], "cg_category": "politifi"},
    {"id": "celebrity", "label": "Celebrity & KOL", "group": "Culture", "categories": ["celebrity", "elon", "andrew-tate", "taylor-swift", "influencer"], "cg_category": "celebrity-themed-coins"},
    {"id": "internet", "label": "Internet culture", "group": "Culture", "categories": ["tiktok-memes", "wojak", "urban-dictionary", "reddit", "the-boys-club", "milady"], "cg_category": "tiktok-meme"},
    {"id": "anime", "label": "Anime", "group": "Culture", "categories": ["anime", "psyop-anime", "ghibli-themed"], "cg_category": "anime-themed-coins"},
    {"id": "asia", "label": "Chinese & Japanese", "group": "Culture", "categories": ["chinese", "japanese"], "cg_category": "chinese-meme"},
    {"id": "gaming", "label": "Gaming & cards", "group": "Culture", "categories": ["gaming", "minecraft", "pokemon-themed", "trading-card-game"], "cg_category": None},
    {"id": "pumpfun", "label": "Pump.fun launches", "group": "Launchpads", "categories": ["pump-fun"], "cg_category": "pump-fun"},
    {"id": "bonkfun", "label": "Bonk.fun launches", "group": "Launchpads", "categories": ["letsbonkfun-launchpad", "bonk-flippers"], "cg_category": "letsbonk-fun-ecosystem"},
]
NARR_BY_ID = {n["id"]: n for n in NARRATIVES}


def _load_dotenv() -> None:
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _clean_secret(value: str | None) -> str:
    v = (value or "").strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in {"'", '"'}:
        v = v[1:-1].strip()
    return v


_load_dotenv()
API_KEY = _clean_secret(os.environ.get("COINGECKO_API_KEY"))


class UpstreamAuthFailed(Exception):
    """CoinGecko rejected the API key (HTTP 401)."""


app = FastAPI(title="Memecoin Heatmap", docs_url=None, redoc_url=None)


@app.exception_handler(UpstreamAuthFailed)
async def _auth_failed(_r, _e) -> JSONResponse:
    return JSONResponse({"error": "upstream_auth_failed",
                         "message": "CoinGecko rejected the API key (HTTP 401). Check COINGECKO_API_KEY (no quotes or spaces) and redeploy."},
                        status_code=502)


def _no_key() -> JSONResponse:
    return JSONResponse({"error": "key_not_configured",
                         "message": "COINGECKO_API_KEY is not set on the server. Add it in your host's environment variables and redeploy."},
                        status_code=503)


# ---------------------------------------------------------------- cache ----
_cache: dict[str, tuple[float, Any]] = {}
_locks: dict[str, asyncio.Lock] = {}
_stats = {"upstream_calls": 0, "cache_hits": 0, "errors": 0}
_client: httpx.AsyncClient | None = None
_sem: asyncio.Semaphore | None = None


def client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(base_url=BASE_URL, timeout=25.0,
                                    headers={"x-cg-pro-api-key": API_KEY, "accept": "application/json"})
    return _client


def sem() -> asyncio.Semaphore:
    global _sem
    if _sem is None:
        _sem = asyncio.Semaphore(10)
    return _sem


async def cg(path: str, params: dict | None = None, ttl: int = 120, optional: bool = False) -> Any:
    """GET a CoinGecko endpoint with a TTL cache; serves stale data on error."""
    key = path + "?" + "&".join(f"{k}={v}" for k, v in sorted((params or {}).items()))
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        _stats["cache_hits"] += 1
        return hit[1]
    lock = _locks.setdefault(key, asyncio.Lock())
    async with lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < ttl:
            _stats["cache_hits"] += 1
            return hit[1]
        try:
            async with sem():
                _stats["upstream_calls"] += 1
                r = await client().get(path, params=params)
                if r.status_code == 429:  # one polite retry
                    await asyncio.sleep(2.0)
                    r = await client().get(path, params=params)
            if r.status_code == 401:
                raise UpstreamAuthFailed()
            r.raise_for_status()
            data = r.json()
            _cache[key] = (time.time(), data)
            return data
        except UpstreamAuthFailed:
            raise
        except Exception as exc:  # never include headers (key) in errors
            _stats["errors"] += 1
            if hit:
                return hit[1]
            if optional:
                return None
            raise RuntimeError(f"CoinGecko request failed: {type(exc).__name__}") from None


# --------------------------------------------------------------- helpers ----
def f(v: Any) -> float | None:
    try:
        x = float(v)
        return x if x == x else None
    except (TypeError, ValueError):
        return None


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def age_hours(created: str | None, now: float) -> float | None:
    if not created:
        return None
    try:
        return (now - datetime.fromisoformat(created.replace("Z", "+00:00")).timestamp()) / 3600
    except ValueError:
        return None


def wmean(pairs: list[tuple[float, float]]) -> float | None:
    """Weighted mean of (value, weight) pairs; None when there is no weight."""
    tw = sum(w for _, w in pairs if w > 0)
    if tw <= 0:
        return None
    return sum(v * w for v, w in pairs if w > 0) / tw


def wgeo(pairs: list[tuple[float, float]]) -> float | None:
    """Liquidity-weighted mean of % changes, averaged as log returns.

    One +2,000% micro-cap cannot swing a whole narrative this way, and a -100%
    move is clamped to -99.9% so the log stays finite.
    """
    tw = sum(w for _, w in pairs if w > 0)
    if tw <= 0:
        return None
    lr = sum(math.log1p(max(v, -99.9) / 100) * w for v, w in pairs if w > 0) / tw
    return math.expm1(lr) * 100


# ------------------------------------------------------------- snapshot ----
def _index_included(payload: dict) -> dict[str, dict]:
    return {i["id"]: i.get("attributes", {}) for i in payload.get("included", []) or []}


async def fetch_category(cat: str) -> tuple[list[dict], dict[str, dict], int]:
    """Top pools of one onchain category; returns (solana pools, included, pools seen on all chains)."""
    pages = await asyncio.gather(*[
        cg(f"/onchain/categories/{cat}/pools",
           {"network": NETWORK, "include": "base_token,quote_token,dex", "sort": "h24_volume_usd_desc", "page": p},
           ttl=SNAPSHOT_TTL, optional=True)
        for p in range(1, PAGES_PER_CATEGORY + 1)])
    sol, inc, seen = [], {}, 0
    for pg in pages:
        if not pg:
            continue
        inc.update(_index_included(pg))
        for p in pg.get("data", []) or []:
            seen += 1
            if p.get("id", "").startswith(NETWORK + "_"):
                sol.append(p)
    return sol, inc, seen


async def fetch_multi(addrs: list[str]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    batches = [addrs[i:i + MULTI_BATCH] for i in range(0, len(addrs), MULTI_BATCH)]
    res = await asyncio.gather(*[
        cg(f"/onchain/networks/{NETWORK}/pools/multi/{','.join(b)}", None, ttl=SNAPSHOT_TTL, optional=True)
        for b in batches])
    for r in res:
        for p in (r or {}).get("data", []) or []:
            out[p["attributes"]["address"]] = p["attributes"]
    return out


_snapshot: dict[str, Any] | None = None
_snap_lock: asyncio.Lock | None = None


async def snapshot() -> dict[str, Any]:
    """Raw, floor-independent data: every tracked Solana pool, tagged with its narratives."""
    global _snapshot, _snap_lock
    if _snapshot and time.time() - _snapshot["_t"] < SNAPSHOT_TTL:
        return _snapshot
    if _snap_lock is None:
        _snap_lock = asyncio.Lock()
    async with _snap_lock:
        if _snapshot and time.time() - _snapshot["_t"] < SNAPSHOT_TTL:
            return _snapshot
        t0 = time.time()
        calls0 = _stats["upstream_calls"]
        cats = sorted({c for n in NARRATIVES for c in n["categories"]})
        results = await asyncio.gather(*[fetch_category(c) for c in cats])
        included: dict[str, dict] = {}
        cat_pools: dict[str, list[str]] = {}
        cat_seen: dict[str, int] = {}
        base: dict[str, dict] = {}
        for c, (sol, inc, seen) in zip(cats, results):
            included.update(inc)
            cat_seen[c] = seen
            cat_pools[c] = []
            for p in sol:
                a = p["attributes"]["address"]
                cat_pools[c].append(a)
                base.setdefault(a, p)
        multi = await fetch_multi(list(base))
        # narrative membership (with excludes applied in list order)
        membership: dict[str, set[str]] = {}
        for n in NARRATIVES:
            s = {a for c in n["categories"] for a in cat_pools.get(c, [])}
            for ex in n.get("exclude", []):
                s -= membership.get(ex, set())
            membership[n["id"]] = s
        now = time.time()
        pools: dict[str, dict] = {}
        for a, p in base.items():
            rel = p.get("relationships", {})
            m = multi.get(a, {})
            attrs = {**p["attributes"], **m}
            bt = included.get(rel.get("base_token", {}).get("data", {}).get("id", ""), {})
            qt = included.get(rel.get("quote_token", {}).get("data", {}).get("id", ""), {})
            tx = attrs.get("transactions") or {}
            pools[a] = {
                "address": a,
                "name": attrs.get("name"),
                "dex": rel.get("dex", {}).get("data", {}).get("id"),
                "base": {"address": bt.get("address"), "symbol": bt.get("symbol"), "name": bt.get("name"),
                         "image": bt.get("image_url"), "coingecko_coin_id": bt.get("coingecko_coin_id")},
                "quote_symbol": qt.get("symbol"),
                "reserve_usd": f(attrs.get("reserve_in_usd")) or 0.0,
                "fdv_usd": f(attrs.get("fdv_usd")),
                "market_cap_usd": f(attrs.get("market_cap_usd")),
                "price_usd": f(attrs.get("base_token_price_usd")),
                "change": {w: f((attrs.get("price_change_percentage") or {}).get(w)) for w in WINDOWS},
                "volume": {w: f((attrs.get("volume_usd") or {}).get(w)) for w in WINDOWS},
                "buys": {w: (tx.get(w) or {}).get("buys") for w in WINDOWS},
                "sells": {w: (tx.get(w) or {}).get("sells") for w in WINDOWS},
                "traders_h24": (tx.get("h24") or {}).get("unique_traders"),
                "created": attrs.get("pool_created_at"),
                "age_h": age_hours(attrs.get("pool_created_at"), now),
                "has_windows": bool(m),
            }
            if pools[a]["volume"]["h24"] is None:
                pools[a]["volume"]["h24"] = f(p["attributes"].get("h24_volume_usd"))
        _snapshot = {
            "_t": time.time(), "as_of": now_iso(), "pools": pools, "membership": membership,
            "categories": {c: {"solana_pools": len(cat_pools[c]), "pools_seen_all_chains": cat_seen[c]} for c in cats},
            "build_seconds": round(time.time() - t0, 2), "upstream_calls": _stats["upstream_calls"] - calls0,
        }
        return _snapshot


async def cg_categories() -> dict[str, dict]:
    data = await cg("/coins/categories", None, ttl=900, optional=True) or []
    return {c["id"]: c for c in data if isinstance(c, dict) and c.get("id")}


# ------------------------------------------------------------ analytics ----
def is_narrative_pool(p: dict) -> bool:
    return bool(p["base"]["address"]) and p["base"]["address"] not in QUOTE_MINTS


def reserve_inflated(p: dict) -> bool:
    """Reported reserve that cannot be real depth: worth more than 2x the token's FDV,
    or a $1M+ reserve worth 90%+ of the token's whole FDV. Shown, but not counted."""
    fdv, r = p["fdv_usd"], p["reserve_usd"]
    if not fdv or r < DRAINED_RESERVE:
        return False
    return r > 2 * fdv or (r >= RESERVE_FDV_MIN_USD and r > RESERVE_FDV_MAX * fdv)


def qualifies(p: dict, floor: float) -> bool:
    return is_narrative_pool(p) and not reserve_inflated(p) and (floor <= 0 or p["reserve_usd"] >= floor)


def pool_flags(p: dict, floor: float) -> list[str]:
    fl = []
    r, v = p["reserve_usd"], p["volume"]["h24"] or 0
    if reserve_inflated(p):
        fl.append("reserve≈fdv")
    if r < DRAINED_RESERVE:
        fl.append("near-empty")
    elif r < floor:
        fl.append("below-floor")
    if r > 0 and v / r > 50:
        fl.append("high-churn")
    if p["age_h"] is not None and p["age_h"] < 24:
        fl.append("new")
    return fl


def token_rows(pool_list: list[dict]) -> list[dict]:
    """Group qualified pools by token; price change comes from the deepest pool."""
    by: dict[str, list[dict]] = {}
    for p in pool_list:
        by.setdefault(p["base"]["address"], []).append(p)
    rows = []
    for mint, ps in by.items():
        top = max(ps, key=lambda x: x["reserve_usd"])
        rows.append({
            "mint": mint, "symbol": top["base"]["symbol"], "name": top["base"]["name"], "image": top["base"]["image"],
            "coingecko_coin_id": top["base"]["coingecko_coin_id"],
            "change": top["change"], "price_usd": top["price_usd"],
            "volume": {w: sum(x["volume"][w] or 0 for x in ps) for w in WINDOWS},
            "liquidity_usd": sum(x["reserve_usd"] for x in ps),
            "fdv_usd": top["fdv_usd"], "pools": len(ps), "top_pool": top["address"],
            "top_dex": top["dex"], "age_h": top["age_h"],
        })
    rows.sort(key=lambda r: -(r["volume"]["h24"] or 0))
    return rows


def narrative_metrics(n: dict, snap: dict, floor: float) -> dict:
    allp = [snap["pools"][a] for a in snap["membership"][n["id"]]]
    allp = [p for p in allp if is_narrative_pool(p)]
    q = [p for p in allp if qualifies(p, floor)]
    toks = token_rows(q)
    out: dict[str, Any] = {"id": n["id"], "label": n["label"], "group": n["group"],
                           "pools_tracked": len(allp), "pools_qualified": len(q), "tokens": len(toks)}
    for w in WINDOWS:
        # a pool younger than the window reports its change since launch, so it sits out that window
        chg = [(t["change"][w], t["liquidity_usd"]) for t in toks
               if t["change"][w] is not None and (t["age_h"] is None or t["age_h"] >= WINDOW_HOURS[w])]
        vals = [c for c, _ in chg]
        buys = sum(p["buys"][w] or 0 for p in q)
        sells = sum(p["sells"][w] or 0 for p in q)
        out[w] = {
            "perf_liq": wgeo(chg),
            "perf_tokens": len(chg),
            "perf_median": statistics.median(vals) if vals else None,
            "breadth": (sum(1 for v in vals if v > 0) / len(vals) * 100) if vals else None,
            "volume": sum(p["volume"][w] or 0 for p in q),
            "txns": buys + sells,
            "buy_share": (buys / (buys + sells) * 100) if (buys + sells) else None,
        }
    raw24 = sum(p["volume"]["h24"] or 0 for p in allp)
    drained = [p for p in allp if p["reserve_usd"] < DRAINED_RESERVE]
    out["raw_volume_h24"] = raw24
    out["near_empty_volume_h24"] = sum(p["volume"]["h24"] or 0 for p in drained)
    out["near_empty_share"] = (out["near_empty_volume_h24"] / raw24 * 100) if raw24 else None
    out["near_empty_pools"] = len(drained)
    infl = [p for p in allp if reserve_inflated(p)]
    out["inflated_pools"] = len(infl)
    out["inflated_reserve_usd"] = sum(p["reserve_usd"] for p in infl)
    out["liquidity_usd"] = sum(p["reserve_usd"] for p in q)
    lead = toks[0] if toks else None
    out["leader"] = {"symbol": lead["symbol"], "image": lead["image"], "change_h24": lead["change"]["h24"],
                     "volume_h24": lead["volume"]["h24"]} if lead else None
    return out


def add_rotation(rows: list[dict], snap: dict, floor: float) -> dict:
    """Share of tracked Solana meme volume per window (distinct pools), and the 1h/6h vs 24h shift."""
    union = {a for n in NARRATIVES for a in snap["membership"][n["id"]]}
    up = [snap["pools"][a] for a in union]
    up = [p for p in up if qualifies(p, floor)]
    totals = {w: sum(p["volume"][w] or 0 for p in up) for w in WINDOWS}
    for r in rows:
        for w in WINDOWS:
            r[w]["share"] = (r[w]["volume"] / totals[w] * 100) if totals[w] else None
        s24 = r["h24"]["share"]
        r["rotation_h1_pp"] = (r["h1"]["share"] - s24) if (r["h1"]["share"] is not None and s24 is not None) else None
        r["rotation_h6_pp"] = (r["h6"]["share"] - s24) if (r["h6"]["share"] is not None and s24 is not None) else None
    return {"pools": len(up), "volume": totals,
            "tokens": len({p["base"]["address"] for p in up})}


# ---------------------------------------------------------------- routes ----
def _floor(v: float) -> float:
    return float(min(FLOORS, key=lambda x: abs(x - v)))


@app.get("/api/health")
async def health() -> dict:
    return {"ok": True, "key_configured": bool(API_KEY), "network": NETWORK,
            "cache": _stats, "snapshot_as_of": (_snapshot or {}).get("as_of")}


@app.get("/api/narratives")
async def narratives() -> dict:
    return {"narratives": [{k: n.get(k) for k in ("id", "label", "group", "categories", "cg_category", "exclude")} for n in NARRATIVES],
            "floors": FLOORS, "default_floor": DEFAULT_FLOOR, "windows": WINDOWS}


@app.get("/api/heatmap")
async def heatmap(floor: float = Query(DEFAULT_FLOOR, ge=0, le=1_000_000)) -> JSONResponse:
    if not API_KEY:
        return _no_key()
    floor = _floor(floor)
    snap, cats = await asyncio.gather(snapshot(), cg_categories())
    rows = [narrative_metrics(n, snap, floor) for n in NARRATIVES]
    totals = add_rotation(rows, snap, floor)
    for r, n in zip(rows, NARRATIVES):
        c = cats.get(n.get("cg_category") or "")
        r["cg_category"] = ({"id": c["id"], "name": c.get("name"), "market_cap": c.get("market_cap"),
                             "market_cap_change_24h": c.get("market_cap_change_24h"), "volume_24h": c.get("volume_24h"),
                             "top_3_coins": c.get("top_3_coins") or []} if c else None)
    sm = cats.get("solana-meme-coins")
    return JSONResponse({
        "as_of": snap["as_of"], "floor": floor, "network": NETWORK, "rows": rows, "totals": totals,
        "solana_meme_category": ({"name": sm.get("name"), "market_cap": sm.get("market_cap"),
                                  "market_cap_change_24h": sm.get("market_cap_change_24h"),
                                  "volume_24h": sm.get("volume_24h")} if sm else None),
        "meta": {"pools_per_category": PAGES_PER_CATEGORY * 20, "categories": len(snap["categories"]),
                 "pools_in_snapshot": len(snap["pools"]), "build_seconds": snap["build_seconds"],
                 "upstream_calls_for_snapshot": snap["upstream_calls"], "near_empty_reserve_usd": DRAINED_RESERVE,
                 "reserve_fdv_max": RESERVE_FDV_MAX,
                 "inflated_pools": sum(1 for p in snap["pools"].values() if is_narrative_pool(p) and reserve_inflated(p))},
    })


@app.get("/api/narrative/{nid}")
async def narrative(nid: str, floor: float = Query(DEFAULT_FLOOR, ge=0, le=1_000_000)) -> JSONResponse:
    if not API_KEY:
        return _no_key()
    n = NARR_BY_ID.get(nid)
    if not n:
        return JSONResponse({"error": "unknown_narrative", "message": "No such narrative."}, status_code=404)
    floor = _floor(floor)
    snap = await snapshot()
    allp = [p for p in (snap["pools"][a] for a in snap["membership"][nid]) if is_narrative_pool(p)]
    q = [p for p in allp if qualifies(p, floor)]
    toks = token_rows(q)[:25]
    pools = sorted(q, key=lambda p: -(p["volume"]["h24"] or 0))[:25]
    empty = sorted([p for p in allp if p["reserve_usd"] < DRAINED_RESERVE or reserve_inflated(p)], key=lambda p: -(p["volume"]["h24"] or 0))[:10]
    def pl(p: dict) -> dict:
        return {**{k: p[k] for k in ("address", "name", "dex", "reserve_usd", "fdv_usd", "change", "volume", "buys", "sells", "traders_h24", "created", "age_h")},
                "symbol": p["base"]["symbol"], "image": p["base"]["image"], "flags": pool_flags(p, floor)}
    return JSONResponse({
        "as_of": snap["as_of"], "floor": floor, "narrative": {k: n.get(k) for k in ("id", "label", "group", "categories", "exclude")},
        "metrics": narrative_metrics(n, snap, floor),
        "categories": {c: snap["categories"].get(c) for c in n["categories"]},
        "tokens": toks, "pools": [pl(p) for p in pools], "near_empty": [pl(p) for p in empty],
    })


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(ROOT / "static" / "index.html")


app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
