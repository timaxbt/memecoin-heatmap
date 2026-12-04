"""Quick full-page screenshot for visual QA: python scripts/shot.py URL out.png"""
import asyncio, sys
from playwright.async_api import async_playwright
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(channel="chrome")
        pg = await b.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
        await pg.goto(sys.argv[1]); await pg.wait_for_selector("#heat tbody tr[data-id]", timeout=60000)
        await pg.wait_for_timeout(2500)
        await pg.screenshot(path=sys.argv[2], full_page=True)
        await b.close()
asyncio.run(main())
