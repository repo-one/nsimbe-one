# Nsimbe One: visual and interaction direction

Status: Day 1, written before any screen was built. Implemented as Tailwind v4 theme tokens in
`frontend/src/styles/index.css` (`@theme`) and shared component classes in the same file.
Governed by `APPLICATION_BUILDING_STANDARD.md` (all 26 sections) and `MASTER_BUILD_PROMPT.md` PART 7 and 8.

## Product context (standard section 2)

- Product: a finance operations platform for Marrenby Construction Group (three legal entities, three functional currencies).
- Users: finance specialists who work in it all day (AP, AR, treasury, project accounting, controllers) and managers who
  visit to check position and approve. Both groups read tables for a living.
- Three tasks: process and control transactions; understand performance and cash; review, approve and reconcile.
  Day 1 delivers the foundation those tasks stand on: sign in, choose an entity, see its periods and cost centres,
  administer users, roles, organisation and calendar.
- Platforms: desktop first (1920x1080, 1440x900), tablet (768x1024) and phone (390x844) for review and approval.
- Data: synthetic and labelled so in the chrome of every page.

## Character

Quiet, exact, ledger-like. The interface should read like a well-set financial statement: confident typography, ruled
tables, one considered accent, no ornament. Distinctive characteristics are limited to three: a navy "ink" text colour
used throughout (not black), ruled tabular data with tabular numerals, and a dark navigation rail that frames a light
working surface. Nothing else is decorative.

## Colour system

Restrained: ink and neutral surfaces, ONE accent (deep teal). Semantic colours exist only for status and errors and are
never used alone (always paired with text and an icon).

| Role | Token | Value | Notes |
|---|---|---|---|
| Primary text | `ink-900` | `#0B1F3A` | 16.9:1 on white. Also the navigation rail background |
| Body/secondary text | `ink-700` | `#2B3D57` | 10.9:1 on white |
| Metadata text | `ink-600` | `#44546A` | 7.7:1 on white, 7.1:1 on canvas |
| Canvas | `canvas` | `#F4F6F9` | page background |
| Panel | `panel` | `#FFFFFF` | table and form surfaces |
| Sunken | `sunken` | `#E9EDF3` | table headers, group rows, skeletons |
| Hairline | `line` | `#D0D7E0` | row rules and panel borders (decorative) |
| Control border | `line-strong` | `#7A8799` | 3.65:1 on white; inputs, checkbox, select (meets 3:1 for UI components) |
| Accent | `accent-600` | `#0A6270` | links, primary button, focus ring; 7.0:1 on white |
| Accent hover | `accent-700` | `#084E5A` | |
| Accent wash | `accent-50` | `#E2F0F2` | selected row/current period tint, with text label |
| Rail text | `rail-text` | `#DCE4EF` | 12:1 on `ink-900` |
| Rail muted | `rail-muted` | `#9FB0C6` | 7.5:1 on `ink-900`; used for disabled destinations so "Not built yet" stays readable |
| Focus on dark | `focus-dark` | `#7FD1E0` | focus ring on the rail and drawer |
| Status ok | `ok-700` on `ok-50` | `#14532D` / `#E7F3EB` | open period |
| Status neutral | `ink-700` on `sunken` | | closed period |
| Status pending | `warn-700` on `warn-50` | `#6B4200` / `#FDF3DC` | future period |
| Error | `danger-700` on `danger-50` | `#9B1C1C` / `#FBEAEA` | |

All text pairs are at least 4.5:1 (WCAG 2.2 AA); control borders at least 3:1. Pairs were calculated, not eyeballed, and
get an automated axe check in Day 1 Playwright evidence. Light theme only on Day 1 (declared with `color-scheme`).

## Typography

- System font stack, no web-font downloads: `system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif`.
  Monospace (`ui-monospace, "Cascadia Mono", "SF Mono", Consolas, monospace`) only for codes (entity, cost centre,
  period) so they scan as identifiers.
