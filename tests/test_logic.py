"""Offline tests for the narrative maths (no network, no key)."""
from app import main


def pool(addr, mint="Mint1111111111111111111111111111111", reserve=50_000.0, fdv=1_000_000.0,
         ch=(1.0, 2.0, 3.0), vol=(100.0, 600.0, 2_400.0), buys=(1, 6, 24), sells=(1, 4, 16)):
    W = main.WINDOWS
    return {"address": addr, "name": "X / SOL", "dex": "raydium",
            "base": {"address": mint, "symbol": "X", "name": "X", "image": None, "coingecko_coin_id": None},
            "quote_symbol": "SOL", "reserve_usd": reserve, "fdv_usd": fdv, "market_cap_usd": None, "price_usd": 1.0,
            "change": dict(zip(W, ch)), "volume": dict(zip(W, vol)), "buys": dict(zip(W, buys)),
            "sells": dict(zip(W, sells)), "traders_h24": 10, "created": None, "age_h": 100.0, "has_windows": True}


def test_wmean():
    assert main.wmean([(10, 1), (0, 3)]) == 2.5
    assert main.wmean([]) is None


def test_reserve_inflated():
    assert main.reserve_inflated(pool("a", reserve=950_000_000, fdv=1_000_000_000))
    assert main.reserve_inflated(pool("b", reserve=50_000, fdv=10_000))         # > 2x FDV
    assert not main.reserve_inflated(pool("c", reserve=30_000, fdv=40_000))     # small fresh pool, plausible
    assert not main.reserve_inflated(pool("d", reserve=3_000_000, fdv=130_000_000))


def test_quote_side_tokens_are_skipped():
    p = pool("a", mint="So11111111111111111111111111111111111111112")
    assert not main.is_narrative_pool(p)


def test_narrative_metrics_and_rotation():
    snap = {"pools": {
        "a": pool("a", mint="M1aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", reserve=100_000, ch=(10, 10, 10), vol=(300, 600, 1000)),
        "b": pool("b", mint="M2bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", reserve=300_000, ch=(-10, -10, -10), vol=(100, 600, 3000)),
        "c": pool("c", mint="M3ccccccccccccccccccccccccccccccccc", reserve=500, vol=(0, 0, 9000)),   # near-empty
    }, "membership": {n["id"]: set() for n in main.NARRATIVES}}
    snap["membership"]["dog"] = {"a", "c"}
    snap["membership"]["cat"] = {"b"}
    rows = [main.narrative_metrics(n, snap, 10_000) for n in main.NARRATIVES]
    tot = main.add_rotation(rows, snap, 10_000)
    dog = next(r for r in rows if r["id"] == "dog")
    cat = next(r for r in rows if r["id"] == "cat")
    assert dog["pools_qualified"] == 1 and dog["pools_tracked"] == 2
    assert dog["near_empty_share"] == 90.0
    assert tot["volume"]["h1"] == 400 and tot["volume"]["h24"] == 4000
    assert dog["h1"]["share"] == 75.0 and dog["h24"]["share"] == 25.0
    assert dog["rotation_h1_pp"] == 50.0 and cat["rotation_h1_pp"] == -50.0
    assert dog["h24"]["perf_liq"] == 10 and cat["h24"]["breadth"] == 0


def test_wgeo_damps_outliers():
    v = main.wgeo([(2317.5, 1), (0.0, 99)])
    assert 3 < v < 4          # arithmetic mean would be +23%
    assert abs(main.wgeo([(10, 1)]) - 10) < 1e-9
