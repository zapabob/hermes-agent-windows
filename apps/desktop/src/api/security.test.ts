import { expect, it, vi } from 'vitest'

import { hermesApi } from './client'
import { inspectQuarantineItem, listQuarantineItems } from './security'

vi.mock('./client', () => ({
  hermesApi: vi.fn(async () => ({})),
  profileScoped: () => ({ profile: 'fixture' })
}))

it('routes read-only quarantine requests through the scoped client and encodes IDs', async () => {
  await listQuarantineItems()
  await listQuarantineItems(200)
  await inspectQuarantineItem('dummy #1')
  expect(vi.mocked(hermesApi).mock.calls).toEqual([
    [{ profile: 'fixture', path: '/api/security/quarantine' }],
    [{ profile: 'fixture', path: '/api/security/quarantine?offset=200&limit=50' }],
    [{ profile: 'fixture', path: '/api/security/quarantine/dummy%20%231' }]
  ])
})
