import { chromium } from 'playwright-core'
import assert from 'node:assert/strict'
const browser = await chromium.launch({
  channel: 'chrome',
  headless: true,
  args: ['--enable-unsafe-swiftshader'],
})
try {
  const page = await browser.newPage({ viewport: { width: 1550, height: 980 } })
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('response', (r) => {
    if (r.status() >= 400) errors.push([r.url(), r.status()])
  })
  await page.goto(process.env.ELEMENT_URL || 'http://127.0.0.1:8765')
  const shot = async (name) => {
    await page.waitForTimeout(550)
    await page.screenshot({ path: 'docs/screenshots/' + name + '.png' })
  }
  await page.locator('canvas').waitFor({ timeout: 20000 })
  await page.locator('.timeline').waitFor()
  await shot('structure')
  await page.getByTitle('Previous frame').click()
  await page.getByTitle('Next frame').click()
  await page.getByRole('button', { name: 'Energy–volume' }).click()
  await page.locator('.plot circle').first().waitFor()
  await page.getByRole('button', { name: 'Discovery' }).click()
  await page.getByRole('button', { name: 'Pareto front' }).click()
  await shot('discovery')
  await page.getByRole('button', { name: 'Stability' }).click()
  await page.locator('.phaseList button').first().waitFor()
  await page.locator('.phaseList button').filter({ hasText: 'Ternary' }).last().click()
  await shot('stability')
  await page.getByRole('button', { name: 'Laboratory' }).click()
  await page.getByText('Policy history').waitFor()
  await page.getByRole('button', { name: 'New campaign' }).click()
  await page.locator('dialog form').waitFor()
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: 'Structures', exact: true }).click()
  await page.getByTitle('Compare structures').click()
  await page.locator('dialog .stack').first().click()
  assert.equal(await page.locator('canvas').count(), 2)
  await shot('comparison')
  console.log('Page errors', errors)
  assert.deepEqual(errors, [])
} finally {
  await browser.close()
}
