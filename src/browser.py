from playwright.sync_api import sync_playwright


class Browser:
    def __init__(self):
        self._playwright = None
        self._browser = None
        self._page = None

    def start(self) -> None:
        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(headless=False)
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

    def read(self) -> dict:
        if not self._page:
            return {"ok": False, "error_code": "NO_PAGE", "summary": "browser is not open", "output": ""}
        return {
            "ok": True,
            "error_code": None,
            "summary": "read current page",
            "output": self._page.locator("body").inner_text(timeout=5000)[:4000],
        }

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
