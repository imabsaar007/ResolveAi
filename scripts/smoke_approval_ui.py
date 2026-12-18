"""Two independently authenticated browser sessions, synthetic refund only.
Use freshly seeded database; AUR-1001 is eligible once."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
ROOT=os.getenv("WEB_URL","http://127.0.0.1:3000")
def run():
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH") or None,headless=True,args=["--no-sandbox","--disable-dev-shm-usage","--disable-gpu"])
        errors=[];requester=browser.new_page(viewport={"width":1440,"height":960});manager=browser.new_page(viewport={"width":1440,"height":960})
        for page in [requester,manager]:page.on("pageerror",lambda e:errors.append(str(e)))
        def login(page,role):
            page.goto(ROOT)
            expect(page.get_by_role("heading",name="Sign in to your workspace")).to_be_visible()
            page.locator('input[type="email"]').fill(f"{role}@aurora.test")
            page.get_by_role("button",name="Sign in",exact=True).click()
            expect(page.get_by_role("heading",name="Operations overview")).to_be_visible(timeout=15000)
        login(requester,"customer")
        requester.get_by_role("button",name="Agent playground",exact=True).click()
        requester.get_by_role("button",name="New conversation",exact=True).first.click()
        requester.get_by_role("textbox",name="Message to order investigator").fill("Request refund AUR-1001")
        requester.get_by_role("button",name="Send message").click()
        expect(requester.get_by_text("Waiting for independent approval",exact=True)).to_be_visible(timeout=20000)
        expect(requester.locator(".chat-row.assistant .message-body").last).to_contain_text("No payment has been changed.")
        login(manager,"manager")
        manager.get_by_role("button",name="Approval inbox",exact=True).click()
        expect(manager.get_by_role("heading",name="Refund AUR-1001")).to_be_visible(timeout=15000)
        expect(manager.get_by_text("Verified policy evidence",exact=True)).to_be_visible()
        screenshot=os.getenv("SCREENSHOT_DIR")
        if screenshot:
            path=Path(screenshot);path.mkdir(parents=True,exist_ok=True)
            manager.screenshot(path=str(path/"approval-pending.png"),full_page=True,animations="disabled")
        manager.get_by_role("button",name="Approve refund",exact=True).click()
        manager.get_by_label("Review note (optional)").fill("Reviewed simulated non-delivery.")
        manager.get_by_role("button",name="Confirm approval",exact=True).click()
        expect(manager.get_by_text("Simulated refund succeeded",exact=True)).to_be_visible(timeout=15000)
        expect(requester.locator(".chat-row.assistant .message-body").last).to_contain_text("Simulated refund succeeded",timeout=20000)
        expect(requester.locator(".trace-summary .agent-badge")).to_have_text("Completed",timeout=15000)
        expect(requester.locator(".trace-tool summary").filter(has_text="Simulated refund receipt")).to_be_visible(timeout=15000)
        if screenshot:manager.screenshot(path=str(path/"approval-executed.png"),full_page=True,animations="disabled")
        manager.get_by_role("tab",name="MCP tool registry").click()
        expect(manager.get_by_text("execute_refund",exact=True)).to_be_visible()
        manager.get_by_role("tab",name="Notifications").click()
        expect(manager.locator(".approval-notification")).to_contain_text("Simulated refund succeeded")
        manager.get_by_role("tab",name="Approvals",exact=True).click()
        manager.get_by_role("button",name="Use dark theme").click()
        manager.wait_for_timeout(400)
        if screenshot:manager.screenshot(path=str(path/"approval-dark.png"),full_page=True,animations="disabled")
        manager.set_viewport_size({"width":375,"height":812})
        manager.wait_for_timeout(400)
        assert manager.evaluate("document.documentElement.scrollWidth <= innerWidth"),"Mobile overflow"
        if screenshot:manager.screenshot(path=str(path/"approval-mobile.png"),full_page=True,animations="disabled")
        manager.get_by_role("button",name="Sign out").click()
        expect(manager.get_by_role("heading",name="Sign in to your workspace")).to_be_visible()
        assert not errors,errors
        browser.close()
        print("PASS UI: customer proposal, pause, separate manager review, simulated receipt, live requester resume and MCP trace, registry, notification, dark/mobile and logout.")
if __name__=="__main__":run()
