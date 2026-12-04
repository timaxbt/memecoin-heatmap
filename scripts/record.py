"""Record the real running app (Chrome DevTools screencast), segment by segment.

Each segment -> JPEG frames with real timestamps -> 30 fps H.264 clip in media/raw/.
Nothing is mocked: every frame is the live app answering with real CoinGecko data.
Also writes media/src/scenes.json with the text that was actually on screen
(KPIs, heatmap rows, bars, drill-down tables, snapshot time) so the video cards
and the post drafts only quote numbers that were visible.

Run the server with MH_SNAPSHOT_TTL=7200 so every segment shows the same snapshot.
usage: python scripts/record.py [base_url] [segments,comma,separated]
segments: cold heat bars dog floor median rotin method
"""
import asyncio, base64, json, subprocess, sys, time
from pathlib import Path
from playwright.async_api import async_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8796"
ONLY = set(sys.argv[2].split(",")) if len(sys.argv) > 2 and sys.argv[2] else None
ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "media" / "raw"; SRC = ROOT / "media" / "src"
RAW.mkdir(parents=True, exist_ok=True); SRC.mkdir(parents=True, exist_ok=True)
SCENES = json.loads((SRC / "scenes.json").read_text()) if (SRC / "scenes.json").exists() else {}

CURSOR_JS = """
document.addEventListener('DOMContentLoaded', () => {
  if (document.getElementById('__cur')) return;
  const c = document.createElement('div'); c.id='__cur';
  Object.assign(c.style,{position:'fixed',left:'0',top:'0',width:'22px',height:'22px',margin:'-11px 0 0 -11px',
    borderRadius:'50%',border:'2px solid rgba(239,234,246,.85)',background:'rgba(255,77,109,.22)',
    boxShadow:'0 0 0 6px rgba(255,77,109,.08)',pointerEvents:'none',zIndex:99999,transition:'opacity .3s',opacity:'0'});
  document.documentElement.appendChild(c);
  addEventListener('mousemove', e => { c.style.opacity='1'; c.style.transform=`translate(${e.clientX}px,${e.clientY}px)`; }, true);
});
"""
SCROLL_JS = """
async ([sel, offset, ms]) => {
  const el = typeof sel === 'number' ? null : document.querySelector(sel);
  const start = scrollY;
  let target = el ? (start + el.getBoundingClientRect().top - offset) : sel;
  target = Math.max(0, Math.min(target, document.documentElement.scrollHeight - innerHeight));
  const t0 = performance.now();
  const ease = t => t < .5 ? 4*t*t*t : 1 - Math.pow(-2*t+2, 3)/2;
  await new Promise(res => { const step = now => { const t = Math.min(1,(now-t0)/ms);
    scrollTo(0, start + (target-start)*ease(t)); t < 1 ? requestAnimationFrame(step) : res(); }; requestAnimationFrame(step); });
}
"""
HIDE = "html{scrollbar-width:none}::-webkit-scrollbar{display:none}"
SPOT_CSS = {
  "rot": "#heat td:nth-child(15) div,#heat th[data-k='rot_h1']{outline:2px solid #a78bfa;outline-offset:1px}",
  "empty": "#heat td:nth-child(19) div{outline:2px solid #ff4d6d;outline-offset:1px}",
  "share": "#heat td:nth-child(11) div,#heat td:nth-child(12) div,#heat td:nth-child(13) div{outline:1px solid rgba(167,139,250,.9)}",
}


async def center(page, sel, nth=0):
    return await page.evaluate("""([s,n]) => { const e=document.querySelectorAll(s)[n]; if(!e) return null;
      const r=e.getBoundingClientRect(); return [r.left+r.width/2, r.top+r.height/2]; }""", [sel, nth])

async def hover(page, sel, nth=0, steps=30, dx=0, dy=0):
    c = await center(page, sel, nth)
    if c: await page.mouse.move(c[0] + dx, c[1] + dy, steps=steps)

