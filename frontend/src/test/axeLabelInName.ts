import axe from 'axe-core'

/**
 * WCAG 2.5.3 "label in name" guard. axe-core's `label-content-name-mismatch` rule is tagged experimental, so it is enabled by
 * rule id. In jsdom (no layout) axe reports every node of that rule as "incomplete" instead of a violation, so a second,
 * explicit scan checks the same thing: a control that has an aria-label or aria-labelledby must have an accessible name that
 * contains its visible text. Visually hidden (`sr-only`) text is not visible text.
 */
export const AXE_OPTIONS = { rules: { 'color-contrast': { enabled: false }, 'label-content-name-mismatch': { enabled: true } } }

const norm = (text: string) =>
  text
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim()

const CONTROLS = 'button, a[href], [role="button"], [role="link"], [role="tab"], [role="menuitem"], [role="checkbox"], [role="radio"], [role="switch"], [role="option"]'

function labelledName(element: Element): string {
  const ids = element.getAttribute('aria-labelledby')
  if (ids) return ids.split(/\s+/).map((id) => element.ownerDocument.getElementById(id)?.textContent ?? '').join(' ')
  return element.getAttribute('aria-label') ?? ''
}

function visibleText(element: Element): string {
  const copy = element.cloneNode(true) as Element
  copy.querySelectorAll('.sr-only, [aria-hidden="true"]').forEach((node) => node.remove())
  return copy.textContent ?? ''
}

/**
 * Containment guard (jsdom cannot measure layout). `sr-only` is `position: absolute`. Inside a table cell it must have a
 * positioned ancestor (class `relative`) within that same cell; otherwise its containing block is outside the table's
 * horizontal-scroll wrapper, the wrapper does not clip it, and its static position can widen the whole document.
 */
export function srOnlyContainmentProblems(container: HTMLElement): string[] {
  const problems: string[] = []
  for (const node of Array.from(container.querySelectorAll('.sr-only'))) {
    const cell = node.closest('td, th')
    if (!cell) continue
    let contained = false
    for (let up: Element | null = node.parentElement; up; up = up.parentElement) {
      if (up.classList.contains('relative')) {
        contained = true
        break
      }
      if (up === cell) break
    }
    if (!contained) problems.push(`sr-only "${(node.textContent ?? '').trim().slice(0, 60)}" in a table cell has no \`relative\` ancestor inside that cell`)
  }
  return problems
}

export async function labelInNameProblems(container: HTMLElement): Promise<string[]> {
  const results = await axe.run(container, { runOnly: ['label-content-name-mismatch'], rules: { 'label-content-name-mismatch': { enabled: true } } })
  const problems = results.violations.flatMap((violation) => violation.nodes.map((node) => `axe ${violation.id}: ${node.html.slice(0, 140)}`))
  for (const element of Array.from(container.querySelectorAll(CONTROLS))) {
    if (!element.hasAttribute('aria-label') && !element.hasAttribute('aria-labelledby')) continue
    const visible = norm(visibleText(element))
    if (visible === '') continue
    const name = norm(labelledName(element))
    if (!name.includes(visible)) problems.push(`name "${labelledName(element)}" does not contain visible text "${visibleText(element).trim()}"`)
  }
  return [...problems, ...srOnlyContainmentProblems(container)]
}