- Tabular numerals (`font-variant-numeric: tabular-nums`) on every date, count, code column and figure, through the `.num` class.
- Scale (rem so text resizes to 200% without loss): page title 1.5rem/600; section title 1.125rem/600; body 0.9375rem;
  table body 0.875rem; metadata and labels 0.8125rem/500. Line height 1.5 body, 1.3 headings.
- Headings sentence-case. Uppercase is not used. Tracking is the default. Headings wrap; table cells wrap, they do not truncate.
- Long values (legal names, job titles) wrap inside cells; code columns never wrap.

## Spacing and density

- 4px base unit; Tailwind default scale. Panel padding 1rem (0.75rem on phone); page gutter 1.5rem desktop, 1rem phone.
- Density is "dense but readable": table rows 2.25rem tall minimum on desktop (cell padding `py-1.5 px-3`), 2.75rem
  (44px) on touch layouts. Row rules are hairlines, no zebra striping. Whitespace separates sections, not boxes.
- Primary content max width 80rem; prose width capped at 65ch.

## Surfaces, corners, elevation

- Panels are white with a 1px `line` border and 6px corners; no shadows except the mobile drawer (one soft shadow
  to show it floats). No gradients, no blur, no glass.
- Cards are not used for layout. Sections are headed regions; tables are the main object. Only the entity header is a
  definition list in a bordered panel.

## Tables

- Real `<table>` with `<caption>` (visible as the section heading or visually hidden), `<th scope="col">`, `scope="row"`
  for identifying cells, `scope="rowgroup"` for department groups.
- Sticky header inside the scroll region; header text 0.8125rem/600 on `sunken`.
- Sortable columns are a button inside the `th`, with `aria-sort`, and an arrow icon plus the words "ascending/descending"
  in the accessible name. Default sort is stated in the controls, not hidden.
- Search and filters sit directly above the table, labelled; active filters show a "Clear filters" button; a row count
  ("Showing 12 of 17 cost centres") is always visible and announced politely after changes.
- Dates are `01 Nov 2026`; timestamps carry "UTC". Counts and identifiers right-aligned only where numeric.
- Zero-result state says whether there is no data or no match. Pagination at 25 rows with Previous/Next and "Showing a to b of n".
- On touch layouts tables stay tables inside a labelled, keyboard-focusable horizontal scroll region with the first column
  sticky (identity stays visible). Content is never dropped on small screens.

## Buttons

- Primary (filled `accent-600`, white text): one per view at most. Secondary (white, `line-strong` border, ink text).
  Quiet (text only, accent) for in-table and retry actions. Destructive buttons do not exist on Day 1.
- Labels say what happens: "Sign in", "Retry", "Clear filters", "Sign out". Minimum height 2rem desktop (32px, above the
  24px floor), 2.75rem on touch layouts. Pending state keeps width constant and sets `disabled`; label becomes "Signing in".
- Icon-only buttons exist only for the mobile menu and drawer close and carry text names.

## Forms

- Persistent visible labels above controls; required fields marked with an asterisk and the legend "* required"; optional
  fields stated "(optional)". Native `<select>`, `<input type="search">`, radio group for fiscal year.
- Validation on submit for the login form (empty fields named in text, linked with `aria-describedby`); API errors appear
  inline above the submit in a `role="alert"` region with the server's message. Entered username is preserved after
  failure; the password is cleared and focused.
- `autocomplete` attributes set (`username`, `current-password`). No placeholder-as-label.

## Icons

Inline SVG, 16px/20px, 1.75 stroke, `currentColor`, `aria-hidden` when paired with text. Drawn once in
`components/icons.tsx`. Icons used: menu, close, lock (closed), unlocked (open), clock (future), check, alert, sort
arrows, search, sign-out, restricted (shield). No icon package.

## Status indicators

Always text plus icon, never colour alone; shape also differs per state:

