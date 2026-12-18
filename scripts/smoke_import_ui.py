"""Chromium only against explicit historical TEST workspace fixture (not real data)."""
import os
from playwright.sync_api import sync_playwright,expect

URL=os.getenv("WEB_URL","http://127.0.0.1:3000")
DATA=b"order_id,customer_id,created_at,order_status,total_minor,currency,line_id,product,quantity,unit_minor\nfixture-o1,fixture-c1,2018-05-12T00:00:00Z,delivered,3145,BRL,1,test-product,1,3145\n"
def run():
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH") or None,args=["--no-sandbox","--disable-dev-shm-usage"])
        page=browser.new_page(viewport={"width":1440,"height":960})
        errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
        page.goto(URL)
        page.get_by_label("Organization",exact=True).fill("history")
        page.locator('input[type="email"]').fill("admin@history.test")
        page.locator('input[type="password"]').fill("HistoricalDemo!2026")
        page.get_by_role("button",name="Sign in",exact=True).click()
        expect(page.get_by_role("heading",name="Operations overview")).to_be_visible(timeout=20000)
        expect(page.get_by_text("Historical data",exact=True)).to_be_visible()
        page.get_by_role("button",name="Data imports",exact=True).click()
        expect(page.get_by_role("heading",name="Data imports")).to_be_visible()
        page.get_by_label("Data source",exact=True).select_option("olist")
        page.get_by_label("Normalized order CSV",exact=True).set_input_files({"name":"fixture.csv","mimeType":"text/csv","buffer":DATA})
        expect(page.get_by_role("button",name="Commit import")).to_be_disabled()
        page.get_by_role("button",name="Validate CSV").click()
        expect(page.get_by_text("Validation passed",exact=False)).to_be_visible(timeout=15000)
        page.get_by_label("I confirm this historical dataset is authorized and ready to import.").check()
        page.get_by_role("button",name="Commit import").click()
        expect(page.locator(".import-result").get_by_text("Completed",exact=True)).to_be_visible(timeout=20000)
        ref=page.locator(".import-result .import-reference code").inner_text()
        assert ref.startswith("HIST-")
        page.get_by_role("button",name="View orders").click()
        expect(page.get_by_text(ref,exact=True)).to_be_visible(timeout=15000)
        expect(page.get_by_text("R$",exact=False).first).to_be_visible()
        page.get_by_role("button",name="Data imports",exact=True).click()
        page.get_by_role("button",name="Use dark theme").click()
        page.set_viewport_size({"width":375,"height":812})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),"Mobile horizontal overflow"
        assert not errors,errors
        browser.close()
    print("PASS UI import: separate historical login, validation, confirmation, committed record with BRL, navigation, dark and mobile.")
if __name__=="__main__":run()
