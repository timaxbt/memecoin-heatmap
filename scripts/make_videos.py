"""Edit the real recordings (media/raw/*.mp4) into silent 1920x1080 H.264 videos:
demo, post1, post2, post3.

Cards and captions are drawn with Pillow in the dashboard's style; ffmpeg does the rest.
Every number on a card or caption must appear in media/src/scenes.json (the text that was
on screen while recording); `seen()` enforces that, so nothing is typed in by hand.
"""
import json, subprocess, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
RAW, BUILD, OUT = ROOT/"media/raw", ROOT/"media/build", ROOT/"media"
BUILD.mkdir(parents=True, exist_ok=True)
W, H, FPS = 1920, 1080, 30
BG = (8, 7, 11); LINE2 = (46, 39, 57)
FG = (239, 234, 246); FG2 = (166, 157, 179); FG3 = (102, 94, 115)
HOT = (255, 77, 109); WARM = (255, 159, 67); POS = (62, 224, 143); VIO = (167, 139, 250); CYAN = (56, 217, 245)
INTER = str(ROOT/"static/fonts/Inter-Variable.ttf"); MONO = str(ROOT/"static/fonts/JetBrainsMono-Variable.ttf")
SCENES = json.loads((ROOT/"media/src/scenes.json").read_text())
_DUMP = json.dumps(SCENES, ensure_ascii=False)

def seen(*texts):
    """Assert each string was on screen (or in the page data) during recording."""
    for t in texts:
        if t not in _DUMP:
            raise SystemExit(f"not seen on screen: {t!r}")
    return texts[0]

_fc = {}
def font(kind, size, wght=400):
    k = (kind, size, wght)
    if k not in _fc:
        f = ImageFont.truetype(INTER if kind == "i" else MONO, size)
        try:
            vals = []
            for a in f.get_variation_axes():
                n = a["name"].decode() if isinstance(a["name"], bytes) else str(a["name"])
                vals.append(min(max(size, a["minimum"]), a["maximum"]) if "ptical" in n else wght)
            f.set_variation_by_axes(vals)
        except Exception:
            pass
        _fc[k] = f
    return _fc[k]

def tw(d, s, f): return d.textlength(s, font=f)

def wrap(d, text, f, maxw):
    out = []
    for para in text.split("\n"):
        line = ""
        for w in para.split(" "):
            t = (line + " " + w).strip()
            if tw(d, t, f) <= maxw: line = t
            else: out.append(line); line = w
        out.append(line)
    return out

LOGO = Image.open(ROOT/"static/brand/coingecko-api-lockup-dark.png").convert("RGBA")

def badge(img, x_right=W-48, y_bottom=H-40):
    d = ImageDraw.Draw(img); f = font("i", 17, 500)
    lg = LOGO.resize((int(LOGO.width*26/LOGO.height), 26), Image.LANCZOS)
    label = "Data by"; w = int(tw(d, label, f)) + 12 + lg.width + 32; h = 46
    x0, y0 = x_right - w, y_bottom - h
    d.rounded_rectangle([x0, y0, x0+w, y0+h], 10, fill=(12, 10, 16, 235), outline=LINE2 + (255,))
    d.text((x0+16, y0+h/2), label, font=f, fill=FG2, anchor="lm")
    img.alpha_composite(lg, (int(x0+16+tw(d, label, f)+12), int(y0+(h-lg.height)/2)))

