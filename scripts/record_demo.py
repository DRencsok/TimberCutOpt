"""Drive the web app with real mouse clicks, for a screen recording.

The clicks go through Windows (SendInput), not through Playwright, so a recorder that listens
for the mouse, like Recordly, sees them as yours and adds its own zooms. There are two scenes:

    uv run --with playwright python scripts/record_demo.py readme
    uv run --with playwright python scripts/record_demo.py release

readme   types three pieces, plans them, scrolls down and exports both CSV files
release  imports examples/garden_house.csv, plans it, exports both CSV files and opens the
         print preview

1. Run it and wait for "Ready".
2. Record the whole screen, not the Chrome window: the file picker and the print preview are
   windows of their own.
3. Press F9 and leave the mouse alone. Moving it stops the demo.
4. Stop recording, then press F9 again to close Chrome.

Windows only. Uses the installed Google Chrome, so no Playwright browser download is needed.
"""

import argparse
import contextlib
import ctypes
import json
import tempfile
import time
import urllib.request
from collections.abc import Iterator
from ctypes import wintypes
from pathlib import Path

from playwright.sync_api import Locator, Page, sync_playwright

SITE_URL = "https://timbercutoptimizer.onrender.com/"
API_URL = "https://timbercutopt.onrender.com"
REPO = Path(__file__).resolve().parents[1]
CUT_LIST = Path("examples", "garden_house.csv")  # typed into the file picker, which opens in REPO
PIECE_ROWS = 15
TYPED_PIECES = [
    {"label": "wall stud", "length": "1950", "quantity": "16", "section": "47x100 C24"},
    {"label": "nogging", "length": "550", "quantity": "12", "section": "47x100 C24"},
    {"label": "rafter", "length": "2150", "quantity": "7", "section": "47x150 C24"},
]

MOUSE_SPEED = 1100  # screen pixels per second
MOUSE_TOLERANCE = 4  # further off than this, and somebody else moved the mouse
TYPING_DELAY = 0.06
PICKER_LAYOUT = 0.6  # seconds Windows needs to lay out the file picker


class DemoStopped(Exception):
    """The demo can't safely go on clicking."""


# Windows input **********************************************

user32 = ctypes.WinDLL("user32", use_last_error=True)

VK_BACK, VK_RETURN, VK_ESCAPE, VK_END, VK_F9 = 0x08, 0x0D, 0x1B, 0x23, 0x78
INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
MOUSE_MOVE, MOUSE_DOWN, MOUSE_UP, MOUSE_WHEEL, MOUSE_ABSOLUTE = 0x1, 0x2, 0x4, 0x800, 0x8000
KEY_UP, KEY_UNICODE = 0x2, 0x4
GA_ROOTOWNER = 3
SM_CXSCREEN, SM_CYSCREEN = 0, 1
PER_MONITOR_AWARE_V2 = -4
SW_HIDE = 0
GWL_EXSTYLE, WS_EX_LAYERED, LWA_ALPHA = -20, 0x80000, 0x2
SWP_NOSIZE, SWP_NOZORDER = 0x1, 0x4
TASKBAR_GET_STATE, TASKBAR_SET_STATE = 4, 10
TASKBAR_AUTO_HIDE = 1


class MouseInput(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class KeyboardInput(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class InputUnion(ctypes.Union):
    _fields_ = [("mi", MouseInput), ("ki", KeyboardInput)]


class Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", InputUnion)]


class AppBarData(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uCallbackMessage", wintypes.UINT),
        ("uEdge", wintypes.UINT),
        ("rc", wintypes.RECT),
        ("lParam", wintypes.LPARAM),
    ]


EnumChildProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

user32.EnumChildWindows.argtypes = [wintypes.HWND, EnumChildProc, wintypes.LPARAM]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
user32.SetLayeredWindowAttributes.argtypes = [
    wintypes.HWND,
    wintypes.COLORREF,
    wintypes.BYTE,
    wintypes.DWORD,
]
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT]
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
user32.GetForegroundWindow.restype = wintypes.HWND
user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowW.restype = wintypes.HWND
user32.SetProcessDpiAwarenessContext.argtypes = [wintypes.HANDLE]
user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(Input), ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short


def send(event: Input) -> None:
    if user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(Input)) != 1:
        raise DemoStopped("Windows refused the input.")


