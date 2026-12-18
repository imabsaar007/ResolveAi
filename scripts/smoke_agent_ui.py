"""Browser smoke against running local app and real Ollama or explicit TEST fixture."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
ROOT=os.getenv("WEB_URL","http://127.0.0.1:3000")
def run():
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH") or None,headless=True,args=["--no-sandbox","--disable-dev-shm-usage","--disable-gpu"])
        page=browser.new_page(viewport={"width":1440,"height":960})
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.goto(ROOT)
        expect(page.get_by_role("heading",name="Sign in to your workspace")).to_be_visible()
        page.get_by_role("button",name="Sign in",exact=True).click()
        expect(page.get_by_role("heading",name="Operations overview")).to_be_visible(timeout=15000)
        page.get_by_role("button",name="Agent playground",exact=True).click()
        expect(page.get_by_role("heading",name="Agent playground")).to_be_visible()
        expect(page.get_by_text("Ollama ready",exact=True)).to_be_visible(timeout=15000)
        page.get_by_role("button",name="New conversation",exact=True).first.click()
        page.get_by_role("textbox",name="Message to order investigator").fill("Investigate order AUR-1001")
        page.get_by_role("button",name="Send message").click()
        expect(page.locator(".chat-row.assistant .message-body").last).to_contain_text("Investigation for AUR-1001",timeout=90000)
        expect(page.locator(".trace-summary .agent-badge")).to_have_text("Completed",timeout=90000)
        expect(page.locator(".chat-row.assistant .message-body").last).to_contain_text("delayed")
        expect(page.locator(".trace-tool summary").filter(has_text="Order record")).to_be_visible()
        page.locator(".trace-tool summary").filter(has_text="Order record").click()
        expect(page.locator(".trace-tool[open] .agent-json").last).to_contain_text('"status": "delayed"')
        page.locator(".trace-tool summary").filter(has_text="Order record").click()
        screenshot=os.getenv("SCREENSHOT_DIR")
        if screenshot:
            path=Path(screenshot);path.mkdir(parents=True,exist_ok=True)
            page.screenshot(path=str(path/"agent-desktop.png"),full_page=True)
        page.get_by_role("textbox",name="Message to order investigator").fill("What about payment?")
        page.get_by_role("button",name="Send message").click()
        expect(page.locator(".chat-row.assistant .message-body").last).to_contain_text("Payment status: captured",timeout=90000)
        expect(page.locator(".trace-summary .agent-badge")).to_have_text("Completed",timeout=90000)
        page.reload()
        expect(page.get_by_role("heading",name="Agent playground")).to_be_visible(timeout=15000)
        expect(page.locator(".chat-row.assistant .message-body").last).to_contain_text("Payment status: captured")
        page.get_by_role("button",name="Use dark theme").click()
        expect(page.locator("html")).to_have_class("dark")
        if screenshot:page.screenshot(path=str(path/"agent-dark.png"),full_page=True)
        page.set_viewport_size({"width":375,"height":812})
        expect(page.get_by_role("heading",name="Agent playground")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),"Mobile page overflows viewport"
        if screenshot:page.screenshot(path=str(path/"agent-mobile.png"),full_page=True)
        page.get_by_role("button",name="Sign out").click()
        expect(page.get_by_role("heading",name="Sign in to your workspace")).to_be_visible()
        assert not errors,errors
        browser.close()
        print("PASS UI: login, conversation creation, streaming investigation, tool trace, follow-up, reload persistence, dark theme, mobile viewport, logout.")
if __name__=="__main__":run()
