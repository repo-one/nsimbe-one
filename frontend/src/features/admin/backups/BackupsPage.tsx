import { useState } from 'react'
import { EmptyState, ResourceView } from '../../../components/DataState'
import { PageHeader } from '../../../components/PageHeader'
import { RequirePermission } from '../../../components/RequirePermission'
import { useAnnouncer, useAnnouncement } from '../../../hooks/useAnnouncer'
import { useResource } from '../../../hooks/useResource'
import { auditApi } from '../../../services/auditApi'
import { formatTimestamp, plural } from '../../../services/format'
import type { Backup } from '../../../types/audit'
import { sizeText } from '../../audit/auditCommon'
import { backupStatus } from './backupStatus'
import { RowTable } from '../../audit/log/RowTable'
import { Chip } from '../../bank/bankUi'
import { Note, ResultNotice } from '../../documents/DocumentUi'
import type { DetailResult } from '../../documents/documentCommon'
import { ConfirmDialog } from '../../gl/GlUi'

function StatusCell({ backup }: { backup: Backup }) {
  const status = backupStatus(backup)
  return (
    <span data-testid={`backup-${backup.id}-verify-status`}>
      <Chip label={status.text} tone={status.recoverable ? 'ok' : backup.verify_status === 'failed' ? 'attention' : 'closed'} />
      {backup.verify_status === 'failed' && backup.verify_detail ? (
        <span className="meta block whitespace-pre-wrap" data-testid={`backup-${backup.id}-verify-detail`}>
          {backup.verify_detail}
        </span>
      ) : null}
    </span>
  )
}

function Details({ backup }: { backup: Backup }) {
  const tables = Object.entries(backup.table_counts).sort(([a], [b]) => a.localeCompare(b))
  return (
    <details>
      <summary className="cursor-pointer">What it holds</summary>
      <dl className="mt-1 space-y-1">
        <div>
          <dt className="meta">SHA-256</dt>
          <dd className="code break-all" style={{ whiteSpace: 'normal', overflowWrap: 'anywhere' }}>
            {backup.sha256}
          </dd>
        </div>
        <div>
          <dt className="meta">Database revision</dt>
          <dd className="code code-wrap">{backup.alembic_revision}</dd>
        </div>
        <div>
          <dt className="meta">Ledger fingerprint</dt>
          <dd className="code break-all" style={{ whiteSpace: 'normal', overflowWrap: 'anywhere' }}>
            {backup.ledger_fingerprint}
          </dd>
        </div>
        <div>
          <dt className="meta">Rows in {plural(tables.length, 'table')}</dt>
          <dd>
            <ul className="columns-2 text-sm">
              {tables.map(([name, count]) => (
                <li key={name}>
                  <span className="code code-wrap">{name}</span> {count}
                </li>
              ))}
            </ul>
          </dd>
        </div>
      </dl>
    </details>
  )
}

type Dialog = { kind: 'create' } | { kind: 'verify'; backup: Backup } | null