def send_mouse(flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> None:
    mouse = MouseInput(dx, dy, data & 0xFFFFFFFF, flags, 0, 0)
    send(Input(INPUT_MOUSE, InputUnion(mi=mouse)))


def send_key(key: int = 0, char: int = 0) -> None:
    flags = KEY_UNICODE if char else 0
    for up in (0, KEY_UP):
        send(Input(INPUT_KEYBOARD, InputUnion(ki=KeyboardInput(key, char, flags | up, 0, 0))))


def mouse_position() -> tuple[int, int]:
    point = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


def set_mouse(x: float, y: float) -> None:
    """Move the mouse to a screen pixel. SendInput counts 0 to 65535 across the main screen."""
    width, height = user32.GetSystemMetrics(SM_CXSCREEN), user32.GetSystemMetrics(SM_CYSCREEN)
    send_mouse(
        MOUSE_MOVE | MOUSE_ABSOLUTE,
        round((x + 0.5) * 65536 / width),
        round((y + 0.5) * 65536 / height),
    )


def center_window(window: int) -> None:
    rect = wintypes.RECT()
    user32.GetWindowRect(window, ctypes.byref(rect))
    x = (user32.GetSystemMetrics(SM_CXSCREEN) - (rect.right - rect.left)) // 2
    y = (user32.GetSystemMetrics(SM_CYSCREEN) - (rect.bottom - rect.top)) // 2
    user32.SetWindowPos(window, None, x, y, 0, 0, SWP_NOSIZE | SWP_NOZORDER)


def set_opacity(window: int, alpha: int) -> None:
    style = user32.GetWindowLongW(window, GWL_EXSTYLE)
    user32.SetWindowLongW(window, GWL_EXSTYLE, style | WS_EX_LAYERED)
    user32.SetLayeredWindowAttributes(window, 0, alpha, LWA_ALPHA)


def hide_folder_tree(dialog: int) -> None:
    """Hide the sidebar of a file picker, which lists personal folders."""
    trees = []

    def visit(child: int, _: int) -> bool:
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(child, name, 64)
        if name.value == "SysTreeView32":
            trees.append(child)
        return True

    user32.EnumChildWindows(dialog, EnumChildProc(visit), 0)
    for tree in trees:
        user32.ShowWindow(tree, SW_HIDE)
    if not trees:
        raise DemoStopped("Can't find the file picker's sidebar to hide it.")


@contextlib.contextmanager
def hidden_taskbar() -> Iterator[None]:
    """Let the taskbar hide itself during the demo, then put the setting back."""
    shell32 = ctypes.WinDLL("shell32")
    bar = AppBarData(cbSize=ctypes.sizeof(AppBarData))
    before = shell32.SHAppBarMessage(TASKBAR_GET_STATE, ctypes.byref(bar))
    try:
        bar.lParam = before | TASKBAR_AUTO_HIDE
        shell32.SHAppBarMessage(TASKBAR_SET_STATE, ctypes.byref(bar))
        time.sleep(1)
        yield
    finally:
        bar.lParam = before
        shell32.SHAppBarMessage(TASKBAR_SET_STATE, ctypes.byref(bar))


def wait_for_f9() -> None:
    # Not zero means down now or pressed since the last call, so a quick tap counts too.
    # The first call forgets earlier presses.
    user32.GetAsyncKeyState(VK_F9)
    while not user32.GetAsyncKeyState(VK_F9):
        time.sleep(0.02)
    while user32.GetAsyncKeyState(VK_F9) & 0x8000:
        time.sleep(0.02)


# The demo ***************************************************


class Demo:
    def __init__(self, page: Page) -> None:
        self.page = page
        self.window = self._find_window()
        self.scale = page.evaluate("devicePixelRatio")
        self.mouse = mouse_position()
        self.origin = self._find_origin()

    def _find_window(self) -> int:
        """Find this Chrome window by giving the page a title no other window has."""
        title = f"cutopt-demo-{time.time_ns()}"
        original = self.page.title()
        self.page.evaluate("(title) => { document.title = title; }", title)
        try:
            for _ in range(50):
                window = user32.FindWindowW(None, f"{title} - Google Chrome")
                if window:
                    return window
                time.sleep(0.1)
        finally:
            self.page.evaluate("(title) => { document.title = title; }", original)
        raise DemoStopped("Can't find the Chrome window.")

    def _find_origin(self) -> tuple[float, float]:
        """Find the screen pixel of the page's top left corner, by moving the mouse over it."""
        self.page.evaluate(
            """() => {
              window.demoMouse = null;
              addEventListener("mousemove", (event) => {
                window.demoMouse = [event.clientX, event.clientY];
              }, true);
            }"""
        )
        x = user32.GetSystemMetrics(SM_CXSCREEN) // 2
        y = user32.GetSystemMetrics(SM_CYSCREEN) // 2
        self.glide(x, y)
        self.check_window()
        self.page.wait_for_function("window.demoMouse", timeout=5000)
        self.pause(0.3)
        client_x, client_y = self.page.evaluate("window.demoMouse")
        return x - client_x * self.scale, y - client_y * self.scale

    # Safety: these clicks are real, so they must only ever land in this Chrome.

    def check_mouse(self) -> None:
        x, y = mouse_position()
        if max(abs(x - self.mouse[0]), abs(y - self.mouse[1])) > MOUSE_TOLERANCE:
            raise DemoStopped("The mouse was moved.")

    def check_window(self) -> None:
        """The window under the mouse must be this Chrome, or a dialog that it opened."""
        under = user32.WindowFromPoint(wintypes.POINT(*mouse_position()))
        if user32.GetAncestor(under, GA_ROOTOWNER) != self.window:
            raise DemoStopped("Another window covers Chrome.")

    def check_focus(self) -> None:
        if user32.GetAncestor(user32.GetForegroundWindow(), GA_ROOTOWNER) != self.window:
            raise DemoStopped("Chrome lost the keyboard focus.")

    # Actions

    def pause(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            self.check_mouse()
            time.sleep(min(0.03, left))

    def glide(self, x: float, y: float) -> None:
        """Move the mouse to a screen pixel, starting and stopping gently."""
        self.check_mouse()
        start_x, start_y = self.mouse
        distance = ((x - start_x) ** 2 + (y - start_y) ** 2) ** 0.5
        duration = max(0.35, distance / MOUSE_SPEED)
        started = time.monotonic()
        progress = 0.0
        while progress < 1:
            progress = min(1.0, (time.monotonic() - started) / duration)
            eased = progress * progress * (3 - 2 * progress)
            self.check_mouse()
            self.mouse = (
                round(start_x + (x - start_x) * eased),
                round(start_y + (y - start_y) * eased),
            )
            set_mouse(*self.mouse)
            time.sleep(0.008)

    def click(self, target: Locator) -> None:
        box = target.bounding_box()
        if box is None:
            raise DemoStopped(f"{target} is not visible.")
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        width, height = self.page.evaluate("[innerWidth, innerHeight]")
        if not (0 <= x <= width and 0 <= y <= height):
            raise DemoStopped(f"{target} is off-screen at ({x:.0f}, {y:.0f}).")
        self.glide(self.origin[0] + x * self.scale, self.origin[1] + y * self.scale)
        self.pause(0.15)
        self.check_window()
        send_mouse(MOUSE_DOWN)
        time.sleep(0.07)
        send_mouse(MOUSE_UP)

    def type_text(self, text: str) -> None:
        for char in text:
            self.check_focus()
            send_key(char=ord(char))
            self.pause(TYPING_DELAY)

    def press(self, key: int) -> None:
        self.check_focus()
        send_key(key)

    def wheel_down(self, notches: int) -> None:
        for _ in range(notches):
            self.check_window()
            send_mouse(MOUSE_WHEEL, data=-120)
            self.pause(0.12)

    def wait_for_file_picker(self, timeout: float = 10) -> None:
        """Wait for the file picker, and keep it invisible until its sidebar is hidden.

        Windows shows the sidebar again while it lays out the picker, so that has to finish first.
        """
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            front = user32.GetForegroundWindow()
            if front != self.window and user32.GetAncestor(front, GA_ROOTOWNER) == self.window:
                set_opacity(front, 0)
                self.pause(PICKER_LAYOUT)
                hide_folder_tree(front)
                center_window(front)
                self.pause(0.1)
                set_opacity(front, 255)
                return
            self.check_mouse()
            time.sleep(0.002)
        raise DemoStopped("The file picker didn't open.")

    def scroll_to(self, target: Locator, block: str = "center") -> None:
        target.evaluate(
            "(element, block) => element.scrollIntoView({behavior: 'smooth', block})", block
        )
        self.pause(1.2)


def plan_cuts(demo: Demo, solver: str) -> None:
    """Pick the solver, click Plan cuts and wait for the plan."""
    page = demo.page
    plan_button = page.locator("#plan-button")
    demo.scroll_to(plan_button)
    choice = page.locator(f'label:has(input[value="{solver}"])')
    if not choice.locator("input").is_checked():
        demo.click(choice)
        demo.pause(0.6)
    demo.click(plan_button)
    page.locator("#results").wait_for(state="visible", timeout=60_000)
    demo.pause(0.6)
    demo.scroll_to(page.locator("h1"))
    demo.pause(2)


def export_csv(demo: Demo) -> None:
    """Scroll down to the export buttons and click both, slowly enough to read the downloads."""
    page = demo.page
    demo.scroll_to(page.locator(".results__actions"))
    demo.pause(0.8)
    demo.click(page.locator('[data-action="export-shopping"]'))
    demo.pause(2.2)
    demo.click(page.locator('[data-action="export-plan"]'))
    demo.pause(2.5)


def type_pieces(demo: Demo) -> None:
    """Type a cut list. Every field gets a click, so that Recordly stays zoomed in."""
    page = demo.page
    for number, piece in enumerate(TYPED_PIECES):
        if number > 0:
            demo.click(page.locator('[data-action="add-piece"]'))
            demo.pause(0.3)
        row = page.locator("[data-piece-row]").nth(number)
        for field, text in piece.items():
            demo.click(row.locator(f'input[name="{field}"]'))
            demo.pause(0.15)
            if field == "quantity":  # starts at 1
                demo.press(VK_END)
                demo.press(VK_BACK)
            demo.type_text(text)
            demo.pause(0.15)
        demo.press(VK_ESCAPE)  # closes the list of suggested sections


def readme_scene(demo: Demo) -> None:
    demo.pause(1.5)
    type_pieces(demo)
    demo.pause(0.8)
    plan_cuts(demo, "cp_sat")
    export_csv(demo)


def release_scene(demo: Demo) -> None:
    page = demo.page
    demo.pause(1.5)

    demo.click(page.locator(".filepick"))
    demo.wait_for_file_picker()
    demo.pause(0.6)
    demo.type_text(str(CUT_LIST))
    demo.pause(0.5)
    demo.press(VK_RETURN)
    page.locator("[data-piece-row]").nth(PIECE_ROWS - 1).wait_for(timeout=10_000)
    demo.pause(1.5)

    plan_cuts(demo, "greedy")
    export_csv(demo)

    # The page is frozen while the preview is open, so no Playwright calls until Escape.
    demo.click(page.locator('[data-action="print-plan"]'))
    demo.pause(3)
    demo.glide(demo.mouse[0], user32.GetSystemMetrics(SM_CYSCREEN) // 2)
    demo.wheel_down(10)
    demo.pause(2)
    demo.press(VK_ESCAPE)
    demo.pause(1)


SCENES = {"readme": readme_scene, "release": release_scene}


# Setup ******************************************************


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


def write_preferences(profile: Path, downloads: Path) -> None:
    """Keep private things out of the video: other folders and the name of the printer."""
    pdf = {"id": "Save as PDF", "origin": "local", "account": ""}
    print_state = {
        "version": 2,
        "recentDestinations": [pdf],
        "selectedDestinationId": pdf["id"],
    }
    preferences = {
        "download": {"default_directory": str(downloads), "prompt_for_download": False},
        "selectfile": {"last_directory": str(REPO)},
        "printing": {"print_preview_sticky_settings": {"appState": json.dumps(print_state)}},
    }
    path = profile / "Default" / "Preferences"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(preferences), encoding="utf-8")


def open_page(page: Page, url: str, downloads: Path) -> None:
    # Playwright saves downloads under random names. Give them back to Chrome, so its download
    # bubble shows the real ones.
    page.context.new_cdp_session(page).send(
        "Browser.setDownloadBehavior", {"behavior": "allow", "downloadPath": str(downloads)}
    )
    page.goto(url, wait_until="networkidle")
    page.evaluate("localStorage.setItem('timbercut.cutlist', JSON.stringify({solver: 'greedy'}))")
    page.reload(wait_until="networkidle")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("scene", choices=SCENES)
    parser.add_argument("--url", default=SITE_URL, help="page to record (default: live site)")
    args = parser.parse_args()

    user32.SetProcessDpiAwarenessContext(PER_MONITOR_AWARE_V2)
    print("Waking the API...", flush=True)
    wake_api()

    with (
        hidden_taskbar(),
        tempfile.TemporaryDirectory(prefix="cutopt-demo-", ignore_cleanup_errors=True) as folder,
        sync_playwright() as playwright,
    ):
        profile, downloads = Path(folder, "profile"), Path(folder, "downloads")
        downloads.mkdir()
        write_preferences(profile, downloads)
        context = playwright.chromium.launch_persistent_context(
            profile,
            channel="chrome",
            headless=False,
            chromium_sandbox=True,
            no_viewport=True,
            args=["--start-maximized"],
            ignore_default_args=["--enable-automation"],
        )
        page = context.pages[0]
        open_page(page, args.url, downloads)
        try:
            demo = Demo(page)
            # Chrome starts with its address bar selected. Clicking the title moves the focus.
            demo.click(page.locator("h1"))
            print("Ready. Start recording the whole screen, then press F9.", flush=True)
            wait_for_f9()
            demo.mouse = mouse_position()
            SCENES[args.scene](demo)
        except DemoStopped as reason:
            raise SystemExit(f"Stopped: {reason}") from None
        print("Done. Stop recording, then press F9 to close Chrome.", flush=True)
        wait_for_f9()
        context.close()


if __name__ == "__main__":
    main()
