import { emptyAssignmentForm, validateAssignment, type AssignmentFormState } from '../features/contractors/contractorForm'

/** A valid assignment form with `changes` applied: is it accepted? */
export function assignmentFormIsValid(changes: Partial<AssignmentFormState>): boolean {
  const form: AssignmentFormState = {
    ...emptyAssignmentForm('CON-UK-OKAFOR'),
    projectCode: 'LCT',
    description: 'Groundworks supervision',
    startDate: '2026-09-01',
    endDate: '2026-12-31',
    rate: '60.00',
    approver: 'michael.brennan',
    ...changes,
  }
  return validateAssignment(form, 2, 1).input !== null
}