function BackupsBody() {
  const { announce } = useAnnouncer()
  const [dialog, setDialog] = useState<Dialog>(null)
  const [result, setResult] = useState<DetailResult>(null)
  const resource = useResource('backups', (signal) => auditApi.backups(signal))
  useAnnouncement(resource.status === 'success' ? `${plural(resource.data?.total ?? 0, 'backup')} listed` : null)

  function finished(message: string, tone: 'ok' | 'error' = 'ok') {
    setDialog(null)
    setResult({ tone, message, focus: true })
    announce(message)
    resource.retry()
  }

  return (
    <>
      <PageHeader title="Backups">Copies of the whole database. A backup counts as recoverable only after it has been restored into a temporary database and checked against what was recorded when it was made.</PageHeader>
      <div className="space-y-5">
        <Note tone="info" testId="backup-restore-note">
          Restoring over the live database is not available in the application. It is a command-line script, <span className="code">scripts\restore_db.py</span>, run with the application stopped: it refuses to run while the API is reachable, takes a safety backup first, verifies the backup, swaps the file and verifies again.
        </Note>
        <ResultNotice key={result?.message ?? 'none'} result={result} />
        <ResourceView resource={resource} what="the backup history" rows={4}>
          {(page) => (
            <div className="space-y-3">
              {page.labels.length > 0 ? (
                <ul className="meta list-disc pl-5" data-testid="backup-labels">
                  {page.labels.map((label) => (
                    <li key={label}>{label}</li>
                  ))}
                </ul>
              ) : null}
              {page.allowed_actions.includes('create') ? (
                <button type="button" className="btn-primary" onClick={() => setDialog({ kind: 'create' })}>
                  Create a backup
                </button>
              ) : (
                <p className="meta">You can read the backup history. Creating and verifying backups is for the System Administrator.</p>
              )}
              {page.items.length === 0 ? (
                <EmptyState title="No backups have been made">Create one, then verify it. Until a backup has been restored and checked, it is not called recoverable.</EmptyState>
              ) : (
                <>
                  <p className="meta" data-testid="backups-count">
                    {plural(page.total, 'backup')}, newest first
                  </p>
                  <RowTable<Backup>
                    label="Backup history"
                    testId="backups-list"
                    rows={page.items}
                    rowKey={(backup) => backup.id}
                    rowTestId={(backup) => `backup-${backup.id}`}
                    columns={[
                      { key: 'file', header: 'Backup', rowHeader: true, cell: (backup) => <span className="code break-all" style={{ whiteSpace: 'normal', overflowWrap: 'anywhere' }}>{backup.file_name}</span> },
                      { key: 'made', header: 'Made', cell: (backup) => `${backup.created_by.full_name}, ${formatTimestamp(backup.created_at)}` },
                      { key: 'size', header: 'Size', cell: (backup) => sizeText(backup.size_bytes) },
                      { key: 'status', header: 'Recoverable?', cell: (backup) => <StatusCell backup={backup} /> },
                      {
                        key: 'verified',
                        header: 'Verified',
                        cell: (backup) => (backup.verified_at ? `${backup.verified_by?.full_name ?? 'Unknown'}, ${formatTimestamp(backup.verified_at)}` : 'Not verified'),
                      },
                      { key: 'details', header: 'Details', cell: (backup) => <Details backup={backup} /> },
                      {
                        key: 'do',
                        header: 'Next',
                        cell: (backup) =>
                          backup.allowed_actions.includes('verify') ? (
                            <button type="button" className="btn-secondary" onClick={() => setDialog({ kind: 'verify', backup })} aria-label={`Verify ${backup.file_name}`}>
                              Verify
                            </button>
                          ) : (
                            <span className="meta">No action</span>
                          ),
                      },
                    ]}
                  />
                </>
              )}
            </div>
          )}
        </ResourceView>
      </div>
      {dialog?.kind === 'create' ? (
        <ConfirmDialog
          title="Create a backup now?"
          description="This copies the running database into the backup folder. The copy is not recoverable until you verify it."
          confirmLabel="Create the backup"
          onCancel={() => setDialog(null)}
          onConfirm={async () => {
            const backup = await auditApi.createBackup()
            finished(`Backup ${backup.file_name} was created. It is not yet verified, so it is not recoverable yet.`)
          }}
        />
      ) : null}
      {dialog?.kind === 'verify' ? (
        <ConfirmDialog
          title={`Verify ${dialog.backup.file_name}?`}
          description="The file is restored into a temporary database, which is checked for integrity and compared with the revision, row counts and ledger fingerprint recorded when the backup was made. The live database is not touched. A backup is verified once."
          confirmLabel="Restore and verify"
          onCancel={() => setDialog(null)}
          onConfirm={async () => {
            const backup = await auditApi.verifyBackup(dialog.backup.id)
            const status = backupStatus(backup)
            if (status.recoverable) finished(`${backup.file_name} was restored into a temporary database and verified. It is recoverable.`)
            else finished(`Verification of ${backup.file_name} did not succeed: ${(backup.verify_detail ?? status.text).replace(/[.\s]+$/, '')}. It is not recoverable.`, 'error')
          }}
        />
      ) : null}
    </>
  )
}

/** `/admin/backups`: the backup history, create a backup, verify one by restoring it into a temporary database. */
export function BackupsPage() {
  return (
    <RequirePermission permission={['backups.read', 'backups.manage']} what="backups" scope="global">
      <BackupsBody />
    </RequirePermission>
  )
}
