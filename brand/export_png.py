import sys
from pathlib import Path
from playwright.sync_api import sync_playwright
src, dst = Path(sys.argv[1]), Path(sys.argv[2])
dst.mkdir(parents=True, exist_ok=True)
jobs = [("app-icon.svg", 512, 512, "icon-512.png", None), ("app-icon.svg", 192, 192, "icon-192.png", None),
        ("app-icon.svg", 180, 180, "apple-touch-icon.png", None), ("favicon.svg", 32, 32, "favicon-32.png", None),
        ("fallbruecke-logo-tagline.svg", 1600, None, "fallbruecke-logo-tagline.png", None),
        ("fallbruecke-logo.svg", 1600, None, "fallbruecke-logo.png", None),
        ("fallbruecke-logo-dark.svg", 1600, None, "fallbruecke-logo-dark.png", None)]
with sync_playwright() as p:
    b = p.chromium.launch()
    for f, w, h, name, _ in jobs:
        pg = b.new_page(viewport={"width": w, "height": h or 600})
        svg = (src / f).read_text().replace("<svg ", "<svg style='width:100%;height:auto;display:block' ", 1)
        pg.set_content(f"<html><body style='margin:0;background:transparent'><div id=x style='width:{w}px'>{svg}</div></body></html>")
        pg.locator("#x").screenshot(path=str(dst / name), omit_background=True)
        pg.close()
    b.close()
print(sorted(x.name for x in dst.iterdir()))