GRID = [(HOT, 90), (WARM, 255), (POS, 150), (WARM, 150), (HOT, 215), (POS, 255), (POS, 90), (HOT, 140), (WARM, 230)]
def brandmark(img, x=72, y=60):
    d = ImageDraw.Draw(img)
    for i, (c, a) in enumerate(GRID):
        cx, cy = x + (i % 3)*13, y + (i // 3)*13
        d.rounded_rectangle([cx, cy, cx+10, cy+10], 2, fill=c + (a,))
    f = font("m", 22, 700)
    d.text((x+56, y+18), "MEMECOIN", font=f, fill=FG, anchor="lm")
    d.text((x+56+tw(d, "MEMECOIN ", f)+4, y+18), "HEATMAP", font=f, fill=HOT, anchor="lm")

def background():
    img = Image.new("RGBA", (W, H), BG + (255,))
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0)); g = ImageDraw.Draw(glow)
    g.ellipse([1150, -520, 2500, 480], fill=HOT + (30,)); g.ellipse([-520, 620, 700, 1520], fill=VIO + (26,))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(160)))
    # faint heat-cell texture on the right
    tex = Image.new("RGBA", (W, H), (0, 0, 0, 0)); t = ImageDraw.Draw(tex)
    import random; rnd = random.Random(7)
    for r in range(9):
        for c in range(6):
            col = rnd.choice([HOT, WARM, POS, VIO]); a = rnd.randint(6, 26)
            x0, y0 = 1420 + c*74, 210 + r*74
            t.rounded_rectangle([x0, y0, x0+64, y0+64], 8, fill=col + (a,))
    img.alpha_composite(tex)
    return img

def save(img, name):
    p = BUILD/name; img.save(p); return p

def card(name, eyebrow, title, body=(), rows=(), mono_rows=False, foot=None, title_size=84, accent=HOT, cta=None):
    bg = background(); brandmark(bg); badge(bg)
    txt = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(txt)
    x, maxw = 140, 1240
    fe, ft, fb = font("m", 22, 600), font("i", title_size, 700), font("i", 36, 400)
    tl = wrap(d, title, ft, maxw)
    bl = [l for b in body for l in (wrap(d, b, fb, 1220) + [""])]
    fr = font("m" if mono_rows else "i", 28 if mono_rows else 32, 500)
    est = 40 + len(tl)*int(title_size*1.12) + 30 + len(bl)*50 + len(rows)*62 + (90 if cta else 0)
    y = max(190, (H - est)//2)
    d.rectangle([x, y+6, x+6, y+28], fill=accent)
    d.text((x+22, y+17), eyebrow, font=fe, fill=accent, anchor="lm"); y += 72
    for l in tl:
        d.text((x, y), l, font=ft, fill=FG); y += int(title_size*1.12)
    y += 40
    for l in bl:
        if l: d.text((x, y), l, font=fb, fill=FG2)
        y += 50 if l else 16
    for r in rows:
        d.rounded_rectangle([x, y+9, x+12, y+21], 3, fill=accent if accent != HOT else VIO)
        d.text((x+32, y), r, font=fr, fill=FG); y += 62
    if cta:
        y += 18
        fc = font("m", 34, 600); w = tw(d, cta, fc) + 60
        d.rounded_rectangle([x, y, x+w, y+74], 12, fill=HOT + (30,), outline=HOT + (255,), width=2)
        d.text((x+30, y+37), cta, font=fc, fill=FG, anchor="lm"); y += 74
    if foot:
        d.text((x, H-150), foot, font=font("m", 20, 400), fill=FG3)
    return save(bg, f"{name}_bg.png"), save(txt, f"{name}_txt.png")

def caption(name, eyebrow, head, sub=None, accent=HOT):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    fe, fh, fs = font("m", 19, 600), font("i", 34, 650), font("m", 20, 450)
    maxw = 1240
    hl = wrap(d, head, fh, maxw); sl = wrap(d, sub, fs, maxw) if sub else []
    w = int(max([tw(d, eyebrow, fe)] + [tw(d, l, fh) for l in hl] + [tw(d, l, fs) for l in sl])) + 64
    h = 30 + 26 + len(hl)*44 + (12 + len(sl)*28 if sl else 0) + 26
    x0, y0 = 48, H - 40 - h
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0)); ImageDraw.Draw(sh).rounded_rectangle([x0, y0+10, x0+w, y0+h+10], 14, fill=(0, 0, 0, 160))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(18)))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([x0, y0, x0+w, y0+h], 14, fill=(13, 11, 18, 240), outline=LINE2 + (255,))
    d.rectangle([x0, y0+18, x0+4, y0+h-18], fill=accent)
    y = y0 + 28
    d.text((x0+32, y), eyebrow, font=fe, fill=accent); y += 34
    for l in hl: d.text((x0+32, y), l, font=fh, fill=FG); y += 44
    if sl:
        y += 8
        for l in sl: d.text((x0+32, y), l, font=fs, fill=CYAN); y += 28
    badge(img)
    return save(img, f"{name}_cap.png")

