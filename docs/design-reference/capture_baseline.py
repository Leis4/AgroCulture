from playwright.sync_api import sync_playwright
from pathlib import Path
import json, time
root=Path(r"E:/Projects/AgroCulture")
exe=r"C:\Users\Sultan\AppData\Local\Chromium\Application\chrome.exe"
out=root/"docs/design-reference/baseline"
html=(root/"fiduce-agro/FiduceAgro.html").read_text(encoding="utf-8")
res={}
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path=exe, args=["--no-sandbox","--disable-gpu"])
    for name,w,h,mobile in [("desktop-1440x1000",1440,1000,False),("mobile-390x844",390,844,True)]:
        ctx=b.new_context(viewport={"width":w,"height":h},device_scale_factor=1,is_mobile=mobile,has_touch=mobile)
        page=ctx.new_page(); errs=[]; page.on("pageerror",lambda e:errs.append(str(e)))
        page.set_content(html); page.wait_for_timeout(400)
        page.screenshot(path=str(out/f"{name}.png"),full_page=True)
        res[name]={"errors":errs,"total":page.evaluate("total()"),"css":page.evaluate("({sw:document.documentElement.scrollWidth,iw:innerWidth,sh:document.documentElement.scrollHeight})")}
        ctx.close()
    b.close()
(out/"baseline-metrics.json").write_text(json.dumps(res,ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps(res,ensure_ascii=False))
