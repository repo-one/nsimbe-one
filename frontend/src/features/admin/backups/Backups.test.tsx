import axe from 'axe-core'
import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { AXE_OPTIONS, labelInNameProblems } from '../../../test/axeLabelInName'
import { fail, mockApi, ok } from '../../../test/mockApi'
import { renderApp } from '../../../test/renderApp'
import { backup, backupReaderMe, nobodyMe, routes, sysAdminMe } from '../../audit/log/p8bFixtures'
import { backupStatus } from './backupStatus'

const LABELS = ['A backup is called recoverable only after it has been restored into a temporary database and verified.', 'Restoring over the live database is an offline command-line script, not an API.']
const list = (items: ReturnType<typeof backup>[], allowed = ['create']) => ok({ items, total: items.length, allowed_actions: allowed, labels: LABELS })
const verified = (id: number) =>
  backup(id, { verify_status: 'verified', recoverable: true, verified_at: '2026-11-05T08:00:00Z', verified_by: { id: 60, full_name: 'Sam Admin', job_title: 'System Administrator' }, status_text: 'Recoverable — restored and verified at 2026-11-05 08:00 UTC', allowed_actions: [] })

describe('the backups screen', () => {
  it('shows Recoverable only for a verified backup, and Not yet verified or failed for the rest', async () => {
    mockApi(
      routes(sysAdminMe, {
        'GET /backups': list([
          verified(3),
          backup(2, { verify_status: 'failed', verify_detail: 'Row count differs in journal_headers: 12 recorded, 11 restored.', status_text: 'Verification failed', allowed_actions: [] }),
          backup(1),
        ]),
      }),
    )
    renderApp('/admin/backups?entity=MCUK')

    expect(await screen.findByTestId('backup-3-verify-status')).toHaveTextContent('Recoverable')
    expect(screen.getByTestId('backup-3-verify-status')).toHaveTextContent('restored and verified')
    expect(screen.getByTestId('backup-2-verify-status')).toHaveTextContent('Verification failed')
    expect(screen.getByTestId('backup-2-verify-status')).not.toHaveTextContent(/^Recoverable/)
    expect(screen.getByTestId('backup-2-verify-detail')).toHaveTextContent('Row count differs in journal_headers')
    expect(screen.getByTestId('backup-1-verify-status')).toHaveTextContent('Not yet verified')
    expect(screen.getByTestId('backup-1-verify-status')).not.toHaveTextContent('Recoverable')
    expect(screen.getAllByRole('button', { name: /^Verify / })).toHaveLength(1)
  })

  it('never calls a backup recoverable on the API flag alone', () => {
    const lying = backup(9, { recoverable: true, status_text: 'Recoverable — restored and verified at 2026-11-05 08:00 UTC', verify_status: 'not_verified', verified_at: null })
    expect(backupStatus(lying)).toEqual({ recoverable: false, text: 'Not yet verified' })
    const noTime = backup(9, { recoverable: true, verify_status: 'verified', verified_at: null })
    expect(backupStatus(noTime).recoverable).toBe(false)
    expect(backupStatus(verified(9)).recoverable).toBe(true)
  })

  it('states that restoring the live database is a command-line script, not something the page does', async () => {
    mockApi(routes(sysAdminMe, { 'GET /backups': list([backup(1)]) }))
    renderApp('/admin/backups?entity=MCUK')
    const note = await screen.findByTestId('backup-restore-note')
    expect(note).toHaveTextContent('restore_db.py')
    expect(note).toHaveTextContent('command-line script')
    expect(screen.queryByRole('button', { name: /restore the live|restore now/i })).not.toBeInTheDocument()
    expect(await screen.findByTestId('backup-labels')).toHaveTextContent('recoverable only after')
  })

  it('creates a backup after a confirmation and says it is not yet recoverable', async () => {
    const user = userEvent.setup()
    let created = 0
    let items = [] as ReturnType<typeof backup>[]
    mockApi(
      routes(sysAdminMe, {
        'GET /backups': () => list(items),
        'POST /backups': () => {
          created += 1
          items = [backup(1)]
          return { status: 201, body: items[0] }
        },
      }),
    )
    renderApp('/admin/backups?entity=MCUK')
    expect(await screen.findByText('No backups have been made')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Create a backup' }))
    const dialog = await screen.findByRole('dialog', { name: 'Create a backup now?' })
    await user.click(within(dialog).getByRole('button', { name: 'Create the backup' }))

    expect(await screen.findByText(/was created. It is not yet verified, so it is not recoverable yet/)).toBeInTheDocument()
    expect(created).toBe(1)
    expect(await screen.findByTestId('backup-1-verify-status')).toHaveTextContent('Not yet verified')
  })

  it('shows an unusable backup directory honestly and keeps the dialog open', async () => {
    const user = userEvent.setup()
    mockApi(
      routes(sysAdminMe, {
        'GET /backups': list([]),
        'POST /backups': fail(422, 'backup_dir_unusable', 'The backup directory cannot be used (PermissionError: denied). Check NSIMBE_BACKUP_DIR.'),
      }),
    )
    renderApp('/admin/backups?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Create a backup' }))
    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Create the backup' }))

    expect(await within(dialog).findByRole('alert')).toHaveTextContent('The backup directory cannot be used (PermissionError: denied). Check NSIMBE_BACKUP_DIR.')
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })

  it('verifies by restoring into a temporary database and then shows the backup as recoverable', async () => {
    const user = userEvent.setup()
    let current = backup(1)
    mockApi(
      routes(sysAdminMe, {
        'GET /backups': () => list([current]),
        'POST /backups/1/verify': () => {
          current = verified(1)
          return ok(current)
        },
      }),
    )
    renderApp('/admin/backups?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: 'Verify nsimbe-backup-1.sqlite3' }))
    const dialog = await screen.findByRole('dialog')
    expect(dialog).toHaveTextContent('temporary database')
    expect(dialog).toHaveTextContent('live database is not touched')
    await user.click(within(dialog).getByRole('button', { name: 'Restore and verify' }))

    expect(await screen.findByText(/was restored into a temporary database and verified. It is recoverable./)).toBeInTheDocument()
    expect(await screen.findByTestId('backup-1-verify-status')).toHaveTextContent('Recoverable')
    expect(screen.queryByRole('button', { name: /^Verify / })).not.toBeInTheDocument()
  })

  it('reports a failed verification as a failure with the differences, never as recoverable', async () => {
    const user = userEvent.setup()
    let current = backup(1)
    mockApi(
      routes(sysAdminMe, {
        'GET /backups': () => list([current]),
        'POST /backups/1/verify': () => {
          current = backup(1, { verify_status: 'failed', verify_detail: 'Alembic revision differs.', status_text: 'Verification failed', allowed_actions: [] })
          return ok(current)
        },
      }),
    )
    renderApp('/admin/backups?entity=MCUK')
    await user.click(await screen.findByRole('button', { name: /^Verify / }))
    await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Restore and verify' }))

    expect(await screen.findByText(/did not succeed: Alembic revision differs. It is not recoverable./)).toBeInTheDocument()
    expect(await screen.findByTestId('backup-1-verify-status')).toHaveTextContent('Verification failed')
  })

  it('shows a reader the history with no create or verify buttons', async () => {
    mockApi(routes(backupReaderMe, { 'GET /backups': list([backup(1, { allowed_actions: [] })], []) }))
    renderApp('/admin/backups?entity=MCUK')
    expect(await screen.findByTestId('backup-1-verify-status')).toHaveTextContent('Not yet verified')
    expect(screen.queryByRole('button', { name: 'Create a backup' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Verify / })).not.toBeInTheDocument()
    expect(screen.getByText(/Creating and verifying backups is for the System Administrator/)).toBeInTheDocument()
  })

  it('shows an error with Retry, and is restricted without backups.read and makes no request', async () => {
    const user = userEvent.setup()
    let calls = 0
    mockApi(
      routes(sysAdminMe, {
        'GET /backups': () => {
          calls += 1
          return calls === 1 ? fail(500, 'server_error', 'Down') : list([])
        },
      }),
    )
    const view = renderApp('/admin/backups?entity=MCUK')
    expect(await screen.findByText('Could not load the backup history')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    expect(await screen.findByText('No backups have been made')).toBeInTheDocument()
    view.unmount()

    const server = mockApi(routes(nobodyMe))
    renderApp('/admin/backups?entity=MCUK')
    expect(await screen.findByTestId('restricted-state')).toHaveTextContent('backups.read')
    expect(server.calls.filter((call) => call.includes('/backups'))).toEqual([])
  })

  it('is listed in the Administration sections, marked Restricted without backups.read', async () => {
    mockApi(routes(nobodyMe))
    renderApp('/admin/backups?entity=MCUK')
    const sections = await screen.findByRole('navigation', { name: 'Administration sections' })
    expect(within(sections).getByRole('link', { name: /Backups/ })).toHaveTextContent('Restricted')
  })

  it('has no serious axe violation and no label-in-name problem', async () => {
    mockApi(routes(sysAdminMe, { 'GET /backups': list([verified(3), backup(1)]) }))
    const view = renderApp('/admin/backups?entity=MCUK')
    await screen.findByTestId('backup-1-verify-status')
    const results = await axe.run(view.container, AXE_OPTIONS)
    expect(results.violations.filter((violation) => violation.impact === 'serious' || violation.impact === 'critical')).toEqual([])
    expect(await labelInNameProblems(view.container)).toEqual([])
  })
})