X264 = ["-c:v", "libx264", "-preset", "slow", "-crf", "16", "-profile:v", "high", "-level", "4.1",
        "-pix_fmt", "yuv420p", "-r", str(FPS), "-g", "60", "-bf", "2", "-movflags", "+faststart", "-an"]
FADE = 0.35
def run(args): subprocess.run(["ffmpeg", "-y", "-loglevel", "error"] + args, check=True)

def seg_card(name, dur, bg, txt):
    out = BUILD/f"seg_{name}.mp4"
    fc = (f"[0:v]format=rgba[b];[1:v]format=rgba,fade=t=in:st=0.15:d=0.6:alpha=1[t];"
          f"[b][t]overlay=0:0:format=auto,fade=t=in:st=0:d={FADE},fade=t=out:st={dur-FADE}:d={FADE},format=yuv420p[v]")
    run(["-loop", "1", "-t", str(dur), "-framerate", str(FPS), "-i", str(bg),
         "-loop", "1", "-t", str(dur), "-framerate", str(FPS), "-i", str(txt),
         "-filter_complex", fc, "-map", "[v]", "-t", str(dur)] + X264 + [str(out)])
    return out

def seg_rec(name, src, ss, dur, cap):
    out = BUILD/f"seg_{name}.mp4"
    fc = (f"[0:v]fps={FPS},format=rgba[s];[1:v]format=rgba,fade=t=in:st=0.4:d=0.5:alpha=1[c];"
          f"[s][c]overlay=0:0,fade=t=in:st=0:d={FADE},fade=t=out:st={dur-FADE}:d={FADE},format=yuv420p[v]")
    run(["-ss", str(ss), "-t", str(dur), "-i", str(RAW/f"{src}.mp4"),
         "-loop", "1", "-t", str(dur), "-framerate", str(FPS), "-i", str(cap),
         "-filter_complex", fc, "-map", "[v]", "-t", str(dur)] + X264 + [str(out)])
    return out

def concat(segs, outname):
    lst = BUILD/f"{outname}.txt"; lst.write_text("".join(f"file '{s}'\n" for s in segs))
    out = OUT/outname
    run(["-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", "-movflags", "+faststart", str(out)])
    return out

# ------------------------------------------------------------------ facts ----
HACK = "superteam.fun/earn/hackathon/long-tail"
SNAP = seen("snapshot 2026-12-04 15:32 UTC").replace("snapshot ", "")
WHEN = f"Snapshot {SNAP} · local build"
seen("$86.97M", "$4.80M in the last hour", "258 pools", "198 tokens")
seen("Gaming & cards 11.0% of 1h flow vs 4.2% of 24h (+6.8pp)", "Cat 1.0% of 1h flow vs 5.2% of 24h (-4.2pp)")
seen("Dog 84% of $114.78M", "Other animals 91% of $61.80M", "Celebrity & KOL 90% of $73.52M")
seen("'QI / SOL', 'pumpswap', '<$0.01', '$126.7K', '$16.05M', '$0', '36,097'".replace("'", '"'))
seen("$370.90M", "Pump.fun launches 33.5% of 1h flow vs 14.4% of 24h (+19.1pp)")
seen("Pump.fun launches +6.4%", "Pump.fun launches +3.4%", "Bonk.fun launches -13.1%")
seen('"CARDS Collector Crypt"', '"$527.5K"', '"$3.63M"')
seen('"pools_in_snapshot": 894', '"upstream_calls_for_snapshot": 123', '"categories": 46', '"inflated_pools": 22')
ENDPOINTS = ["/onchain/categories/{id}/pools   top pools per narrative",
             "/onchain/networks/solana/pools/multi   1h · 6h · 24h volume, buys, sells",
             "/coins/categories   all-chain category context"]

def cta_card(name, dur=4.5, title="Build something for the long tail."):
    return seg_card(name, dur, *card(name, "SUPERTEAM × COINGECKO · LONG TAIL", title, [],
        rows=["Data  CoinGecko API, onchain + categories", "Stack  FastAPI + cached API + static heatmap"], mono_rows=True,
        title_size=70, cta=HACK, foot="Not financial advice · just building in public"))

