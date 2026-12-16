"""Browser regression checks for immediate rendering and single-request chat."""
import json
import os
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1] / "prototype"
server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(root)))
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{server.server_port}"
try:
    with sync_playwright() as p:
        launch = {"executable_path": os.environ["CHROMIUM_PATH"]} if os.environ.get("CHROMIUM_PATH") else {}
        browser = p.chromium.launch(**launch)
        page = browser.new_page(viewport={"width":390,"height":844})
        calls = []
        def intercept(route):
            url = route.request.url
            if url.startswith(base):
                route.continue_()
            elif url.endswith("/chat") or url.endswith("/health"):
                if route.request.method != "OPTIONS":
                    calls.append(url.rsplit("/",1)[-1])
                route.fulfill(status=200, content_type="application/json",
                    headers={"Access-Control-Allow-Origin":"*","Access-Control-Allow-Headers":"content-type","Access-Control-Allow-Methods":"POST, OPTIONS"},
                    body=json.dumps({"reply":"Hello from the travel assistant."}))
            else:
                route.abort()
        page.route("**/*", intercept)
        page.goto(base + "/index.html", wait_until="domcontentloaded")
        assert page.locator("main h1").is_visible()
        assert page.locator("#track button").count() == 8
        assert page.locator("#track").evaluate("el => getComputedStyle(el).animationName") == "none"
        page.goto(base + "/planner.html", wait_until="domcontentloaded")
        page.locator("#chat-input").fill("Hello")
        page.locator("#chat-send").click()
        page.get_by_text("Hello from the travel assistant.", exact=True).wait_for(timeout=5000)
        assert calls == ["chat"], calls
        assert page.locator(".thinking").count() == 0
        assert page.locator("#chat-send").is_enabled()
        browser.close()
finally:
    server.shutdown()
print("Smooth loading smoke checks passed")
