"""Drive the web app through the shed example, slowly, for a screen recording.

Opens Chrome on the live site with most of the shed example (examples/shed.csv) already filled
in, types the last piece and stock length, switches to CP-SAT, plans and walks through the
result. A drawn cursor follows every move and the page zooms in on what is happening, so the
recording needs no editing.

    uv run --with playwright python scripts/record_demo.py
    uv run --with playwright python scripts/record_demo.py --url http://localhost:5500 --no-zoom
    uv run --with playwright python scripts/record_demo.py --manual

With --manual it only types: you click each field yourself and it fills that field in, so a
recorder like Recordly sees real clicks and adds its own effects.

Uses the installed Google Chrome, so no Playwright browser download is needed.
"""

import argparse
import time
import urllib.request

from playwright.sync_api import Locator, Page, sync_playwright

SITE_URL = "https://timbercutoptimizer.onrender.com/"
API_URL = "https://timbercutopt.onrender.com"
VIEWPORT = {"width": 1280, "height": 800}

FIELDS = {"label": "Piece", "length": "Length", "quantity": "Qty", "section": "Section"}

# The shed example. The first rows and stock lengths are already on the page when the
# recording starts, so only the last row, the last stock length and the solver are entered.
PREFILLED_PIECES = [
    ("wall stud", "1950", "16", "47x100 C24"),
    ("nogging", "550", "12", "47x100 C24"),
]
TYPED_PIECE = ("rafter", "2150", "7", "47x150 C24")
PREFILLED_STOCKS = [2400, 3600, 4800]
TYPED_STOCK = "6000"
PREFILLED_SOLVER = "greedy"

TYPING_DELAY_MS = 105
MANUAL_TYPING_PAUSE_MS = 800
ZOOM_SECONDS = 0.9

# A cursor drawn into the page. Playwright moves an invisible mouse, so the recording would
# show no pointer without it. It hangs off <html>, not <body>, so the zoom on <body> doesn't
# move or scale it.
CURSOR_SCRIPT = """
() => {
  const cursor = document.createElement("div");
  cursor.id = "demo-cursor";
  cursor.innerHTML = `<svg width="22" height="22" viewBox="0 0 24 24">
    <path d="M4 2 L4 19 L8.5 14.5 L11.5 21 L14.5 19.7 L11.5 13.3 L18 13.3 Z"
          fill="#111" stroke="#fff" stroke-width="1.5" stroke-linejoin="round"/></svg>`;
  Object.assign(cursor.style, {
    position: "fixed", left: "0", top: "0", zIndex: "2147483647",
    pointerEvents: "none", transform: "translate(-200px, -200px)",
    filter: "drop-shadow(0 1px 2px rgba(0,0,0,.35))",
  });
  document.documentElement.append(cursor);
  document.addEventListener("mousemove", (event) => {
    cursor.style.transform = `translate(${event.clientX - 4}px, ${event.clientY - 2}px)`;
  }, true);

  const ring = (event) => {
    const dot = document.createElement("div");
    Object.assign(dot.style, {
      position: "fixed", left: `${event.clientX - 18}px`, top: `${event.clientY - 18}px`,
      width: "36px", height: "36px", borderRadius: "50%", zIndex: "2147483646",
      border: "2px solid rgba(0,0,0,.45)", pointerEvents: "none",
      transition: "transform .45s ease-out, opacity .45s ease-out",
    });
    document.documentElement.append(dot);
    requestAnimationFrame(() => {
      dot.style.transform = "scale(1.6)";
      dot.style.opacity = "0";
    });
    setTimeout(() => dot.remove(), 500);
  };
  document.addEventListener("mousedown", ring, true);

  const ease = `${ZOOM_SECONDS}s cubic-bezier(.45,0,.2,1)`;
  document.body.style.transformOrigin = "0 0";
  document.body.style.transition = `transform ${ease}`;
}
""".replace("ZOOM_SECONDS", str(ZOOM_SECONDS))


