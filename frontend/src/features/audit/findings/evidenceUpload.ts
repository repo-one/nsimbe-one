import { useState, type ChangeEvent } from 'react'
import { auditApi } from '../../../services/auditApi'
import { checkEvidenceFile, readFileBase64, readFileHead } from '../auditCommon'

/** A file chosen for upload: accepted (with the content type the server will be told), refused with a reason, or nothing. */
export type ChosenFile = { file: File; contentType: string } | { problem: string } | null

export const hasFile = (chosen: ChosenFile): chosen is { file: File; contentType: string } => !!chosen && 'file' in chosen
export const fileProblem = (chosen: ChosenFile): string | undefined => (chosen && 'problem' in chosen ? chosen.problem : undefined)

/** Holds the chosen file and checks its extension, size and first bytes before anything is sent (the server checks again). */
export function useChosenFile() {
  const [chosen, setChosen] = useState<ChosenFile>(null)
  async function onChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    if (!file) {
      setChosen(null)
      return
    }
    const check = checkEvidenceFile(file, await readFileHead(file))
    setChosen(check.ok ? { file, contentType: check.contentType } : { problem: check.error })
  }
  return { chosen, onChange, reset: () => setChosen(null) }
}

/** Uploads the chosen file as base64 JSON (plan D11) and returns the attachment id; undefined when no file was chosen. */
export async function uploadChosen(chosen: ChosenFile, companyId: number): Promise<number | undefined> {
  if (!hasFile(chosen)) return undefined
  const attachment = await auditApi.uploadAttachment({
    company_id: companyId,
    filename: chosen.file.name,
    content_type: chosen.contentType,
    content_base64: await readFileBase64(chosen.file),
  })
  return attachment.id
}
