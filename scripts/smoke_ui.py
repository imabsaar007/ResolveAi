"""Run against a seeded local API and running web server. Requires playwright and Chromium."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
ROOT=os.getenv("WEB_URL","http://127.0.0.1:3000")
def run():
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH") or None,headless=True,args=["--no-sandbox"])
        page=browser.new_page(viewport={"width":1440,"height":960})
        errors=[]
        page.on("pageerror",lambda e: errors.append(str(e)))
        page.goto(ROOT)
        expect(page.get_by_role("heading",name="Sign in to your workspace")).to_be_visible()
        page.get_by_role("button",name="Sign in",exact=True).click()
        expect(page.get_by_role("heading",name="Operations overview")).to_be_visible(timeout=15000)
        expect(page.get_by_role("heading",name="Recent support tickets")).to_be_visible()
        if os.getenv("SCREENSHOT_DIR"):
            path=Path(os.environ["SCREENSHOT_DIR"]);path.mkdir(parents=True,exist_ok=True)
            page.screenshot(path=str(path/"overview.png"),full_page=True)
        page.get_by_role("button",name="Orders",exact=True).click()
        page.get_by_role("textbox",name="Search order reference").fill("AUR-1001")
        expect(page.get_by_text("AUR-1001",exact=True)).to_be_visible()
        page.get_by_role("button",name="Inspect").click()
        expect(page.get_by_text("SIM-AUR-1001")).to_be_visible()
        expect(page.get_by_text("Captured",exact=True)).to_be_visible()
        page.get_by_role("button",name="Support tickets",exact=True).click()
        page.get_by_role("button",name="New ticket").click()
        page.get_by_label("Customer",exact=True).select_option(label="Maya Sharma")
        page.get_by_label("Related order (optional)").select_option(label="AUR-1001")
        page.get_by_label("Subject",exact=True).fill("UI smoke test case")
        page.get_by_label("Description",exact=True).fill("Verify complete ticket flow.")
        page.get_by_role("button",name="Create ticket",exact=True).click()
        expect(page.get_by_text("Support ticket created.",exact=True)).to_be_visible()
        page.get_by_label("Change status").select_option("resolved")
        expect(page.get_by_text("Ticket status updated.",exact=True)).to_be_visible()
        page.get_by_role("button",name="Administration",exact=True).click()
        expect(page.get_by_text("ticket.status_changed",exact=True).first).to_be_visible()
        page.get_by_role("button",name="Use dark theme").click()
        expect(page.locator("html")).to_have_class("dark")
        page.get_by_role("button",name="Overview",exact=True).click()
        if os.getenv("SCREENSHOT_DIR"):
            page.screenshot(path=str(path/"dark.png"),full_page=True)
        page.set_viewport_size({"width":375,"height":812})
        expect(page.get_by_role("heading",name="Operations overview")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),"Mobile page overflows viewport"
        if os.getenv("SCREENSHOT_DIR"):
            page.screenshot(path=str(path/"mobile.png"),full_page=True)
        page.get_by_role("button",name="Sign out").click()
        expect(page.get_by_role("heading",name="Sign in to your workspace")).to_be_visible()
        page.get_by_label("Organization").fill("northstar")
        page.get_by_role("button",name="Sign in",exact=True).click()
        expect(page.get_by_role("heading",name="Operations overview")).to_be_visible()
        page.get_by_role("button",name="Orders",exact=True).click()
        page.get_by_role("textbox",name="Search order reference").fill("NOR-1001")
        expect(page.get_by_text("NOR-1001",exact=True)).to_be_visible()
        assert not errors,errors
        browser.close()
        print("PASS: login, live dashboard, order investigation, ticket create/update, audit, theme, mobile, logout, second tenant")
if __name__=="__main__": run()