async def click(page, sel, nth=0, steps=28):
    c = await center(page, sel, nth)
    if c and not (60 < c[1] < 1020):   # bring it into view with a smooth scroll first
        await page.evaluate(SCROLL_JS, [f"{sel}", 420, 1100]); await page.wait_for_timeout(250)
    await hover(page, sel, nth, steps); await page.wait_for_timeout(260)
    await page.mouse.down(); await page.wait_for_timeout(70); await page.mouse.up()

async def scroll(page, sel, offset=24, ms=1400):
    await page.evaluate(SCROLL_JS, [sel, offset, ms])

async def heat_ready(page, timeout=90000):
    await page.wait_for_selector("#heat tbody tr[data-id]", timeout=timeout); await page.wait_for_timeout(400)

async def drill_ready(page, timeout=30000):
    await page.wait_for_function("document.querySelector('#d-tokens') && document.querySelector('#d-tokens').rows.length > 1", timeout=timeout)
    await page.wait_for_timeout(400)

async def spot(page, name, on=True):
    await page.evaluate("""([id, css, on]) => { let s=document.getElementById('__spot_'+id);
      if(!on){ if(s) s.remove(); return; } if(!s){ s=document.createElement('style'); s.id='__spot_'+id; document.head.appendChild(s);} s.textContent=css; }""",
      [name, SPOT_CSS.get(name, ""), on])

async def snap(page, label):
    d = await page.evaluate("""() => {
      const T = e => (e && e.innerText || '').replace(/\\s+/g,' ').trim();
      const rows = s => [...document.querySelectorAll(s)].map(r => [...r.children].map(T));
      return {asof: T(document.querySelector('#asof')), url: location.href,
        floor: T(document.querySelector('#floor .on')), perf: T(document.querySelector('#perf .on')),
        kpis: [...document.querySelectorAll('.kpi')].map(T),
        heat: rows('#heat tbody tr'),
        rot: [...document.querySelectorAll('#rot .row')].map(T), empty: [...document.querySelectorAll('#empty .row')].map(T),
        drill: document.querySelector('#drill.hidden') ? null : {title: T(document.querySelector('#d-title')), sub: T(document.querySelector('#d-sub')),
          stats: [...document.querySelectorAll('#d-stats .st')].map(T), cats: [...document.querySelectorAll('#d-cats .chip')].map(T),
          tokens: rows('#d-tokens tr').slice(1), pools: rows('#d-pools tr').slice(1), left_out: rows('#d-empty tr').slice(1)},
        data: (typeof state !== 'undefined' && state.data) ? {as_of: state.data.as_of, totals: state.data.totals, meta: state.data.meta,
          rows: state.data.rows.map(r => ({id:r.id,label:r.label,tokens:r.tokens,h1:r.h1,h6:r.h6,h24:r.h24,rot:r.rotation_h1_pp,
            ne:r.near_empty_share,raw:r.raw_volume_h24,infl:r.inflated_pools,leader:r.leader&&r.leader.symbol}))} : null};
    }""")
    SCENES[label] = d
    (SRC / "scenes.json").write_text(json.dumps(SCENES, indent=1))


class Rec:
    def __init__(self, page): self.page = page
    async def start(self, name):
        self.name, self.frames = name, []
        self.cdp = await self.page.context.new_cdp_session(self.page)
        def on(p):
            self.frames.append((p["metadata"]["timestamp"], p["data"]))
            asyncio.ensure_future(self.cdp.send("Page.screencastFrameAck", {"sessionId": p["sessionId"]}))
        self.cdp.on("Page.screencastFrame", on)
        self.t0 = time.time()
        await self.cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 95, "maxWidth": 1920, "maxHeight": 1080, "everyNthFrame": 1})
    async def stop(self):
        t1 = time.time()
        await self.cdp.send("Page.stopScreencast"); await asyncio.sleep(0.2)
        d = RAW / self.name; d.mkdir(exist_ok=True)
        for f in d.glob("*.jpg"): f.unlink()
        fr = sorted(self.frames)
        lines = ["ffconcat version 1.0"]
        for i, (ts, data) in enumerate(fr):
            p = d / f"{i:05d}.jpg"; p.write_bytes(base64.b64decode(data))
            nxt = fr[i + 1][0] if i + 1 < len(fr) else t1
            start = max(ts, self.t0) if i == 0 else ts
            lines += [f"file '{p.name}'", f"duration {max(0.001, nxt - start):.4f}"]
        lines.append(f"file '{(len(fr)-1):05d}.jpg'")
        (d / "list.ffconcat").write_text("\n".join(lines) + "\n")
        out = RAW / f"{self.name}.mp4"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(d / "list.ffconcat"),
                        "-vf", "fps=30,scale=1920:1080:flags=lanczos,format=yuv420p", "-c:v", "libx264", "-crf", "14", "-preset", "medium",
                        "-t", f"{t1 - self.t0:.3f}", str(out)], check=True)
        print(f"{self.name}: {len(fr)} frames over {t1 - self.t0:.1f}s", flush=True)


