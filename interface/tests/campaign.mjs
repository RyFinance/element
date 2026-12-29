import { chromium } from 'playwright-core'
import assert from 'node:assert/strict'
const browser = await chromium.launch({
  channel: 'chrome',
  headless: true,
  args: ['--enable-unsafe-swiftshader'],
})
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.goto('http://127.0.0.1:8767/')
  await page.locator('canvas').waitFor()
  await page.getByRole('button', { name: 'New campaign' }).first().click()
  await page.locator('[name=budget]').fill('2')
  await page.getByRole('button', { name: 'Inspect JSON' }).click()
  await page.getByRole('button', { name: 'Queue campaign' }).click()
  await page.locator('.run .badge.completed').first().waitFor({ timeout: 80000 })
  await page.locator('.run tbody tr').first().waitFor()
  assert.equal(await page.locator('.run tbody tr').count(), 2)
  const [dl] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('link', { name: 'Report' }).click(),
  ])
  assert.match(dl.suggestedFilename(), /\.zip$/)
  await page.locator('.run tbody tr').last().click()
  await page.locator('.timeline').waitFor()
  await page.getByTitle('Export selected structure').click()
  const [file] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('link', { name: 'CIF', exact: true }).click(),
  ])
  await page.keyboard.press('Escape')
  await page
    .locator('input[type=file]')
    .setInputFiles({
      name: 'roundtrip.cif',
      mimeType: 'chemical/x-cif',
      buffer: await (await import('node:fs/promises')).readFile(await file.path()),
    })
  await page.getByText('1 structures indexed').waitFor()
  assert.deepEqual(errors, [])
  console.log('Queued two candidates, opened trajectory, exported report and round-tripped selected CIF')
} finally {
  await browser.close()
}
