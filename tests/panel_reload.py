"""Run with Playwright and Chromium. No connection to a controller."""
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

component = Path(__file__).resolve().parents[1] / "custom_components" / "casa_irrigation"
sys.path.insert(0, str(component))
from logic import checked, defaults  # noqa: E402

config = checked(defaults(["a"]), ["a"])
fixture = """
<casa-irrigation-panel></casa-irrigation-panel>
<script type="module">
const el = document.querySelector("casa-irrigation-panel");
const hass = {
  states:{}, services:{}, demo:true,
  async callWS({op}) {
    if (op !== "get") throw new Error("Unexpected operation");
    return {cfg:CONFIG, history:[], names:{a:"Első"}, states:{a:"off"},
      forecast:{precipitation:0}, decision:[100,"OK"], now:"2026-07-01T10:00"};
  }
};
const early = location.pathname === "/early";
if (early) el.hass = hass;
await import("/loader.js?v=0.2.0");
if (!early) el.hass = hass;
window.ready = true;
</script>
""".replace("CONFIG", json.dumps(config))


def serve(route):
    name = route.request.url.split("?")[0].split("/")[-1]
    if name == "rain-bird-panel.js" and frontend:
        route.fulfill(path=frontend, content_type="text/javascript")
    elif name in ("panel.js", "loader.js"):
        route.fulfill(path=component / name, content_type="text/javascript")
    elif name in ("early", "late"):
        route.fulfill(body=fixture, content_type="text/html")
    else:
        route.fulfill(status=404)


with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
    page = browser.new_page()
    page.route("**/*", serve)
    frontend = os.getenv("RAIN_BIRD_PANEL")
    for order in ["late", "early"]:
        page.goto("http://localhost/" + order)
        for _ in range(2):
            page.wait_for_function("window.ready")
            panel = page.locator("casa-irrigation-panel")
            assert not panel.evaluate("el => Object.hasOwn(el,'hass')"), order
            assert "Téli zár" in page.locator("header").inner_text(timeout=2500)
            assert panel.evaluate("""el => {
                const next = {...el.h, states:{test:true}};
                el.hass = next;
                return el.h === next;
            }""")
            page.locator('[data-tab="5"]').click()
            expected = "Külön HACS-felület" if frontend else "Beépített felület"
            assert expected in page.locator("main").inner_text()
            page.reload()
        print(order, "OK")
    browser.close()
