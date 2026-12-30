import { EmptyState } from '../../components/DataState'
import { PageHeader } from '../../components/PageHeader'

/** Shown for a section whose screen another piece builds (P8b); it states the gap instead of faking a screen. */
export function NotBuiltYet({ title }: { title: string }) {
  return (
    <>
      <PageHeader title={title} />
      <EmptyState title="This screen is not built yet">The API behind it is live; the screen arrives later in Day 9.</EmptyState>
    </>
  )
}
