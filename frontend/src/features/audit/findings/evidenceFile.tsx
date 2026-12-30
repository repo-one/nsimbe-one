import { useId, useState, type ChangeEvent, type ReactNode } from 'react'
import { ConfirmDialog } from '../../gl/GlUi'
import { FormField } from '../../documents/FormKit'
import { EVIDENCE_ACCEPT, EVIDENCE_HINT, sizeText } from '../auditCommon'
import { fileProblem, hasFile, uploadChosen, useChosenFile, type ChosenFile } from './evidenceUpload'

/** The file input with the type and size rules, its refusal reason and a line confirming an accepted file. */
export function EvidenceFileField({
  chosen,
  onChange,
  required = false,
  label = 'Evidence file',
  error,
  hint = EVIDENCE_HINT,
}: {
  chosen: ChosenFile
  onChange: (event: ChangeEvent<HTMLInputElement>) => void
  required?: boolean
  label?: string
  error?: string
  hint?: string
}) {
  const id = useId()
  return (
    <>
      <FormField id={id} label={label} required={required} hint={hint} error={error ?? fileProblem(chosen)}>
        {(props) => <input {...props} type="file" className="field" accept={EVIDENCE_ACCEPT} onChange={onChange} />}
      </FormField>
      {hasFile(chosen) ? (
        <p className="meta" data-testid="evidence-file-ok">
          {chosen.file.name}, {sizeText(chosen.file.size)}, accepted as {chosen.contentType}. The server checks it again when it is uploaded.
        </p>
      ) : null}
    </>
  )
}

/**
 * A confirmation dialog with a note (or reference) and an optional evidence file. The file is uploaded first, then
 * `onSubmit(note, attachmentId)` runs; any failure keeps the dialog open with the server's message.
 */
export function NoteFileDialog({
  title,
  description,
  confirmLabel,
  noteLabel,
  noteHint,
  multiline = true,
  maxLength,
  noteRequired = true,
  fileCountsAsNote = false,
  companyId,
  extra,
  onSubmit,
  onCancel,
}: {
  title: string
  description: string
  confirmLabel: string
  noteLabel: string
  noteHint?: string
  multiline?: boolean
  maxLength: number
  noteRequired?: boolean
  /** A chosen file satisfies the note (compliance: a reference or evidence). */
  fileCountsAsNote?: boolean
  companyId: number
  extra?: ReactNode
  onSubmit: (note: string, attachmentId: number | undefined) => Promise<void>
  onCancel: () => void
}) {
  const id = useId()
  const file = useChosenFile()
  const [note, setNote] = useState('')
  const [error, setError] = useState<string | undefined>()

  async function confirm() {
    const text = note.trim()
    let problem: string | undefined
    if (noteRequired && text === '' && !(fileCountsAsNote && hasFile(file.chosen))) {
      problem = fileCountsAsNote ? `Enter the ${noteLabel.toLowerCase()} or attach a file.` : `Enter the ${noteLabel.toLowerCase()}.`
    } else if (text.length > maxLength) {
      problem = `Use at most ${maxLength} characters.`
    } else if (fileProblem(file.chosen)) {
      problem = fileProblem(file.chosen)
    }
    setError(problem)
    if (problem) throw new Error(problem)
    const attachmentId = await uploadChosen(file.chosen, companyId)
    await onSubmit(text, attachmentId)
  }

  return (
    <ConfirmDialog title={title} description={description} confirmLabel={confirmLabel} onConfirm={confirm} onCancel={onCancel}>
      {extra}
      <FormField id={id} label={noteLabel} required={noteRequired && !fileCountsAsNote} hint={noteHint} error={error}>
        {(props) =>
          multiline ? (
            <textarea {...props} className="field min-h-20 py-1" rows={3} maxLength={maxLength} value={note} onChange={(event) => setNote(event.target.value)} />
          ) : (
            <input {...props} type="text" className="field" maxLength={maxLength} value={note} onChange={(event) => setNote(event.target.value)} />
          )
        }
      </FormField>
      <EvidenceFileField chosen={file.chosen} onChange={(event) => void file.onChange(event)} />
    </ConfirmDialog>
  )
}
