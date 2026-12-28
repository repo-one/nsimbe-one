import { Link, NavLink, Navigate, Outlet, useLocation, useParams, useSearchParams } from 'react-router'
import { EmptyState } from '../../components/DataState'
import { useResource } from '../../hooks/useResource'
import { glApi } from '../../services/glApi'
import { entityLink, useCompany, useDocLink } from '../documents/documentCommon'
import { EntityRequired } from '../documents/DocumentUi'
import { useEntity } from '../../app/entity-context'
import { PROJECT_TABS, ProjectContext } from './projectsCommon'

/** Project Finance works in one entity at a time: the group view asks for an entity first. */
export function ProjectsLayout() {
  return (
    <EntityRequired title="Project Finance" intro="Project Finance works in one legal entity at a time. Figures in different currencies are never added together." entryPath="/projects">
      <Outlet />
    </EntityRequired>
  )
}

/** `/projects/:id` opens the Summary tab. */
export function ProjectIndex() {
  const { search } = useLocation()
  const { id } = useParams()
  return <Navigate to={`/projects/${id}/summary${search}`} replace />
}

/** Tabs of one project, and the project's name for every heading below them. */
export function ProjectLayout() {
  const id = Number(useParams().id)
  const company = useCompany()
  const { selection } = useEntity()
  const link = useDocLink()
  const [params] = useSearchParams()
  const asAt = params.get('as_at') ?? undefined
  // The name is a nicety: if the project list cannot be read the headings say "Project {id}" and every tab still works.
  const projects = useResource(`project-names:${company.id}`, (signal) => glApi.projects(company.id, signal))
  if (!Number.isInteger(id) || id <= 0) {
    return (
      <EmptyState title="Project not found">
        That address is not a project. <Link to={link('/projects')}>Back to the portfolio</Link>
      </EmptyState>
    )
  }
  const project = projects.data?.find((entry) => entry.id === id)
  const label = project ? `${project.code} - ${project.name}` : `Project ${id}`
  return (
    <ProjectContext.Provider value={{ id, label }}>
      <div className="space-y-4">
        <nav aria-label="Project finance sections">
          <ul className="flex flex-wrap gap-x-1 border-b border-line">
            {PROJECT_TABS.map((tab) => (
              <li key={tab.path}>
                <NavLink
                  to={entityLink(selection, `/projects/${id}/${tab.path}`, { as_at: asAt })}
                  className={({ isActive }) =>
                    `-mb-px flex min-h-9 items-center border-b-2 px-3 text-sm no-underline max-md:min-h-11 ${
                      isActive ? 'border-accent-600 font-semibold text-ink-900' : 'border-transparent text-ink-700 hover:border-line-strong'
                    }`
                  }
                >
                  {tab.label}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
        <Outlet />
      </div>
    </ProjectContext.Provider>
  )
}
