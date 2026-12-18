"""Browser smoke for the evaluation UI against a fresh synthetic instance."""
import json,os,time
from pathlib import Path
from playwright.sync_api import sync_playwright,expect

def run():
    path=Path(os.environ["EVAL_REPORT"]).resolve()
    report=json.loads(path.read_text())
    assert report["mode"]=="fixture"
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH") or None,args=["--no-sandbox","--disable-dev-shm-usage"])
        page=browser.new_page(viewport={"width":1440,"height":960},reduced_motion="reduce")
        errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
        page.goto(os.getenv("WEB_URL","http://127.0.0.1:3000"))
        page.get_by_role("button",name="Sign in",exact=True).click()
        expect(page.get_by_role("heading",name="Operations overview")).to_be_visible(timeout=20000)
        page.get_by_role("navigation",name="Workspace navigation").get_by_role("button",name="AI evaluations").click()
        expect(page.get_by_role("heading",name="No evaluation reports yet")).to_be_visible()
        page.locator("input[type=file]").set_input_files(str(path))
        expect(page.get_by_role("heading",name="Evaluation results")).to_be_visible(timeout=15000)
        expect(page.locator(".ops-kpi strong").first).to_have_text("100.0%")
        expect(page.get_by_text("Deterministic fixture · not model accuracy")).to_be_visible()
        out=os.getenv("SCREENSHOT_DIR")
        if out:
            Path(out).mkdir(parents=True,exist_ok=True)
            page.screenshot(path=str(Path(out)/"evaluation-desktop.png"),full_page=True,animations="disabled")
        page.get_by_label("Search case ID").fill(report["cases"][0]["case_id"])
        expect(page.locator(".eval-page .ops-table").last.locator("tbody tr")).to_have_count(1)
        page.get_by_role("button",name="Inspect case "+report["cases"][0]["case_id"]).click()
        expect(page.locator(".eval-assertions")).to_be_visible()
        page.get_by_label("Search case ID").fill("")
        page.get_by_label("Result",exact=True).select_option("fail")
        expect(page.get_by_text("No matching cases.")).to_be_visible()
        # Explicit test-only altered report to exercise regression and failed case UX.
        report["cases"][0]["checks"]["facts"]=False
        page.locator("input[type=file]").set_input_files({"name":"test-regressed.json","mimeType":"application/json","buffer":json.dumps(report).encode()})
        expect(page.locator(".ops-kpi strong").first).to_have_text("98.7%",timeout=15000)
        page.get_by_label("Baseline").select_option(index=1)
        expect(page.locator(".eval-compare")).to_contain_text("1 regressed")
        page.get_by_label("Result",exact=True).select_option("fail")
        expect(page.locator(".eval-page .ops-table").last.locator("tbody tr")).to_have_count(1)
        for width,height in [(1024,768),(768,1024),(375,812),(812,375)]:
            page.set_viewport_size({"width":width,"height":height})
            assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth+1"),width
        page.set_viewport_size({"width":375,"height":812})
        page.get_by_role("button",name="Use dark theme").click()
        if out:page.screenshot(path=str(Path(out)/"evaluation-mobile.png"),full_page=True,animations="disabled")
        assert not errors,errors
        browser.close()
        print("PASS evaluation UI: import measured fixture, case filter/detail, explicit regression comparison, failure state, dark mode, responsive layouts")

if __name__=="__main__":run()
