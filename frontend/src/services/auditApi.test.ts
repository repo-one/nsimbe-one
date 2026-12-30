import { readFileSync } from 'node:fs'
import { describe, expect, it, vi } from 'vitest'
import { fail, mockApi, ok, type Handler } from '../test/mockApi'
import { ApiError } from './api'
import { attachmentDownloadUrl, auditApi, auditLogExportUrl } from './auditApi'

/** Every Day 9 route of the OpenAPI document (the file the backend regenerates), as "METHOD /path". */
function day9Routes(): string[] {
  const spec = JSON.parse(readFileSync(`${process.cwd()}/../docs/api/openapi.json`, 'utf-8')) as { paths: Record<string, Record<string, unknown>> }
  const areas = ['/period-close', '/periods/{period_id}/reopen', '/controls', '/control-tests', '/attachments', '/audit-logs', '/audit-trail', '/audit-findings', '/audit-actions', '/compliance-calendar', '/access', '/approval-matrix', '/backups']
  const routes: string[] = []
  for (const [path, operations] of Object.entries(spec.paths)) {
    const short = path.replace(/^\/api\/v1/, '')
    if (!areas.some((area) => short === area || short.startsWith(`${area}/`))) continue
    for (const method of Object.keys(operations)) routes.push(`${method.toUpperCase()} ${short}`)
  }
  return routes.sort()
}

const EMPTY: Handler = ok({})

