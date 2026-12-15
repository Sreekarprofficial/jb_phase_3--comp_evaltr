from playwright.sync_api import sync_playwright
with sync_playwright() as p:
 b=p.chromium.launch(executable_path='/usr/bin/chromium',args=['--no-sandbox'])
 for w in [1440,390,1024]:
  t=b.new_page(viewport=dict(width=w,height=950))
  t.set_default_timeout(3500)
  t.on('pageerror',lambda e: print(e))
  t.goto('http://localhost:3000/')
  t.click('#admin');t.wait_for_selector('#swap:text("Try sample inbox")');t.click('#swap')
  t.wait_for_selector('button.case')
  t.screenshot(path=f'/tmp/admin{w}.png',full_page=True)
  assert t.evaluate("document.body.scrollWidth<=innerWidth")
  assert t.locator('#stats b').all_text_contents()==['3','2','1','1']
  t.click('#approvals')
  assert t.locator('button.case').count()==1
  t.click('button.case')
  t.select_option('[name=action]','Replacement')
  t.fill('[name=note]','Confirmed with merchant.')
  t.click('#decision button')
  t.wait_for_selector('#detail .badge:text("Replacement")')
  assert 'Confirmed with merchant.' in t.locator('#detail .block').last.inner_text()
  t.click('#close'); assert not t.locator('button.case').count()
  t.reload();t.wait_for_selector('button.case')
  assert t.locator('#stats b').all_text_contents()==['3','3','1','0']
  t.click('#guide');assert t.locator('.skill').count()==5
  t.click('#swap');t.wait_for_selector('#mode:text("My workspace")')
  assert t.locator('#stats b').all_text_contents()==['0']*4
  t.click('#studio');t.wait_for_selector('#order option',state='attached')
  print(w,'pass')
 b.close()
