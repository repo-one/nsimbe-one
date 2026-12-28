import { Route } from 'react-router'
import { RequisitionEditPage, RequisitionNewPage } from './RequisitionFormPage'
import { RequisitionDetailPage, RequisitionsPage } from './RequisitionsPages'

/** The requisition routes. App.tsx places them inside the `procurement` route, beside the purchase order routes. */
export const requisitionRoutes = (
  <>
    <Route path="requisitions" element={<RequisitionsPage />} />
    <Route path="requisitions/new" element={<RequisitionNewPage />} />
    <Route path="requisitions/:id" element={<RequisitionDetailPage />} />
    <Route path="requisitions/:id/edit" element={<RequisitionEditPage />} />
  </>
)
