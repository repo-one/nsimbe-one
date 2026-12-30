import { PageHeader } from '../../../components/PageHeader'
import { RequirePermission } from '../../../components/RequirePermission'
import { Note } from '../../documents/DocumentUi'
import { useCompany } from '../../documents/documentCommon'
import { P_ACCESS_READ } from '../auditCommon'
import { AccessReviewSection, ApprovalMatrixSection, SodSection, UserAccessSection } from './AccessSections'
import { RoleMatrix } from './RoleMatrix'

/** `/audit/access`: who can do what, where duties conflict, who may approve how much, and the access review. Read-only. */
export function AccessPage() {
  const company = useCompany()
  return (
    <RequirePermission permission={P_ACCESS_READ} what="access and segregation of duties">
      <PageHeader title="Access and SoD">Who can do what in {company.code}, where two permissions in one person's hands conflict, and who may approve how much. Everything here is worked out live from the grants.</PageHeader>
      <div className="space-y-6">
        <Note tone="info" testId="access-no-editing">
          Roles and permissions cannot be edited in the application. Access is changed by migration or seed, and checked here by the segregation-of-duties report and the quarterly access review.
        </Note>
        <section aria-labelledby="access-sod-heading" className="space-y-3">
          <h2 id="access-sod-heading">Segregation-of-duties conflicts</h2>
          <SodSection />
        </section>
        <section aria-labelledby="access-matrix-heading" className="space-y-3">
          <h2 id="access-matrix-heading">Role and permission matrix</h2>
          <RoleMatrix />
        </section>
        <section aria-labelledby="access-users-heading" className="space-y-3">
          <h2 id="access-users-heading">Users and their access in {company.code}</h2>
          <UserAccessSection />
        </section>
        <section aria-labelledby="access-approval-heading" className="space-y-3">
          <h2 id="access-approval-heading">Approval matrix</h2>
          <ApprovalMatrixSection />
        </section>
        <section aria-labelledby="access-review-heading" className="space-y-3">
          <h2 id="access-review-heading">Access review</h2>
          <AccessReviewSection />
        </section>
      </div>
    </RequirePermission>
  )
}
