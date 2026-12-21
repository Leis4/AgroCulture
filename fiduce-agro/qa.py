from playwright.sync_api import sync_playwright
from pathlib import Path
p=Path(__file__).parent
with sync_playwright() as pw:
 b=pw.chromium.launch(executable_path='/usr/bin/chromium',args=['--no-sandbox'])
 page=b.new_page(viewport={'width':1440,'height':1000},device_scale_factor=1)
 errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
 html=(p/'FiduceAgro.html').read_text(); page.set_content(html);page.wait_for_timeout(250)
 page.screenshot(path='/mnt/data/FiduceAgro_desktop.png',full_page=True)
 assert page.evaluate('total().t')==760
 assert page.evaluate('checks().every(x=>x.ok)')
 page.evaluate("go('fields')");page.locator('input[name=area]').first.fill('240');page.locator('form.card').first.locator('button.primary').click();assert page.evaluate('total().t')==1276
 page.locator('select[name=soil]').first.select_option('');page.locator('form.card').first.locator('button.primary').click();assert page.locator('.warning').count()==1
 page.evaluate("go('assistant')");page.locator('input[name=q]').fill('Запиши задачу: проверить влажность');page.locator('button.send').click();assert page.evaluate("state.tasks.some(t=>t.text==='проверить влажность')")
 page.locator('input[name=q]').fill('сколько урожая');page.locator('button.send').click();assert '1 276' in page.locator('.message').last.inner_text() or '1276' in page.locator('.message').last.inner_text()
 assert page.evaluate('state.tasks.length')==4
 for name in ['analytics','scenarios','tasks','drones','reports','formulas','settings','more']:page.evaluate(f"go('{name}')")
 mobile=b.new_page(viewport={'width':390,'height':844},device_scale_factor=2,is_mobile=True,has_touch=True)
 mobile.on('pageerror',lambda e:errors.append(str(e)));mobile.set_content(html);mobile.wait_for_timeout(200);mobile.screenshot(path='/mnt/data/FiduceAgro_mobile.png',full_page=True)
 assert mobile.evaluate('document.documentElement.scrollWidth <= innerWidth')
 assert not errors,errors
 print('PASS: desktop/mobile render, 760 t, doubling, missing data, chat task, yield response, routes, no JS errors')
 b.close()