/** What each service method calls: "METHOD /path" with the path as the API's OpenAPI template (ids replaced by {id}). */
const CALLS: [string, () => Promise<unknown>, string][] = [
  ['closePage', () => auditApi.closePage(1, 13), 'GET /period-close?company_id=1&period_id=13'],
  ['attemptClose', () => auditApi.attemptClose(1, 13), 'POST /period-close/attempts'],
  ['closeAttempt', () => auditApi.closeAttempt(5), 'GET /period-close/attempts/5'],
  ['reopenPeriod', () => auditApi.reopenPeriod(13, 'Late correction'), 'POST /periods/13/reopen'],
  ['controls', () => auditApi.controls(1), 'GET /controls?company_id=1'],
  ['controls (category)', () => auditApi.controls(1, 'key'), 'GET /controls?company_id=1&category=key'],
  ['control', () => auditApi.control(4), 'GET /controls/4'],
  ['control (period)', () => auditApi.control(4, 13), 'GET /controls/4?period_id=13'],
  ['controlTests', () => auditApi.controlTests(1, { control_id: 4, period_id: 13, status: 'submitted' }), 'GET /control-tests?company_id=1&control_id=4&period_id=13&status=submitted'],
  ['createControlTest', () => auditApi.createControlTest({ control_id: 4, period_id: 13, result: 'effective' }), 'POST /control-tests'],
  ['controlTest', () => auditApi.controlTest(7), 'GET /control-tests/7'],
  ['updateControlTest', () => auditApi.updateControlTest(7, { steps: 'x' }), 'PUT /control-tests/7'],
  ['addControlTestEvidence', () => auditApi.addControlTestEvidence(7, { description: 'x' }), 'POST /control-tests/7/evidence'],
  ['submitControlTest', () => auditApi.submitControlTest(7), 'POST /control-tests/7/submit'],
  ['signOffControlTest', () => auditApi.signOffControlTest(7, 'ok'), 'POST /control-tests/7/signoff'],
  ['returnControlTest', () => auditApi.returnControlTest(7, 'why'), 'POST /control-tests/7/return'],
  ['uploadAttachment', () => auditApi.uploadAttachment({ company_id: 1, filename: 'a.txt', content_type: 'text/plain', content_base64: 'eA==' }), 'POST /attachments'],
  ['attachment', () => auditApi.attachment(9), 'GET /attachments/9'],
  ['auditLogs', () => auditApi.auditLogs({ company_id: 1, user_id: 3, action: 'period.close', entity_type: 'period', date_from: '2026-10-01', date_to: '2026-10-31' }, { limit: 50, offset: 100 }), 'GET /audit-logs?company_id=1&user_id=3&action=period.close&entity_type=period&date_from=2026-10-01&date_to=2026-10-31&limit=50&offset=100'],
  ['auditLogs (no filters)', () => auditApi.auditLogs({}), 'GET /audit-logs'],
  ['auditTrail', () => auditApi.auditTrail('journal', '12', 1), 'GET /audit-trail?entity_type=journal&entity_id=12&company_id=1'],
  ['findings', () => auditApi.findings(1, { status: 'open', severity: 'high', owner_user_id: 5, overdue: true }), 'GET /audit-findings?company_id=1&status=open&severity=high&owner_user_id=5&overdue=true'],
  ['findings (overdue off)', () => auditApi.findings(1, { overdue: false }), 'GET /audit-findings?company_id=1'],
  ['raiseFinding', () => auditApi.raiseFinding({ company_id: 1, title: 't', severity: 'low', description: 'd', recommendation: 'r', owner_user_id: 5 }), 'POST /audit-findings'],
  ['finding', () => auditApi.finding(3), 'GET /audit-findings/3'],
  ['addFindingAction', () => auditApi.addFindingAction(3, { description: 'd', owner_user_id: 5, due_date: '2026-12-01' }), 'POST /audit-findings/3/actions'],
  ['completeFindingAction', () => auditApi.completeFindingAction(8, { note: 'done' }), 'POST /audit-actions/8/complete'],
  ['addFindingEvidence', () => auditApi.addFindingEvidence(3, { attachment_id: 9 }), 'POST /audit-findings/3/evidence'],
  ['respondToFinding', () => auditApi.respondToFinding(3), 'POST /audit-findings/3/respond'],
  ['remediateFinding', () => auditApi.remediateFinding(3), 'POST /audit-findings/3/remediate'],
  ['closeFinding', () => auditApi.closeFinding(3, { comment: 'verified' }), 'POST /audit-findings/3/close'],
  ['complianceCalendar', () => auditApi.complianceCalendar(1, { date_from: '2026-10-01', date_to: '2026-12-31', status: 'overdue' }), 'GET /compliance-calendar?company_id=1&date_from=2026-10-01&date_to=2026-12-31&status=overdue'],
  ['completeComplianceItem', () => auditApi.completeComplianceItem(2, { reference: 'REC-1' }), 'POST /compliance-calendar/2/complete'],
  ['rolePermissions', () => auditApi.rolePermissions(), 'GET /access/role-permissions'],
  ['accessUsers', () => auditApi.accessUsers(1), 'GET /access/users?company_id=1'],
  ['sodConflicts', () => auditApi.sodConflicts(1), 'GET /access/sod-conflicts?company_id=1'],
  ['approvalMatrix', () => auditApi.approvalMatrix(1), 'GET /approval-matrix?company_id=1'],
  ['backups', () => auditApi.backups(), 'GET /backups'],
  ['createBackup', () => auditApi.createBackup(), 'POST /backups'],
  ['verifyBackup', () => auditApi.verifyBackup(4), 'POST /backups/4/verify'],
]

