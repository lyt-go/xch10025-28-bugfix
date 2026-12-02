// 真实浏览器走查：物种存档拦截回执 → 打开设备 → 两组核对 → 冲突 → 实地交接 → 再拦截 → 回收 → 存档。
// 运行：cd /workspace/ui-check && node walkthrough.mjs [baseUrl]
import { chromium } from 'playwright'
import { mkdirSync } from 'node:fs'

const BASE = process.argv[2] || 'http://127.0.0.1:5174'
const SHOT = '/workspace/ui-check/shots'
mkdirSync(SHOT, { recursive: true })

const results = []
function check(name, cond, extra = '') {
  results.push({ name, ok: !!cond, extra: String(extra ?? '') })
  console.log(`${cond ? 'PASS' : 'FAIL'}  ${name}${extra ? ' :: ' + extra : ''}`)
}

const browser = await chromium.launch({ headless: true })
const page = await browser.newPage({ viewport: { width: 1440, height: 960 } })
const consoleErrors = []
page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()) })
page.on('pageerror', (e) => consoleErrors.push('pageerror: ' + e.message))

try {
  // 1) 物种工作台：羊(id=9) 提交存档
  await page.goto(`${BASE}/species_register`, { waitUntil: 'networkidle' })
  await page.waitForSelector('[data-testid="row-9"]', { timeout: 15000 })
  check('物种列表出现羊档案行 row-9', await page.locator('[data-testid="row-9"]').count() === 1)

  await page.click('[data-testid="action-9-存档记录"]')
  await page.waitForSelector('[data-testid="blocking-receipt"]', { timeout: 10000 })
  const receiptText = await page.locator('[data-testid="receipt-message"]').innerText()
  check('存档被拦截并显示回执文案（含羊/GPS-YANG-009）',
    receiptText.includes('羊') && receiptText.includes('GPS-YANG-009'), receiptText.slice(0, 120))
  const openBtn = page.locator('[data-testid="open-blocker-9"]')
  check('回执提供“打开实际拦住它的设备”按钮', await openBtn.count() === 1 && await openBtn.isVisible())
  await page.screenshot({ path: `${SHOT}/01-blocking-receipt.png`, fullPage: true })

  // 2) 从回执打开设备详情
  await openBtn.click()
  await page.waitForURL('**/tracking_device/9', { timeout: 10000 })
  await page.waitForSelector('[data-testid="device-detail-page"]', { timeout: 10000 })
  await page.waitForSelector('[data-testid="deployment-row-2"]', { timeout: 10000 })
  check('进入设备详情页 /tracking_device/9', page.url().includes('/tracking_device/9'), page.url())
  const histText = await page.locator('[data-testid="deployment-history"]').innerText()
  check('履历保留 D1 羊(已回收) 与 D2 藏羚羊(活动)',
    histText.includes('DEP-GPS-YANG-009-D1') && histText.includes('DEP-GPS-YANG-009-D2')
    && histText.includes('羊#YQ-021') && histText.includes('藏羚羊#A091'))
  check('两个组核对卡片齐全',
    await page.locator('[data-testid="group-card-羊组"]').count() === 1
    && await page.locator('[data-testid="group-card-藏羚羊组"]').count() === 1)
  const claCard = await page.locator('[data-testid="group-card-藏羚羊组"]').innerText()
  check('藏羚羊组显示本轮实际取得设备', claCard.includes('本轮实际取得设备'))
  const sheepCard0 = await page.locator('[data-testid="group-card-羊组"]').innerText()
  check('羊组显示现场已核验/待处置且有手续按钮',
    sheepCard0.includes('现场已核验')
    && await page.locator('[data-testid="group-action-羊组-confirm"]').count() === 1
    && await page.locator('[data-testid="group-action-羊组-handover"]').count() === 1)
  const speciesOptions = await page.locator('[data-testid="pickup-species"] option').count()
  check('新预约表单的物种档案下拉含全部物种(>=9)', speciesOptions >= 9, `options=${speciesOptions}`)
  await page.screenshot({ path: `${SHOT}/02-device-detail-initial.png`, fullPage: true })

  // 3) 羊组直接确认 → 双确认冲突内联回执
  await page.click('[data-testid="confirm-order-1"]')
  await page.waitForSelector('[data-testid="conflict-inline-1"]', { timeout: 10000 })
  const conflictText = await page.locator('[data-testid="conflict-inline-1"]').innerText()
  check('未交接直接确认被拒并显示 DEPLOYMENT_CONFLICT 文案',
    conflictText.includes('不能同时向两个已核现场组确认部署') || conflictText.includes('冲突'),
    conflictText.slice(0, 160))
  await page.screenshot({ path: `${SHOT}/03-conflict.png`, fullPage: true })

  // 4) 办理实地交接
  await page.click('[data-testid="conflict-handover-1"]')
  await page.waitForFunction(() => {
    const el = document.querySelector('[data-testid="detail-message"]')
    return el && el.textContent && el.textContent.includes('实地交接') && el.className.includes('msg-ok')
  }, { timeout: 10000 })
  await page.waitForSelector('[data-testid="deployment-row-3"]', { timeout: 10000 })
  const hist2 = await page.locator('[data-testid="deployment-history"]').innerText()
  check('交接后新增 D3 羊活动部署，D2 变已交接且记录保留',
    hist2.includes('DEP-GPS-YANG-009-D3') && hist2.includes('已交接') && hist2.includes('DEP-GPS-YANG-009-D2'))
  const sheepCard1 = await page.locator('[data-testid="group-card-羊组"]').innerText()
  check('交接后羊组标记为本轮实际取得设备', sheepCard1.includes('本轮实际取得设备')
    && sheepCard1.includes('DEP-GPS-YANG-009-D3'))
  await page.screenshot({ path: `${SHOT}/04-after-handover.png`, fullPage: true })

  // 5) 回到物种工作台再次存档 → 羊在用仍被拦
  await page.goto(`${BASE}/species_register`, { waitUntil: 'networkidle' })
  await page.waitForSelector('[data-testid="row-9"]', { timeout: 15000 })
  await page.click('[data-testid="action-9-存档记录"]')
  await page.waitForSelector('[data-testid="blocking-receipt"]', { timeout: 10000 })
  const receipt2 = await page.locator('[data-testid="receipt-message"]').innerText()
  check('交接后羊实际在用，再次存档仍被拦截', receipt2.includes('羊'), receipt2.slice(0, 100))
  await page.screenshot({ path: `${SHOT}/05-receipt-still-blocked.png`, fullPage: true })
  await page.click('[data-testid="dismiss-receipt"]')
  await page.waitForSelector('[data-testid="blocking-receipt"]', { state: 'detached' })

  // 6) 设备页回收 → 存档成功
  await page.goto(`${BASE}/tracking_device/9`, { waitUntil: 'networkidle' })
  await page.waitForSelector('[data-testid="recycle-device"]', { timeout: 15000 })
  await page.click('[data-testid="recycle-device"]')
  await page.waitForFunction(() => {
    const el = document.querySelector('[data-testid="detail-message"]')
    return el && el.textContent && el.className.includes('msg-ok')
  }, { timeout: 10000 })
  await page.goto(`${BASE}/species_register`, { waitUntil: 'networkidle' })
  await page.waitForSelector('[data-testid="row-9"]', { timeout: 15000 })
  await page.click('[data-testid="action-9-存档记录"]')
  await page.waitForTimeout(1200)
  const row9 = await page.locator('[data-testid="row-9"]').innerText()
  check('回收后羊存档成功（行内状态=已存档，无回执）',
    row9.includes('已存档') && await page.locator('[data-testid="blocking-receipt"]').count() === 0,
    row9.replace(/\s+/g, ' ').slice(0, 120))
  await page.screenshot({ path: `${SHOT}/06-sheep-archived.png`, fullPage: true })

  // 7) 控制台无 Vue/运行时错误（忽略网络 favicon 等）
  const realErrors = consoleErrors.filter((e) => !e.includes('favicon') && !e.includes('Failed to load resource'))
  check('浏览器控制台无应用错误', realErrors.length === 0, realErrors.slice(0, 3).join(' | '))
} catch (e) {
  console.error('WALKTHROUGH EXCEPTION:', e)
  await page.screenshot({ path: `${SHOT}/error.png`, fullPage: true }).catch(() => {})
  results.push({ name: 'walkthrough exception', ok: false, extra: String(e) })
} finally {
  await browser.close()
}

const failed = results.filter((r) => !r.ok)
console.log(`\nUI WALKTHROUGH: ${results.length - failed.length}/${results.length} passed`)
process.exit(failed.length ? 1 : 0)
