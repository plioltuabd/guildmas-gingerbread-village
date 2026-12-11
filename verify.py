import json
import math
import os
from pathlib import Path
import subprocess

root = Path(__file__).resolve().parent
url = (root / "index.html").as_uri()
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
    if not packet["success"]:
        raise AssertionError(packet)
    return packet["data"]["result"]

def reset():
    run("open", "about:blank", quiet=True)
    run("open", url, quiet=True)

def active():
    return js("document.activeElement.getAttribute('href') || document.activeElement.id")

def landing(id):
    if not js("location.hash") == f"#{id}":
        raise AssertionError(id)
    if not active() == id:
        raise AssertionError((id, active()))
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
        if not len(pixels) == pixels_w * pixels_h * 3:
            raise AssertionError
        sx, sy = pixels_w / width, pixels_h / height
        for box in boxes:
            fg = luminance(box["color"])
            minimum = math.inf
            for left, top, right, bottom in box["rects"]:
                if not (0 <= left < right <= width and 0 <= top < bottom <= height):
                    raise AssertionError
                for y in range(math.floor(top * sy), math.ceil(bottom * sy)):
                    for x in range(math.floor(left * sx), math.ceil(right * sx)):
                        index = 3 * (y * pixels_w + x)
                        bg = luminance(pixels[index:index+3])
                        minimum = min(minimum, (max(fg, bg) + 0.05) / (min(fg, bg) + 0.05))
            if not (math.isfinite(minimum) and minimum >= 4.5):
                raise AssertionError((box["selector"], minimum))
            print(f"PASS {mode}: contrast for {box['selector']} ≥ {math.floor(minimum*100)/100:.2f}:1 over rendered text bounds", flush=True)
    finally:
        js("[...document.querySelectorAll('.hero .eyebrow, .hero h1, .hero .lede')].map(el=>el.style.removeProperty('visibility'))")

def verify(mode, prefix):
    global session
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
        if not state["headings"] == [name for name, _ in locations]:
            raise AssertionError
        if not (state["renderedCards"] and state["stylesheets"] == 1 and state["scripts"] == 0):
            raise AssertionError
        if not state["width"] == state["scrollWidth"]:
            raise AssertionError
        if not ("Chrome/" in state["ua"] or "Chromium/" in state["ua"] or (mode == "mobile" and state["touch"] > 0)):
            raise AssertionError
        if not state["columns"] == (3 if mode == "desktop" else 1):
            raise AssertionError
        if mode == "mobile":
            if not ("Pixel 9" in state["ua"] and state["width"] <= 430):
                raise AssertionError
        run("screenshot", "--full", str(root / f"{mode}.png"))
        check_hero_contrast(mode, state["width"], state["height"])
        print(run("snapshot", quiet=True), flush=True)

        press("Tab")
        if not active() == "#main-content":
            raise AssertionError
        focus = js("""(() => {
          const e = document.activeElement, r = e.getBoundingClientRect(), s = getComputedStyle(e);
          return {visible: r.top>=0 && r.left>=0 && r.bottom<=innerHeight, outlined: s.outlineStyle!=='none' && parseFloat(s.outlineWidth)>0};
        })()""")
        if not (focus["visible"] and focus["outlined"]):
            raise AssertionError(focus)
        press("Enter")
        if not (js("location.hash") == "#main-content" and active() == "main-content"):
            raise AssertionError
        print(f"PASS {mode}: Tab reveals visible skip link; Enter focuses main", flush=True)

        for count, (name, id) in enumerate(locations, start=2):
            reset()
            press("Tab", count)
            if not active() == f"#{id}":
                raise AssertionError((name, active()))
            if count == 3:
                press("Shift+Tab")
                if not active() == "#bakery":
                    raise AssertionError
                press("Tab")
                if not active() == "#lantern-lane":
                    raise AssertionError
            if not js("document.activeElement.matches(':focus-visible')"):
                raise AssertionError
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
            if not (narrow["width"] == narrow["scrollWidth"] == 320 and narrow["columns"] == 1):
                raise AssertionError(narrow)
            print("PASS mobile: 320 CSS pixels, one column and no horizontal overflow", flush=True)

        reset()
        if js("matchMedia('(prefers-reduced-motion: reduce)').matches"):
            raise AssertionError
        standard_scroll = js("getComputedStyle(document.documentElement).scrollBehavior")
        run("set", "media", "light", "reduced-motion", quiet=True)
        if not js("matchMedia('(prefers-reduced-motion: reduce)').matches"):
            raise AssertionError
        motion = js("""({
          scroll: getComputedStyle(document.documentElement).scrollBehavior,
          animations: document.getAnimations().filter(a => {
            const t = a.effect?.getTiming();
            return t && (t.duration > 1 || t.iterations > 1);
          }).length
        })""")
        if not motion == {"scroll": "auto", "animations": 0}:
            raise AssertionError(motion)
        print(f"PASS {mode}: reduced motion matches, scroll={standard_scroll} \u2192 auto; no active animations >1 ms or repeating", flush=True)
        run("errors", "--json")
        run("a11y", "--tags", "wcag2a,wcag2aa,wcag21a,wcag21aa")
    finally:
        run("close", quiet=True)

def main():
    prefix = os.environ.get("AGENT_BROWSER_SESSION") or subprocess.check_output(
        ["agent-browser", "session", "id", "--scope", "worktree", "--prefix", "guildmas"],
        text=True,
        cwd=root,
    ).strip()
    for mode in ("desktop", "mobile"):
        verify(mode, prefix)

if __name__ == "__main__":
    main()