def wake_api(timeout: float = 120) -> None:
    """Ping the health endpoint until the free Render instance answers."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{API_URL}/api/health/", timeout=10) as response:
                if response.status == 200:
                    return
        except OSError:
            pass
        time.sleep(3)
    raise SystemExit("The API didn't wake up. Check the Render dashboard.")


class Demo:
    def __init__(self, page: Page, zoom: bool) -> None:
        self.page = page
        self.zoom_enabled = zoom
        self.mouse = (VIEWPORT["width"] / 2, VIEWPORT["height"] / 2)

    def pause(self, seconds: float) -> None:
        self.page.wait_for_timeout(seconds * 1000)

    def move_to(self, target: Locator) -> tuple[float, float]:
        box = target.bounding_box()
        if box is None:
            raise RuntimeError(f"{target} is not visible")
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        size = self.page.evaluate("() => [innerWidth, innerHeight]")
        if not (0 <= x <= size[0] and 0 <= y <= size[1]):
            raise RuntimeError(f"{target} is off-screen at ({x:.0f}, {y:.0f})")
        distance = ((x - self.mouse[0]) ** 2 + (y - self.mouse[1]) ** 2) ** 0.5
        self.page.mouse.move(x, y, steps=max(12, int(distance / 18)))
        self.mouse = (x, y)
        return x, y

    def click(self, target: Locator) -> None:
        self.move_to(target)
        self.pause(0.15)
        self.page.mouse.down()
        self.page.mouse.up()
        self.pause(0.25)

    def type_into(self, target: Locator, text: str) -> None:
        self.click(target)
        target.fill("")
        target.press_sequentially(text, delay=TYPING_DELAY_MS)
        self.pause(0.2)

    def zoom_to(self, target: Locator, scale: float) -> None:
        """Glide the view to centre target, scaled up by at most scale.

        Works like a camera: the scale is lowered until target fits, and the view never moves
        past what's on screen, so no empty space shows at the edges.
        """
        if not self.zoom_enabled:
            return
        target.evaluate(
            """(element, scale) => {
              const body = document.body;
              const vw = innerWidth, vh = innerHeight;
              // Measure the unzoomed layout, without a frame being painted in between.
              const previous = body.style.transform;
              const transition = body.style.transition;
              body.style.transition = "none";
              body.style.transform = "none";
              const box = element.getBoundingClientRect();
              const page = body.getBoundingClientRect();
              body.style.transform = previous;
              body.getBoundingClientRect();
              body.style.transition = transition;

              const s = Math.max(1, Math.min(scale, 0.92 * vw / box.width, 0.92 * vh / box.height));
              const cx = box.left + box.width / 2, cy = box.top + box.height / 2;
              const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
              // With origin 0 0, a point p lands at page.left + tx + (p - page.left) * s.
              const tx = clamp(vw / 2 - page.left - (cx - page.left) * s,
                               (vw - page.left) * (1 - s), page.left * (s - 1));
              const ty = clamp(vh / 2 - page.top - (cy - page.top) * s,
                               (vh - page.top) * (1 - s), page.top * (s - 1));
              body.style.transformOrigin = "0 0";
              body.style.transform = `translate(${tx}px, ${ty}px) scale(${s})`;
            }""",
            scale,
        )
        self.pause(ZOOM_SECONDS)

    def zoom_out(self) -> None:
        if not self.zoom_enabled:
            return
        self.page.evaluate(
            "() => { document.body.style.transform = 'translate(0px, 0px) scale(1)'; }"
        )
        self.pause(ZOOM_SECONDS)

    def scroll_to(self, target: Locator) -> None:
        target.evaluate(
            "(element) => element.scrollIntoView({behavior: 'smooth', block: 'center'})"
        )
        self.pause(1.2)


def prefill(page: Page) -> None:
    """Load the first rows, stock lengths and solver through the page's own saved cut list."""
    cut_list = {
        "pieces": [dict(zip(FIELDS, piece, strict=True)) for piece in PREFILLED_PIECES],
        "stocks": [{"length": length, "checked": True} for length in PREFILLED_STOCKS],
        "solver": PREFILLED_SOLVER,
    }
    page.evaluate(
        "(cutList) => localStorage.setItem('timbercut.cutlist', JSON.stringify(cutList))",
        cut_list,
    )
    page.reload(wait_until="networkidle")