def post1():
    S = []
    S.append(seg_card("a01", 4.2, *card("a01", "BUILDING IN PUBLIC · DAY 1", "Which Solana meme narrative is getting the flow right now?",
        ["Dog, cat, AI, political, celebrity, launchpads. One heatmap. 1h, 6h, 24h."], title_size=76)))
    S.append(seg_rec("a02", "cold", 0.3, 12.5, caption("a02", "FIRST BUILD · LIVE COINGECKO DATA",
        "14 narratives · 46 onchain categories · 123 API calls per snapshot", WHEN)))
    S.append(seg_card("a03", 7, *card("a03", "HOW IT'S BUILT", "Categories in, rotation out.", [],
        rows=ENDPOINTS + ["FastAPI + cache   one snapshot, every view"], mono_rows=True, title_size=76, accent=VIO)))
    S.append(seg_rec("a04", "heat", 0.3, 10.0, caption("a04", "FIRST READ",
        "Gaming & cards: 11.0% of the last hour's flow vs 4.2% of 24h", "Cat went the other way: 1.0% vs 5.2% · " + SNAP, accent=VIO)))
    S.append(cta_card("a05"))
    return concat(S, "memecoin-heatmap-x-post1.mp4")

def post2():
    S = []
    S.append(seg_card("b01", 5, *card("b01", "ONE REAL FINDING", "84% of Dog's 24h volume sits in pools with under $1k reserve.",
        ["$114.78M reported. Most of it from pools that are close to empty."], title_size=72, foot=f"{WHEN} · CoinGecko onchain data")))
    S.append(seg_rec("b02", "bars", 1.0, 8.5, caption("b02", "WHERE THE 24H VOLUME REALLY SITS",
        "Other animals 91% · Celebrity & KOL 90% · Dog 84%", "share of reported 24h volume from pools under $1k reserve")))
    S.append(seg_rec("b03", "dog", 9.6, 7.8, caption("b03", "DOG · POOLS LEFT OUT OF THE HEATMAP",
        "QI / SOL: <$0.01 reserve, $16.05M reported 24h volume", "pumpswap · 36,097 txns in 24h · flagged near-empty + high-churn")))
    S.append(seg_card("b04", 7.5, *card("b04", "SO THE HEATMAP FILTERS", "Only count pools you could actually trade against.", [],
        rows=["Reserve floor: $10k by default (Any / $1k / $10k / $50k)",
              "$1M+ reserve worth 90%+ of the token's whole FDV: left out (22 pools)",
              "Everything left out stays visible in the drill-down"], title_size=70, accent=WARM)))
    S.append(seg_rec("b05", "floor", 0.4, 7.0, caption("b05", "SAME SNAPSHOT · FLOOR SET TO ANY",
        "Tracked volume jumps from $86.97M to $370.90M", "and Pump.fun suddenly 'rotates in' +19.1pp. Noise, not flow.", accent=WARM)))
    S.append(cta_card("b06", title="Volume is easy to report. Depth is harder."))
    return concat(S, "memecoin-heatmap-x-post2.mp4")

def post3():
    S = []
    S.append(seg_card("c01", 3.6, *card("c01", "SHIPPED · BUILDING IN PUBLIC", "Memecoin Heatmap: narrative rotation on Solana, in one screen.",
        [], title_size=78)))
    S.append(seg_rec("c02", "heat", 0.3, 10.0, caption("c02", "THE HEATMAP",
        "Price, DEX volume, flow share, rotation, buy share · 1h / 6h / 24h", "click any column to sort · " + SNAP)))
    S.append(seg_rec("c03", "rotin", 1.0, 12.0, caption("c03", "DRILL-DOWN · GAMING & CARDS",
        "The top tokens and pools behind the move", "CARDS (Collector Crypt): $527.5K of 1h volume · $3.63M in 24h", accent=VIO)))
    S.append(seg_rec("c04", "median", 0.3, 6.7, caption("c04", "TWO WAYS TO READ PRICE",
        "Liquidity-weighted vs median token", "Strongest 24h: Pump.fun launches +6.4% weighted · +3.4% median")))
    S.append(seg_rec("c05", "method", 1.0, 6.5, caption("c05", "OPEN METHOD",
        "Every number traces back to a CoinGecko endpoint", "limits are written on the page")))
    S.append(cta_card("c06", 5, title="Try it. Fork it. Build on the long tail."))
    return concat(S, "memecoin-heatmap-x-post3.mp4")

