import json
import math
import os
from pathlib import Path
import subprocess

root = Path(__file__).resolve().parent
url = (root / "index.html").as_uri()
prefix = os.environ.get("AGENT_BROWSER_SESSION") or subprocess.check_output(
    ["agent-browser", "session", "id", "--scope", "worktree", "--prefix", "guildmas"],
    text=True,
    cwd=root,
).strip()
locations = (("Bakery", "bakery"), ("Lantern Lane", "lantern-lane"), ("Post Office", "post-office"))

def run(*args, quiet=False):
    proc = subprocess.run(
        ["agent-browser", "--session", session, *args],
        cwd=root, text=True, capture_output=True, timeout=40,
    )
    if proc.returncode:
        raise RuntimeError(f"{args}: {proc.stdout.strip()} {proc.stderr.strip()}")
    if not quiet:
        print(proc.stdout.strip(), flush=True)
    return proc.stdout.strip()

def js(expression):
    packet = json.loads(run("--json", "eval", expression, quiet=True))
    assert packet["success"], packet
    return packet["data"]["result"]

def reset():
    run("open", "about:blank", quiet=True)
    run("open", url, quiet=True)

def active():
    return js("document.activeElement.getAttribute('href') || document.activeElement.id")

def landing(id):
    assert js("location.hash") == f"#{id}", id
    assert active() == id, (id, active())
    return run("wait", "--fn", f"""(() => {{
      const r = document.querySelector('#{id} h3').getBoundingClientRect();
      return r.top >= 0 && r.bottom <= innerHeight;
    }})()""", quiet=True)

def shape():
    return js("""({
      width: innerWidth, height: innerHeight,
      scrollWidth: document.documentElement.scrollWidth,
      touch: navigator.maxTouchPoints,
      columns: getComputedStyle(document.querySelector('.location-grid')).gridTemplateColumns.split(' ').length,
      ua: navigator.userAgent,
      headings: [...document.querySelectorAll('article h3')].map(e=>e.textContent.trim()),
      renderedCards: [...document.querySelectorAll('article')].every(e=>e.offsetWidth>0&&e.offsetHeight>0),
      stylesheets: document.styleSheets.length, scripts: document.scripts.length
    })""")

def press(key, count=1):
    for _ in range(count):
        run("press", key, quiet=True)

def luminance(rgb):
    def linear(channel):
        value = channel / 255
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
    return sum(weight * linear(channel) for weight, channel in zip((0.2126, 0.7152, 0.0722), rgb))

def check_hero_contrast(mode, width, height):
    # Sample the actual gradient and decorations under each range without painting its text.
    boxes = js("""['.hero .eyebrow', '.hero h1', '.hero .lede'].map(selector => {
      const el = document.querySelector(selector);
      const range = document.createRange();
      range.selectNodeContents(el);
      const color = getComputedStyle(el).color.match(/[0-9]+/g).map(Number);
      const rects = [...range.getClientRects()].map(r => [r.left, r.top, r.right, r.bottom]);
      el.style.visibility = 'hidden';
      return {selector, color, rects};
    })""")
    backdrop = root / f"{mode}-contrast-background.png"
    try:
        run("screenshot", str(backdrop), quiet=True)
        pixels_w, pixels_h = map(int, subprocess.check_output(
            ["convert", str(backdrop), "-format", "%w %h", "info:"], text=True
        ).split())
        pixels = subprocess.check_output([
            "convert", str(backdrop), "-alpha", "off", "-colorspace", "sRGB", "-depth", "8", "rgb:-"
        ])
        assert len(pixels) == pixels_w * pixels_h * 3
        sx, sy = pixels_w / width, pixels_h / height
        for box in boxes:
            fg = luminance(box["color"])
            minimum = math.inf
            for left, top, right, bottom in box["rects"]:
                assert 0 <= left < right <= width and 0 <= top < bottom <= height
                for y in range(math.floor(top * sy), math.ceil(bottom * sy)):
                    for x in range(math.floor(left * sx), math.ceil(right * sx)):
                        index = 3 * (y * pixels_w + x)
                        bg = luminance(pixels[index:index+3])
                        minimum = min(minimum, (max(fg, bg) + 0.05) / (min(fg, bg) + 0.05))
            assert math.isfinite(minimum) and minimum >= 4.5, (box["selector"], minimum)
            print(f"PASS {mode}: contrast for {box['selector']} ≥ {math.floor(minimum*100)/100:.2f}:1 over rendered text bounds", flush=True)
    finally:
        js("[...document.querySelectorAll('.hero .eyebrow, .hero h1, .hero .lede')].map(el=>el.style.removeProperty('visibility'))")

