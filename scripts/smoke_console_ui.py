"""Playwright smoke against a fresh ResolveAI instance with a working local model or explicit test fixture."""
import os,time
from pathlib import Path
from playwright.sync_api import sync_playwright,expect

URL=os.getenv("WEB_URL","http://127.0.0.1:3000")
PASSWORD="ResolveDemo!2026"

def run():
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH") or None,args=["--no-sandbox","--disable-dev-shm-usage"])
        request=p.request.new_context(base_url=URL)
        def auth(role):
            r=request.post("/api/v1/auth/login",data={"organization":"aurora","email":role+"@aurora.test","password":PASSWORD})
            assert r.ok,r.text()
            return {"Authorization":"Bearer "+r.json()["access_token"]}
        admin,operator=auth("admin"),auth("operator")
        r=request.post("/api/v1/knowledge/documents",headers=admin,multipart={"file":{"name":"console-policy.md","mimeType":"text/markdown","buffer":b"# Refund policy\nRefund policy allows returns within thirty days with a receipt."},"audience":"tenant"})
        assert r.status==202,r.text()
        jid=r.json()["job"]["id"]
        for i in range(100):
            job=request.get("/api/v1/knowledge/jobs/"+jid,headers=admin).json()
            if job["status"]=="succeeded":break
            assert job["status"]!="failed",job
            time.sleep(.2)
        else:raise AssertionError("Indexing did not complete")
        def execute(h,message,expected="completed"):
            c=request.post("/api/v1/conversations",headers=h,data={})
            assert c.ok,c.text()
            r=request.post("/api/v1/conversations/"+c.json()["id"]+"/executions",headers=h,data={"message":message})
            assert r.status==202,r.text()
            rid=r.json()["id"]
            for i in range(100):
                d=request.get("/api/v1/executions/"+rid,headers=h).json()
                if d["status"]==expected:return rid
                assert d["status"]!="failed",d
                time.sleep(.2)
            raise AssertionError("Execution did not complete")
        own=execute(admin,"What is the refund policy?")
        foreign=execute(operator,"What is the refund policy?")
        paused=execute(operator,"Request refund AUR-1001","awaiting_approval")
        own_retrieval=next(x["id"] for x in request.get("/api/v1/console/retrievals",headers=admin).json()["items"] if x["execution_id"]==own)
        foreign_retrieval=next(x["id"] for x in request.get("/api/v1/console/retrievals",headers=admin).json()["items"] if x["execution_id"]==foreign)
        page=browser.new_page(viewport={"width":1440,"height":960},reduced_motion="reduce")
        errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
        page.goto(URL)
        page.get_by_role("button",name="Sign in",exact=True).click()
        expect(page.get_by_role("heading",name="Operations overview")).to_be_visible(timeout=15000)
        page.get_by_role("navigation",name="Workspace navigation").get_by_role("button",name="AI Operations",exact=True).click()
        expect(page.get_by_role("heading",name="AI Operations")).to_be_visible()
        expect(page.locator(".ops-kpi").first.locator("strong")).to_have_text("3",timeout=15000)
        expect(page.locator(".ops-actions-list").get_by_text("Pending approvals")).to_be_visible()
        output=os.getenv("SCREENSHOT_DIR")
        if output:
            directory=Path(output);directory.mkdir(parents=True,exist_ok=True)
            page.screenshot(path=str(directory/"console-overview.png"),full_page=True,animations="disabled")
        page.get_by_label("Period (UTC)").select_option("30")
        expect(page.locator(".ops-kpi").first.locator("strong")).to_have_text("3")
        page.get_by_role("navigation",name="AI operations views").get_by_role("button",name="Executions").click()
        expect(page.locator(".ops-table tbody tr")).to_have_count(3)
        page.get_by_label("Execution status").select_option("awaiting_approval")
        expect(page.locator(".ops-table tbody tr")).to_have_count(1)
        expect(page.locator(".ops-table tbody tr")).to_contain_text(paused[:8])
        page.get_by_label("Execution status").select_option("all")
        page.get_by_role("button",name="Inspect execution "+own[:8]).click()
        expect(page.get_by_role("heading",name="Execution inspector")).to_be_visible()
        expect(page.get_by_role("heading",name="Execution timeline")).to_be_visible()
        expect(page.get_by_role("button",name="Open in agent playground")).to_be_visible()
        if output:page.screenshot(path=str(directory/"console-execution.png"),full_page=True,animations="disabled")
        page.get_by_role("button",name="Open in agent playground").click()
        expect(page.get_by_role("heading",name="Agent playground")).to_be_visible()
        expect(page.locator(".trace-id code")).to_have_text(own,timeout=15000)
        page.get_by_role("navigation",name="Workspace navigation").get_by_role("button",name="AI Operations",exact=True).click()
        page.get_by_role("navigation",name="AI operations views").get_by_role("button",name="Retrieval history").click()
        page.get_by_role("button",name="Inspect retrieval "+foreign_retrieval[:8]).click()
        expect(page.get_by_text("Metadata-only access",exact=True)).to_be_visible()
        expect(page.locator(".ops-evidence")).to_have_count(0)
        page.get_by_role("button",name="Inspect retrieval "+own_retrieval[:8]).click()
        expect(page.locator(".ops-evidence").first).to_contain_text("thirty days",timeout=15000)
        if output:page.screenshot(path=str(directory/"console-retrieval.png"),full_page=True,animations="disabled")
        page.get_by_role("navigation",name="AI operations views").get_by_role("button",name="Models & services").click()
        expect(page.get_by_role("heading",name="Recorded model activity")).to_be_visible()
        expect(page.get_by_role("heading",name="Local inference")).to_be_visible()
        expect(page.get_by_text("Qdrant",exact=True)).to_be_visible(timeout=15000)
        page.get_by_role("navigation",name="AI operations views").get_by_role("button",name="Overview",exact=True).click()
        page.get_by_role("button",name="Use dark theme").click()
        for width,height in [(1024,768),(768,1024),(375,812),(812,375)]:
            page.set_viewport_size({"width":width,"height":height})
            page.wait_for_timeout(250)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),f"Document overflow at {width}"
            if output and width==375:page.screenshot(path=str(directory/"console-mobile.png"),full_page=True,animations="disabled")
        page.get_by_role("navigation",name="AI operations views").get_by_role("button",name="Executions").click()
        expect(page.locator(".ops-table tbody tr")).to_have_count(3)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors,errors
        browser.close()
        print("PASS console: real fixture ingestion and graph runs, date/status filters, trace link, evidence isolation, model/service checks, dark mode and responsive layouts")

if __name__=="__main__":run()