describe('the Day 9 service', () => {
  it('makes exactly the request each method documents (method, path, query)', async () => {
    for (const [name, call, expected] of CALLS) {
      const server = mockApi({ [expected]: EMPTY })
      await call()
      expect(server.calls, name).toEqual([expected])
      expect(server.unmatched, name).toEqual([])
    }
  })

  it('covers every Day 9 route of the OpenAPI document (38), the CSV export and the download as links', () => {
    const covered = new Set<string>()
    const template = (key: string) =>
      key
        .split('?')[0]!
        .replace(/\/(attempts|controls|control-tests|attachments|audit-findings|audit-actions|compliance-calendar|backups|periods)\/\d+/g, '/$1/{id}')
    for (const [, , expected] of CALLS) covered.add(template(expected))
    covered.add('GET /audit-logs/export')
    covered.add('GET /attachments/{id}/download')
    const spec = day9Routes().map((route) => route.replace(/\{[a-z_]+\}/g, '{id}'))
    expect(spec).toHaveLength(38)
    expect(spec.filter((route) => !covered.has(route))).toEqual([])
  })

  it('sends request bodies as JSON exactly as the API defines them', async () => {
    const seen: Record<string, unknown> = {}
    const record = (name: string): Handler => ({ body }) => {
      seen[name] = body
      return ok({})
    }
    mockApi({
      'POST /period-close/attempts': record('attempt'),
      'POST /periods/13/reopen': record('reopen'),
      'POST /control-tests/7/signoff': record('signoff'),
      'POST /control-tests/7/return': record('return'),
      'POST /attachments': record('attachment'),
      'POST /control-tests/7/submit': record('submit'),
    })
    await auditApi.attemptClose(1, 13)
    await auditApi.reopenPeriod(13, 'Late correction')
    await auditApi.signOffControlTest(7)
    await auditApi.returnControlTest(7, 'Sample too small')
    await auditApi.uploadAttachment({ company_id: 1, filename: 'a.txt', content_type: 'text/plain', content_base64: 'eA==' })
    await auditApi.submitControlTest(7)
    expect(seen).toEqual({
      attempt: { company_id: 1, period_id: 13 },
      reopen: { reason: 'Late correction' },
      signoff: { comment: null },
      return: { reason: 'Sample too small' },
      attachment: { company_id: 1, filename: 'a.txt', content_type: 'text/plain', content_base64: 'eA==' },
      submit: undefined,
    })
    const [, init] = vi.mocked(fetch).mock.calls[0] ?? []
    expect((init as RequestInit).headers).toMatchObject({ 'Content-Type': 'application/json' })
  })

  it('builds the CSV export and download links with the same filters as the viewer', () => {
    expect(auditLogExportUrl({ company_id: 1, action: 'period.close', date_from: '2026-10-01' })).toBe('/api/v1/audit-logs/export?company_id=1&action=period.close&date_from=2026-10-01')
    expect(auditLogExportUrl({})).toBe('/api/v1/audit-logs/export')
    expect(auditLogExportUrl({ entity_type: '', action: '' })).toBe('/api/v1/audit-logs/export')
    expect(attachmentDownloadUrl(77)).toBe('/api/v1/attachments/77/download')
  })

  it.each([
    [403, 'segregation_of_duties', 'POST /control-tests/7/signoff', () => auditApi.signOffControlTest(7)],
    [403, 'approval_limit_exceeded', 'POST /period-close/attempts', () => auditApi.attemptClose(1, 13)],
    [409, 'period_already_closed', 'POST /period-close/attempts', () => auditApi.attemptClose(1, 13)],
    [409, 'invalid_status', 'POST /control-tests/7/submit', () => auditApi.submitControlTest(7)],
    [422, 'attachment_rejected', 'POST /attachments', () => auditApi.uploadAttachment({ company_id: 1, filename: 'a.exe', content_type: 'text/plain', content_base64: 'eA==' })],
  ] as const)('turns %i %s into an ApiError carrying the server message and detail', async (status, code, key, call) => {
    mockApi({ [key]: fail(status, code, `Server says ${code}.`) })
    const error = await call().catch((caught: unknown) => caught)
    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ status, code, message: `Server says ${code}.` })
  })

  it('turns a 422 validation array into per-field issues without the "body" prefix', async () => {
    mockApi({ 'POST /periods/13/reopen': { status: 422, body: { detail: [{ loc: ['body', 'reason'], msg: 'too short', type: 'string_too_short' }] } } })
    const error = (await auditApi.reopenPeriod(13, 'a').catch((caught: unknown) => caught)) as ApiError
    expect(error.code).toBe('validation_error')
    expect(error.issues).toEqual([{ loc: ['reason'], message: 'too short' }])
  })

  it('reports an unreachable server as a network_error', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
    await expect(auditApi.backups()).rejects.toMatchObject({ status: 0, code: 'network_error' })
  })
})
