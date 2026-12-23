import { render } from '@testing-library/react'
import { MemoryRouter, useLocation } from 'react-router'
import { App } from '../app/App'

function LocationProbe() {
  const location = useLocation()
  return <output data-testid="location">{`${location.pathname}${location.search}`}</output>
}

export function renderApp(url: string) {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <App />
      <LocationProbe />
    </MemoryRouter>,
  )
}
