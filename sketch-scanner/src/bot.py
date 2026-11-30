import time

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:5000"


def run_bot(queue, lock, admin_token):
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage"])
        context = browser.new_context()
        context.add_cookies([{
            "name": "session",
            "value": admin_token,
            "url": BASE,
            "sameSite": "Lax",
        }])
        while True:
            rid = None
            with lock:
                if queue:
                    rid = queue.popleft()
            if rid is None:
                time.sleep(1)
                continue
            page = context.new_page()
            try:
                page.goto(f"{BASE}/review/{rid}", wait_until="load", timeout=8000)
                # give sub-resource requests (e.g. an injected <img>) time to fire
                page.wait_for_timeout(2500)
            except Exception:
                pass
            finally:
                page.close()
