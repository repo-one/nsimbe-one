import { Route } from 'react-router'
import { AuditIndex, AuditLayout } from './AuditLayout'
import { ClosePage } from './close/ClosePage'
import { ControlDetailPage } from './controls/ControlDetailPage'
import { ControlsPage } from './controls/ControlsPage'
import { ControlTestDetailPage } from './controls/ControlTestDetailPage'
import { ControlTestFormPage } from './controls/ControlTestFormPage'
import { AccessPage } from './access/AccessPage'
import { CompliancePage } from './compliance/CompliancePage'
import { FindingsPage } from './findings/FindingsPage'
import { AuditLogPage } from './log/AuditLogPage'

/** The `/audit` route tree. App.tsx places it inside the authenticated shell. P8b replaces the four placeholders. */
export const auditRoutes = (
  <Route path="audit" element={<AuditLayout />}>
    <Route index element={<AuditIndex />} />
    <Route path="close" element={<ClosePage />} />
    <Route path="controls" element={<ControlsPage />} />
    <Route path="controls/tests/:testId" element={<ControlTestDetailPage />} />
    <Route path="controls/tests/:testId/edit" element={<ControlTestFormPage />} />
    <Route path="controls/:controlId" element={<ControlDetailPage />} />
    <Route path="controls/:controlId/test/new" element={<ControlTestFormPage />} />
    <Route path="log" element={<AuditLogPage />} />
    <Route path="findings" element={<FindingsPage />} />
    <Route path="compliance" element={<CompliancePage />} />
    <Route path="access" element={<AccessPage />} />
  </Route>
)