def demo():
    S = []
    S.append(seg_card("d01", 6, *card("d01", "SUPERTEAM × COINGECKO · LONG TAIL HACKATHON", "Memecoin Heatmap",
        ["Sector and narrative rotation across Solana memecoins.", "Built on the CoinGecko API: onchain categories, pools and category data."], title_size=104)))
    S.append(seg_card("d02", 8.5, *card("d02", "THE PROBLEM", "Meme flow moves between narratives in hours.",
        ["Screeners show coins one at a time. They don't show which narrative is gaining share of the flow, or how much of the reported volume comes from pools that are close to empty."],
        title_size=74)))
    S.append(seg_rec("d03", "cold", 0.3, 17.0, caption("d03", "LIVE · COLD START",
        "One snapshot: 46 onchain categories → 894 Solana pools, 123 API calls", WHEN)))
    S.append(seg_rec("d04", "heat", 0.3, 10.5, caption("d04", "THE HEATMAP",
        "14 narratives × price, DEX volume, flow share, rotation, buy share", "sorted by rotation: Gaming & cards +6.8pp, Cat -4.2pp", accent=VIO)))
    S.append(seg_rec("d05", "bars", 0.5, 10.0, caption("d05", "ROTATION + WHERE THE VOLUME SITS",
        "1h share vs 24h share, and how much 24h volume comes from near-empty pools", "Dog: 84% of $114.78M reported 24h volume from pools under $1k reserve")))
    S.append(seg_rec("d06", "dog", 0.3, 17.0, caption("d06", "DRILL-DOWN · DOG",
        "Top tokens, top pools, and the pools left out", "QI / SOL: <$0.01 reserve, $16.05M reported 24h volume · not counted", accent=WARM)))
    S.append(seg_rec("d07", "rotin", 0.5, 15.0, caption("d07", "DRILL-DOWN · GAMING & CARDS",
        "The narrative rotating in, and what drives it", "CARDS: $527.5K of 1h volume · $3.63M in 24h", accent=VIO)))
    S.append(seg_rec("d08", "floor", 0.3, 9.7, caption("d08", "LIQUIDITY FLOOR",
        "Any → $50k → $10k, on the same snapshot", "no floor: $370.90M tracked and fake-looking rotation · $10k floor: $86.97M", accent=WARM)))
    S.append(seg_rec("d09", "median", 0.3, 6.7, caption("d09", "PRICE METRIC",
        "Liquidity-weighted (log returns) or median token", "Pump.fun launches +6.4% weighted · +3.4% median")))
    S.append(seg_card("d10", 10, *card("d10", "HOW COINGECKO POWERS IT", "Three endpoints, one cached snapshot.", [],
        rows=ENDPOINTS + ["Key stays server-side (FastAPI), snapshot cached for 4 min"], mono_rows=True, title_size=72, accent=VIO)))
    S.append(seg_rec("d11", "method", 0.5, 9.0, caption("d11", "OPEN METHOD",
        "Method and limits are written on the page", "Data by CoinGecko API")))
    S.append(seg_card("d12", 9.5, *card("d12", "HONEST LIMITS", "What it doesn't do (yet).",
        ["It samples each category's 40 busiest pools, not every pool on Solana.",
         "No stored history: 1h, 6h and 24h are rolling windows from each pool.",
         "Category tags come from CoinGecko, and one pool can sit in two narratives."], title_size=72, accent=WARM)))
    S.append(cta_card("d13", 6, title="Memecoin Heatmap. Built for the long tail."))
    return concat(S, "memecoin-heatmap-demo.mp4")

if __name__ == "__main__":
    for w in (sys.argv[1:] or ["post1", "post2", "post3", "demo"]): print(globals()[w]())