def want(s): return ONLY is None or s in ONLY


ZOOM = "1.15"   # closer framing for X; main column (1640px) still fits in 1920

async def fresh(page, path="/"):
    await page.goto(BASE + path, wait_until="domcontentloaded")
    await page.add_style_tag(content=HIDE + "body{zoom:" + ZOOM + "}")
    await heat_ready(page); await scroll(page, 0, ms=10)
    await page.mouse.move(1500, 640); await page.wait_for_timeout(700)


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(channel="chrome")
        ctx = await b.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
        await ctx.add_init_script(CURSOR_JS)
        page = await ctx.new_page()
        r = Rec(page)

        if want("cold"):   # first load of a cold server: the snapshot is built on camera
            await page.goto("about:blank")
            await r.start("cold")
            await page.goto(BASE + "/", wait_until="domcontentloaded")
            await page.add_style_tag(content=HIDE)
            await page.mouse.move(960, 700, steps=10)
            await heat_ready(page)
            await page.wait_for_timeout(1500)
            for i in range(5):
                await hover(page, ".kpi", i, steps=18); await page.wait_for_timeout(650)
            await hover(page, "#heat th.grp", 1, steps=24); await page.wait_for_timeout(900)
            await hover(page, "#heat th.grp", 2, steps=24); await page.wait_for_timeout(900)
            await hover(page, "#heat th.grp", 3, steps=24); await page.wait_for_timeout(900)
            await hover(page, "#heat th.grp", 4, steps=24); await page.wait_for_timeout(1200)
            await r.stop(); await snap(page, "cold")

        if want("heat"):
            await fresh(page)
            await r.start("heat")
            await page.wait_for_timeout(600)
            await spot(page, "share"); await hover(page, "#heat tbody tr", 0, dx=380, steps=30); await page.wait_for_timeout(1600)
            await spot(page, "share", False)
            await click(page, "#heat th[data-k='rot_h1']"); await page.wait_for_timeout(900)
            await spot(page, "rot"); await page.wait_for_timeout(1800)
            await hover(page, "#heat tbody tr td.name", 0, steps=24); await page.wait_for_timeout(1400)
            await hover(page, "#heat tbody tr td.name", 1, steps=14); await page.wait_for_timeout(1200)
            await hover(page, "#heat tbody tr td.name", 2, steps=14); await page.wait_for_timeout(1400)
            await spot(page, "rot", False)
            await r.stop(); await snap(page, "heat")

        if want("bars"):
            await fresh(page)
            await r.start("bars")
            await page.wait_for_timeout(500)
            await scroll(page, "#rot-panel", 120, ms=1500); await page.wait_for_timeout(500)
            await hover(page, "#rot .row", 0, steps=26); await page.wait_for_timeout(1600)
            await hover(page, "#empty .row", 0, steps=30); await page.wait_for_timeout(1500)
            await hover(page, "#empty .row", 1, steps=12); await page.wait_for_timeout(900)
            await hover(page, "#empty .row", 2, steps=12); await page.wait_for_timeout(900)
            await hover(page, "#empty .row", 4, steps=12); await page.wait_for_timeout(1800)
            await r.stop(); await snap(page, "bars")

        if want("dog"):
            await fresh(page)
            await r.start("dog")
            await page.wait_for_timeout(500)
            await spot(page, "empty"); await hover(page, "#heat tr[data-id='dog'] td.cell", 12, steps=30); await page.wait_for_timeout(1700)
            await spot(page, "empty", False)
            await click(page, "#heat tr[data-id='dog'] td.name"); await drill_ready(page); await page.wait_for_timeout(1200)
            await hover(page, "#d-stats .st", 2, steps=24); await page.wait_for_timeout(1300)
            await scroll(page, "#d-tokens", 160, ms=1500); await page.wait_for_timeout(1500)
            await scroll(page, "#d-empty", 200, ms=1800); await page.wait_for_timeout(500)
            await page.evaluate("document.querySelector('#d-empty tr:nth-child(2)') && document.querySelector('#d-empty tr:nth-child(2)').classList.add('spot')")
            await hover(page, "#d-empty tr", 1, steps=30, dx=-200); await page.wait_for_timeout(1300)
            await hover(page, "#d-empty tr td", 4, steps=20); await page.wait_for_timeout(2600)
            await r.stop(); await snap(page, "dog")
            await page.evaluate("document.querySelectorAll('.spot').forEach(e=>e.classList.remove('spot'))")

        if want("floor"):
            await fresh(page)
            await r.start("floor")
            await page.wait_for_timeout(500)
            await click(page, "#floor button[data-v='0']"); await page.wait_for_timeout(2600)
            await snap(page, "floor_any")
            await click(page, "#floor button[data-v='50000']"); await page.wait_for_timeout(2600)
            await snap(page, "floor_50k")
            await click(page, "#floor button[data-v='10000']"); await page.wait_for_timeout(2200)
            await r.stop(); await snap(page, "floor_10k")

        if want("median"):
            await fresh(page)
            await r.start("median")
            await page.wait_for_timeout(400)
            await hover(page, ".kpi", 3, steps=26); await page.wait_for_timeout(1200)
            await click(page, "#perf button[data-v='perf_median']"); await page.wait_for_timeout(1000)
            await hover(page, ".kpi", 3, steps=20); await page.wait_for_timeout(1400)
            await hover(page, "#heat th.grp", 1, steps=22); await page.wait_for_timeout(1400)
            await r.stop(); await snap(page, "median")
            await click(page, "#perf button[data-v='perf_liq']"); await page.wait_for_timeout(500)

        if want("rotin"):
            await fresh(page)
            top = await page.evaluate("[...state.data.rows].filter(r=>r.rotation_h1_pp!=null).sort((a,b)=>b.rotation_h1_pp-a.rotation_h1_pp)[0].id")
            await r.start("rotin")
            await page.wait_for_timeout(400)
            await hover(page, ".kpi", 1, steps=26); await page.wait_for_timeout(1300)
            await click(page, f"#heat tr[data-id='{top}'] td.name"); await drill_ready(page); await page.wait_for_timeout(1300)
            await hover(page, "#d-stats .st", 0, steps=22); await page.wait_for_timeout(1000)
            await scroll(page, "#d-tokens", 160, ms=1500); await page.wait_for_timeout(400)
            await hover(page, "#d-tokens tr", 1, steps=26, dx=-300); await page.wait_for_timeout(1600)
            await scroll(page, "#d-pools", 180, ms=1500); await page.wait_for_timeout(400)
            await hover(page, "#d-pools tr", 1, steps=26, dx=-200); await page.wait_for_timeout(2000)
            await r.stop(); await snap(page, "rotin")

        if want("method"):
            await fresh(page)
            await r.start("method")
            await page.wait_for_timeout(300)
            await scroll(page, ".method", 140, ms=2200); await page.wait_for_timeout(1500)
            await hover(page, ".method li", 1, steps=26, dx=-300); await page.wait_for_timeout(1500)
            await scroll(page, 99999, 0, ms=1500); await hover(page, "footer .credit", steps=26); await page.wait_for_timeout(2200)
            await r.stop(); await snap(page, "method")
        await b.close()

asyncio.run(main())