def run(demo: Demo) -> None:
    page = demo.page
    add_piece = page.locator('.planner__actions [data-action="add-piece"]')

    page.mouse.move(*demo.mouse)
    demo.pause(1.5)

    demo.zoom_to(add_piece, 1.6)
    demo.click(add_piece)
    row = page.locator("[data-piece-row]").nth(len(PREFILLED_PIECES))
    demo.zoom_to(row, 1.6)
    for field, text in zip(FIELDS, TYPED_PIECE, strict=True):
        demo.type_into(row.locator(f'input[name="{field}"]'), text)
    row.locator('input[name="section"]').press("Escape")
    demo.pause(0.4)

    demo.zoom_to(page.locator(".addrow"), 1.6)
    demo.type_into(page.locator("#stock-add-input"), TYPED_STOCK)
    demo.click(page.locator('[data-action="add-stock"]'))
    demo.pause(0.8)

    thorough = page.locator('input[name="solver"][value="cp_sat"]')
    demo.zoom_to(thorough, 1.6)
    demo.click(thorough)
    demo.pause(0.8)
    demo.zoom_out()

    demo.click(page.locator("#plan-button"))
    page.locator("#results").wait_for(state="visible", timeout=30_000)
    demo.pause(1.5)

    demo.zoom_to(page.locator("#plan-headline"), 1.5)
    demo.pause(2)
    demo.zoom_out()

    demo.zoom_to(page.locator("#plan-sections"), 1.35)
    demo.move_to(page.locator("[data-board]").first)
    demo.pause(3)
    demo.zoom_out()

    ledger = page.locator(".ledger")
    demo.scroll_to(ledger)
    demo.zoom_to(ledger, 1.5)
    demo.move_to(page.locator("#total-waste"))
    demo.pause(3)
    demo.zoom_out()
    demo.pause(2)


def run_manual(page: Page) -> None:
    """Type the cut list, but leave every click to the person recording.

    Waits until a field is focused before typing its value, so the real mouse does the clicking
    and the recorder can add its own click and zoom effects.
    """

    def type_when_clicked(target: Locator, text: str, name: str) -> None:
        print(f"Click {name}.", flush=True)
        page.wait_for_function(
            "(element) => document.activeElement === element",
            arg=target.element_handle(),
            timeout=0,
        )
        page.wait_for_timeout(MANUAL_TYPING_PAUSE_MS)
        target.fill("")
        target.press_sequentially(text, delay=TYPING_DELAY_MS)

    print("Click Add piece.", flush=True)
    row_number = len(PREFILLED_PIECES) + 1
    row = page.locator("[data-piece-row]").nth(row_number - 1)
    row.wait_for(timeout=0)
    for field, text in zip(FIELDS, TYPED_PIECE, strict=True):
        target = row.locator(f'input[name="{field}"]')
        type_when_clicked(target, text, f"{FIELDS[field]} in row {row_number}")
    row.locator('input[name="section"]').press("Escape")

    type_when_clicked(page.locator("#stock-add-input"), TYPED_STOCK, "Add a length")
    print("Click Add.", flush=True)
    page.locator(f'input[name="stock_length"][value="{TYPED_STOCK}"]').wait_for(
        state="attached", timeout=0
    )

    print("Click Thorough.", flush=True)
    page.wait_for_function(
        '() => document.querySelector(\'input[name="solver"][value="cp_sat"]\').checked',
        timeout=0,
    )

    print("All typed. The rest is yours: Plan cuts, then show the result.", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default=SITE_URL, help="page to record (default: live site)")
    parser.add_argument("--no-zoom", action="store_true", help="don't zoom the page")
    parser.add_argument("--countdown", type=int, default=5, help="seconds before it starts")
    parser.add_argument(
        "--manual", action="store_true", help="only type; you do every click yourself"
    )
    parser.add_argument("--headless", action="store_true", help="run without a window (testing)")
    args = parser.parse_args()

    print("Waking the API...")
    wake_api()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            channel="chrome",
            headless=args.headless,
            args=[f"--window-size={VIEWPORT['width']},{VIEWPORT['height'] + 140}"],
            ignore_default_args=["--enable-automation"],
        )
        # no_viewport: the page fills the real window, so the recording is sharp at the
        # display's own scaling instead of an emulated size.
        context = browser.new_context(no_viewport=True)
        page = context.new_page()
        page.goto(args.url, wait_until="networkidle")
        prefill(page)

        if args.manual:
            print("Chrome is ready. Start recording, then click into the page.")
            run_manual(page)
        else:
            page.evaluate(CURSOR_SCRIPT)
            if not args.headless:
                input("Chrome is ready. Start recording it, then press Enter here... ")
            for second in range(args.countdown, 0, -1):
                print(f"Starting in {second}...", flush=True)
                time.sleep(1)
            run(Demo(page, zoom=not args.no_zoom))

        if not args.headless:
            input("Done. Stop recording, then press Enter to close Chrome... ")
        browser.close()


if __name__ == "__main__":
    main()