for mode in ("desktop", "mobile"):
    session = prefix + "-gingerbread-" + mode
    try:
        reset()
        if mode == "desktop":
            run("set", "viewport", "1440", "900", quiet=True)
        else:
            run("set", "device", "Pixel 9", quiet=True)
        reset()
        state = shape()
        print(f"[{mode}] {json.dumps(state)}", flush=True)
        assert state["headings"] == [name for name, _ in locations]
        assert state["renderedCards"] and state["stylesheets"] == 1 and state["scripts"] == 0
        assert state["width"] == state["scrollWidth"]
        assert "Chrome/" in state["ua"] or "Chromium/" in state["ua"] or (mode == "mobile" and state["touch"] > 0)
        assert state["columns"] == (3 if mode == "desktop" else 1)
        if mode == "mobile":
            assert "Pixel 9" in state["ua"] and state["width"] <= 430
        run("screenshot", "--full", str(root / f"{mode}.png"))
        check_hero_contrast(mode, state["width"], state["height"])
        print(run("snapshot", quiet=True), flush=True)

        press("Tab")
        assert active() == "#main-content"
        focus = js("""(() => {
          const e = document.activeElement, r = e.getBoundingClientRect(), s = getComputedStyle(e);
          return {visible: r.top>=0 && r.left>=0 && r.bottom<=innerHeight, outlined: s.outlineStyle!=='none' && parseFloat(s.outlineWidth)>0};
        })()""")
        assert focus["visible"] and focus["outlined"], focus
        press("Enter")
        assert js("location.hash") == "#main-content" and active() == "main-content"
        print(f"PASS {mode}: Tab reveals visible skip link; Enter focuses main", flush=True)

        for count, (name, id) in enumerate(locations, start=2):
            reset()
            press("Tab", count)
            assert active() == f"#{id}", (name, active())
            if count == 3:
                press("Shift+Tab")
                assert active() == "#bakery"
                press("Tab")
                assert active() == "#lantern-lane"
            assert js("document.activeElement.matches(':focus-visible')")
            press("Enter")
            landing(id)
            print(f"PASS {mode}: keyboard activates {name}, focuses its card, and brings heading into view", flush=True)
        print(f"PASS {mode}: forward and reverse Tab order", flush=True)

        if mode == "mobile":
            for name, id in locations:
                reset()
                run("find", "role", "link", "click", "--name", name, quiet=True)
                landing(id)
                print(f"PASS mobile: pointer activates {name}", flush=True)
            run("set", "viewport", "320", "680", quiet=True)
            narrow = shape()
            assert narrow["width"] == narrow["scrollWidth"] == 320 and narrow["columns"] == 1, narrow
            print("PASS mobile: 320 CSS pixels, one column and no horizontal overflow", flush=True)

        reset()
        assert not js("matchMedia('(prefers-reduced-motion: reduce)').matches")
        standard_scroll = js("getComputedStyle(document.documentElement).scrollBehavior")
        run("set", "media", "light", "reduced-motion", quiet=True)
        assert js("matchMedia('(prefers-reduced-motion: reduce)').matches")
        motion = js("""({
          scroll: getComputedStyle(document.documentElement).scrollBehavior,
          animations: document.getAnimations().filter(a => {
            const t = a.effect?.getTiming();
            return t && (t.duration > 1 || t.iterations > 1);
          }).length
        })""")
        assert motion == {"scroll": "auto", "animations": 0}, motion
        print(f"PASS {mode}: reduced motion matches, scroll={standard_scroll} \u2192 auto; no active animations >1 ms or repeating", flush=True)
        run("errors", "--json")
        run("a11y", "--tags", "wcag2a,wcag2aa,wcag21a,wcag21aa")
    finally:
        run("close", quiet=True)
