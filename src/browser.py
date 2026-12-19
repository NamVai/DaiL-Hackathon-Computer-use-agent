from playwright.sync_api import sync_playwright

SNAPSHOT_JS = """
() => {
  const sel = 'a,button,input,select,textarea,[role],[contenteditable="true"],[onclick]';
  const nodes = Array.from(document.querySelectorAll(sel)).filter(el => {
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  }).slice(0, 120);
  const out = [];
  nodes.forEach((el, i) => {
    const ref = 'e' + (i + 1);
    el.setAttribute('data-agent-ref', ref);
    const rect = el.getBoundingClientRect();
    const text = (el.innerText || el.value || el.getAttribute('aria-label') || el.getAttribute('placeholder') || '').trim().slice(0, 80);
    const tag = el.tagName.toLowerCase();
    const role = el.getAttribute('role') || (tag === 'a' ? 'link' : tag === 'button' ? 'button' : tag === 'input' ? 'textbox' : tag);
    out.push({ref: ref, role: role, name: text, x: Math.round(rect.x), y: Math.round(rect.y), w: Math.round(rect.width), h: Math.round(rect.height)});
  });
  return out;
}
"""


class Browser:
    def __init__(self):
        self._playwright = None
        self._browser = None
        self._page = None
        self.snapshot_id = 0

    def start(self) -> None:
        self._playwright = sync_playwright().start()
        # Same flags as chromium-agent.sh: inside this container the Chromium
        # sandbox is unavailable (no user namespaces), so it must be disabled.
        self._browser = self._playwright.chromium.launch(
            headless=False,
            args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--start-maximized"],
            timeout=20000,
        )
        self._page = self._browser.new_page(viewport={"width": 1280, "height": 800})

    def stop(self) -> None:
        if self._browser:
            self._browser.close()
        if self._playwright:
            self._playwright.stop()

    def goto(self, url: str) -> dict:
        if not self._page:
            self.start()
        response = self._page.goto(url, wait_until="domcontentloaded", timeout=30000)
        return {"ok": True, "error_code": None, "summary": f"opened {url}", "output": str(response.status if response else 200)}

    def youtube(self, query: str, play: bool = True) -> dict:
        """Search YouTube (results URL) and optionally play the first video.

        YouTube is a JS app: after domcontentloaded the result list still renders
        asynchronously, so we wait for a result element, try several click paths
        (title link -> thumbnail -> JS click) and wait for the /watch navigation.
        """
        from urllib.parse import quote_plus
        if not self._page:
            self.start()
        url = "https://www.youtube.com/results?search_query=" + quote_plus(query or "trending")
        try:
            self._page.goto(url, wait_until="domcontentloaded", timeout=30000)
        except Exception as exc:
            return {"ok": False, "error_code": "NAV_FAILED", "summary": f"YouTube navigation failed: {exc}", "output": ""}
        try:
            self._page.wait_for_selector(
                "ytd-video-renderer a#video-title, ytd-video-renderer a#thumbnail, a#video-title",
                timeout=15000,
            )
        except Exception:
            pass  # page may still be usable; the click attempts below report the truth
        if not play:
            return {"ok": True, "error_code": None, "summary": f"YouTube results for '{query}'", "output": self._page.url}
        clicked = False
        for sel in ("ytd-video-renderer a#video-title", "ytd-video-renderer a#thumbnail", "a#video-title"):
            try:
                self._page.locator(sel).first.click(timeout=8000)
                clicked = True
                break
            except Exception:
                continue
        if not clicked:
            try:
                clicked = bool(self._page.evaluate(
                    """() => {
                        const a = document.querySelector('ytd-video-renderer a#video-title')
                               || document.querySelector('ytd-video-renderer a#thumbnail')
                               || document.querySelector('a#video-title');
                        if (!a) return false;
                        a.click();
                        return true;
                    }"""
                ))
            except Exception:
                clicked = False
        if not clicked:
            return {"ok": False, "error_code": "NO_RESULTS", "summary": f"no YouTube video found for '{query}'", "output": self._page.url}
        try:
            self._page.wait_for_url("**/watch**", timeout=15000)
        except Exception:
            pass
        title = ""
        try:
            title = (self._page.title() or "")[:150]
        except Exception:
            pass
        return {"ok": True, "error_code": None, "summary": f"playing: {title or query}", "output": self._page.url}

    def read(self) -> dict:
        if not self._page:
            return {"ok": False, "error_code": "NO_PAGE", "summary": "browser is not open", "output": ""}
        return {
            "ok": True,
            "error_code": None,
            "summary": "read current page",
            "output": self._page.locator("body").inner_text(timeout=5000)[:4000],
        }

    def snapshot(self) -> dict:
        """ARIA accessibility snapshot with monotonically incrementing snapshot_id."""
        if not self._page:
            return {"ok": False, "error_code": "NO_PAGE", "summary": "browser is not open", "output": "", "snapshot_id": 0, "elements": []}
        self.snapshot_id += 1
        try:
            elements = self._page.evaluate(SNAPSHOT_JS)
        except Exception as exc:
            return {"ok": False, "error_code": "SNAPSHOT_FAILED", "summary": "snapshot failed", "output": str(exc), "snapshot_id": self.snapshot_id, "elements": []}
        lines = [f"[{e['ref']}] {e['role']} '{e['name']}' @({e['x']},{e['y']})" for e in elements]
        return {"ok": True, "error_code": None, "summary": "ARIA snapshot", "output": "\n".join(lines), "snapshot_id": self.snapshot_id, "elements": elements}

    def click_ref(self, ref: str, expected_snapshot_id: int | None = None) -> dict:
        """Click a `[eN]` ref. Rejects stale refs when a snapshot_id is supplied."""
        if not self._page:
            return {"ok": False, "error_code": "NO_PAGE", "summary": "browser is not open", "output": ""}
        if expected_snapshot_id is not None and expected_snapshot_id != self.snapshot_id:
            return {"ok": False, "error_code": "STALE_SNAPSHOT", "summary": "snapshot changed; re-snapshot first", "output": ""}
        try:
            self._page.click(f'[data-agent-ref="{ref}"]', timeout=10000)
            return {"ok": True, "error_code": None, "summary": f"clicked {ref}", "output": self._page.url}
        except Exception as exc:
            return {"ok": False, "error_code": "CLICK_FAILED", "summary": f"failed to click {ref}", "output": str(exc)}

    def click(self, selector: str) -> dict:
        if not self._page:
            return {"ok": False, "error_code": "NO_PAGE", "summary": "browser is not open", "output": ""}
        self._page.click(selector, timeout=10000)
        return {"ok": True, "error_code": None, "summary": f"clicked {selector}", "output": self._page.url}

    def type(self, selector: str, text: str) -> dict:
        if not self._page:
            return {"ok": False, "error_code": "NO_PAGE", "summary": "browser is not open", "output": ""}
        self._page.fill(selector, text)
        return {"ok": True, "error_code": None, "summary": f"typed into {selector}", "output": self._page.url}
