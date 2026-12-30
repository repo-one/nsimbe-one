import { describe, expect, it } from 'vitest'
import { makePeriods } from '../../test/fixtures'
import {
  AUDIT_SECTIONS,
  MAX_EVIDENCE_BYTES,
  auditLandingPath,
  checkEvidenceFile,
  choosePeriod,
  extensionOf,
  measuredLabel,
  readFileBase64,
  readFileHead,
  sizeText,
} from './auditCommon'

const PDF_HEAD = Uint8Array.from([0x25, 0x50, 0x44, 0x46, 0x2d, 0x31])
const PNG_HEAD = Uint8Array.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])
const JPG_HEAD = Uint8Array.from([0xff, 0xd8, 0xff, 0xe0])
const NONE = new Uint8Array()

describe('evidence file checks', () => {
  it('accepts PDF, PNG, JPEG, CSV and TXT by extension and first bytes and maps the content type from the extension', () => {
    expect(checkEvidenceFile({ name: 'a.pdf', size: 10 }, PDF_HEAD)).toEqual({ ok: true, contentType: 'application/pdf' })
    expect(checkEvidenceFile({ name: 'A.PNG', size: 10 }, PNG_HEAD)).toEqual({ ok: true, contentType: 'image/png' })
    expect(checkEvidenceFile({ name: 'a.jpg', size: 10 }, JPG_HEAD)).toEqual({ ok: true, contentType: 'image/jpeg' })
    expect(checkEvidenceFile({ name: 'a.jpeg', size: 10 }, JPG_HEAD)).toEqual({ ok: true, contentType: 'image/jpeg' })
    expect(checkEvidenceFile({ name: 'a.csv', size: 10 }, NONE)).toEqual({ ok: true, contentType: 'text/csv' })
    expect(checkEvidenceFile({ name: 'a.txt', size: 10 }, NONE)).toEqual({ ok: true, contentType: 'text/plain' })
  })

  it('rejects other types, a body that does not match its extension, an empty file and a file over 2 MB', () => {
    expect(checkEvidenceFile({ name: 'a.exe', size: 10 }, NONE)).toMatchObject({ ok: false, error: expect.stringContaining('not accepted') })
    expect(checkEvidenceFile({ name: 'noextension', size: 10 }, NONE)).toMatchObject({ ok: false })
    expect(checkEvidenceFile({ name: 'a.pdf', size: 10 }, PNG_HEAD)).toEqual({ ok: false, error: 'The content of this file is not a PDF, whatever its name says.' })
    expect(checkEvidenceFile({ name: 'a.png', size: 10 }, PDF_HEAD)).toMatchObject({ ok: false })
    expect(checkEvidenceFile({ name: 'a.txt', size: 0 }, NONE)).toEqual({ ok: false, error: 'The file is empty.' })
    expect(checkEvidenceFile({ name: 'a.txt', size: MAX_EVIDENCE_BYTES }, NONE)).toMatchObject({ ok: true })
    expect(checkEvidenceFile({ name: 'a.txt', size: MAX_EVIDENCE_BYTES + 1 }, NONE)).toEqual({ ok: false, error: 'The file is larger than 2 MB.' })
  })

  it('reads a file as base64 and its first bytes', async () => {
    const file = new File(['%PDF-1.4 hello'], 'a.pdf')
    expect(await readFileBase64(file)).toBe(btoa('%PDF-1.4 hello'))
    expect(Array.from(await readFileHead(file)).slice(0, 5)).toEqual(Array.from(PDF_HEAD).slice(0, 5))
  })

  it('names sizes in plain words and takes the extension in lower case', () => {
    expect(sizeText(10)).toBe('10 bytes')
    expect(sizeText(2048)).toBe('2 KB')
    expect(sizeText(1536)).toBe('1.5 KB')
    expect(sizeText(2 * 1024 * 1024)).toBe('2 MB')
    expect(extensionOf('Report.Final.PDF')).toBe('.pdf')
    expect(extensionOf('none')).toBe('')
  })
})

describe('wording and navigation', () => {
  it('humanises a measured key the UI does not know instead of dropping it', () => {
    expect(measuredLabel('balance_minor')).toBe('Balance')
    expect(measuredLabel('some_new_check_minor')).toBe('Some new check')
    expect(measuredLabel('plain_value')).toBe('Plain value')
  })

  it('opens Audit and Controls on the first section the caller holds the permission for', () => {
    expect(AUDIT_SECTIONS.map((section) => section.path)).toEqual(['/audit/close', '/audit/controls', '/audit/log', '/audit/findings', '/audit/compliance', '/audit/access'])
    expect(auditLandingPath(['controls.read', 'audit.read'])).toBe('/audit/close')
    expect(auditLandingPath(['audit.read'])).toBe('/audit/log')
    expect(auditLandingPath(['findings.read'])).toBe('/audit/findings')
    expect(auditLandingPath(['compliance.read'])).toBe('/audit/compliance')
    expect(auditLandingPath(['access.read'])).toBe('/audit/access')
    expect(auditLandingPath([])).toBe('/audit/close')
  })

  it('chooses the requested period, else the current one, else the first', () => {
    const periods = makePeriods(1, 2026)
    expect(choosePeriod(periods, periods[3]!.id, periods[1]!.id)?.id).toBe(periods[3]!.id)
    expect(choosePeriod(periods, 999999, periods[1]!.id)?.id).toBe(periods[1]!.id)
    expect(choosePeriod(periods, undefined, undefined)?.id).toBe(periods[0]!.id)
    expect(choosePeriod([], undefined, undefined)).toBeUndefined()
  })
})