| State | Text | Icon | Treatment |
|---|---|---|---|
| Period open | Open | unlocked padlock | `ok-700` on `ok-50` |
| Period closed | Closed | locked padlock | `ink-700` on `sunken` |
| Period future | Future | clock | `warn-700` on `warn-50`, dashed border |
| Current period | Current period (text) | check | `accent-50` row tint plus text, not tint alone |
| Not built yet | Not built yet (text) | none | italic metadata text in the rail |
| Restricted | Restricted | shield | text in nav and in the page state |

## States (loading, empty, error, restricted)

Every data view uses the same four patterns from `components/DataState.tsx`:

- Loading: skeleton rows of the final shape (stable layout) with the text "Loading <thing>" in a `role="status"` region.
- Empty: names what is empty and why ("No cost centres match 'xyz'" versus "No cost centres are defined for this entity").
- Error: the server's message when it gave one, otherwise a plain statement; a "Retry" button that refetches. Focus is not stolen.
- Restricted: "You do not have access to <thing>" and the permission name, with no error styling. Never shown as a failure.

A polite live region in the shell announces async outcomes ("38 cost centres loaded").

## Dialogs and overlays

- The only overlay on Day 1 is the mobile navigation drawer, implemented as `role="dialog"` with `aria-modal="true"`
  and an accessible name. Opening moves focus into it; Tab and Shift+Tab loop inside; Escape and the close button
  dismiss it; selecting a destination closes it; focus returns to the menu button. The rest of the page is `inert` while open.
- No confirmation dialogs yet: there are no consequential actions on Day 1.

## Navigation

- Desktop (768px and wider): fixed left rail 14rem wide at 768-1023 and 18rem from 1024, `ink-900`, with the 14 destinations of PART 7.4 in six task
  groups (Home; Record and pay; Treasury and projects; People and spend; Insight and control; System). The current
  page uses `aria-current="page"` and a left bar plus a filled background (not colour alone).
- Not-yet-built destinations are plain text with `aria-disabled="true"` and the visible words "Not built yet". They are
  not links, not focusable, and never navigate. Live destinations: Finance Home, Administration.
- Top bar: entity selector, signed-in name and role, sign out. A full-width slim band above everything states
  "Synthetic demonstration data".
- Entity context lives in the URL (`?entity=`), is mirrored to local storage and is carried by every in-app link.
- Administration has a section nav (Users, Roles, Organisation, Calendar). Entries the user cannot open say "Restricted".
- Skip link to main content is the first focus stop. One `h1` per page; `document.title` follows the page.
- Phone (below 768px): the rail is replaced by a compact two-row top bar (menu button + entity selector) and the drawer.
  The drawer carries the full destination list, signed-in user, and sign out. This is a different layout, not a scaled one:
  the selector becomes full width and touch sized, and user detail moves out of the bar.

## Motion

- Purpose only: acknowledge a press (80-120ms colour change), reveal the drawer (180ms slide and fade), skeleton shimmer.
- Everything is interruptible CSS transition; no JS-driven animation, no looping effects other than skeleton pulse.
- `prefers-reduced-motion: reduce` removes transitions and animations globally; the drawer then appears instantly and
  skeletons are static. Nothing depends on animation to be understood.

## Responsive behaviour

| Width | Layout |
|---|---|
| 1920, 1440 | rail + top bar + content up to 80rem; tables show all columns |
| 768 | narrower 14rem rail; the top bar wraps, so the user block and Sign out drop to a second row beside the selector instead of overflowing; tables scroll inside labelled regions where needed |
| 390 | compact top bar + drawer; panels use 0.75rem padding; targets 44px; tables scroll with sticky first column |
| 200% text / 400% zoom | the layout reflows to the phone layout; no horizontal scroll of the page itself, only of table regions |

## Dependencies justified (beyond the brief)

The brief limits dependencies; these were required by the approved ones and are devDependencies only:
`@types/react`, `@types/react-dom` (types for React under strict TypeScript), `@eslint/js` and `globals` (flat-config
base rules and browser globals for ESLint), `@testing-library/dom` (peer dependency of `@testing-library/react`).
`react-router` is v7 as specified. No UI kit, chart library, state library, icon package or web fonts are used.
