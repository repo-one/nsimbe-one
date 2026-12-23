import { expect, test } from '@playwright/test'
import { runMeta } from './support/helpers'

test('health endpoint through the web proxy reports the database and seed version', async ({ request }) => {
  const response = await request.get('/api/v1/health')
  expect(response.status()).toBe(200)
  const body = (await response.json()) as Record<string, unknown>
  const meta = runMeta()
  expect(body.status).toBe('ok')
  expect(body.database).toBe('ok')
  expect(body.seed_version).toBe(meta.seedVersion)
  expect(body.demo_date).toBe(meta.demoDate)
  expect(body.data_classification).toBe('synthetic')
  expect(typeof body.migration_revision).toBe('string')
})
