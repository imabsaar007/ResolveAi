"""Browser checks with freshly seeded local queued mode; requires Playwright + Chromium."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright,expect

def run():
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH") or None,args=["--no-sandbox","--disable-dev-shm-usage"])
        page=browser.new_page(viewport={"width":1440,"height":960})
        errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
        page.goto(os.getenv("WEB_URL","http://127.0.0.1:3000"))
        page.get_by_role("button",name="Sign in",exact=True).click()
        expect(page.get_by_role("heading",name="Operations overview")).to_be_visible(timeout=15000)
        page.get_by_role("button",name="Agent playground",exact=True).click()
        page.get_by_role("button",name="New conversation",exact=True).first.click()
        page.get_by_role("textbox",name="Message to order investigator").fill("Request refund AUR-1001")
        page.get_by_role("button",name="Send message").click()
        expect(page.get_by_text("Waiting for independent approval",exact=True)).to_be_visible(timeout=20000)
        page.get_by_role("button",name="Reliability",exact=True).click()
        expect(page.get_by_role("heading",name="Reliability",exact=True)).to_be_visible()
        expect(page.get_by_text("RabbitMQ + Celery",exact=True)).to_be_visible(timeout=15000)
        expect(page.locator("tbody tr").first).to_contain_text("Succeeded",timeout=15000)
        expect(page.locator("tbody tr").first).to_contain_text("1 / 3")
        page.get_by_label("Filter job status").select_option("dead")
        expect(page.get_by_role("heading",name="No matching background jobs")).to_be_visible()
        page.get_by_label("Filter job status").select_option("")
        expect(page.locator("tbody tr")).to_have_count(1)
        output=os.getenv("SCREENSHOT_DIR")
        if output:
            directory=Path(output);directory.mkdir(parents=True,exist_ok=True)
            page.screenshot(path=str(directory/"reliability-desktop.png"),full_page=True,animations="disabled")
        page.get_by_role("button",name="Use dark theme").click()
        page.set_viewport_size({"width":375,"height":812});page.wait_for_timeout(400)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),"Page overflow"
        if output:page.screenshot(path=str(directory/"reliability-mobile.png"),full_page=True,animations="disabled")
        assert not errors,errors
        browser.close()
        print("PASS queued approval, reliability ledger, filtering, cache status, dark theme, mobile layout")
if __name__=="__main__":run()
