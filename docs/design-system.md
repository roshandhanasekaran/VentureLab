# Design system

The light sidebar, warm neutrals, teal `#0B6B63`, 56px header, project URLs under `/p/:id`, and the tinted DEMO / FIXTURE badge were accepted provisionally from the design package (its section 15). `cn` is imported from `src/lib/utils.ts`.

The dashboard uses shadcn/ui on the Radix Nova preset, Tailwind CSS 4, and Lucide. Components live in `apps/web/src/components/ui`. Do not mix that set with Base UI primitives.

Tokens, set as CSS variables in `apps/web/src/index.css`:

| Role | Light |
| --- | --- |
| Page background | `#FAF9F6` |
| Surface | `#FFFFFF` |
| Navigation | `#F3F1EC` light sidebar |
| Text | `#16191D` |
| Secondary text | `#5A5F68` |
| Primary action | `#0B6B63` |
| Control border | `#8A8F98` |

The sidebar is 248px from `xl` and a 64px rail from `md` to `xl`. Below `md` it is a sheet. Routes are `/p/:projectId/...`. The header shows the install default mode. A run page shows that run's mode. The DEMO / FIXTURE badge uses `role="status"` and `aria-label="DEMO / FIXTURE"`. Source policy on Create project is read-only local-only. Assisted handoff is native Grok Bot, with export and import and no Dispatch button.

Dark mode follows the `class` on the document root and is toggled from the header. History and project records stay in SQLite. The theme preference is a browser preference through `next-themes`.

Empty, loading, and disabled states are written as text. A disabled navigation item says Release 2. A fixture project says DEMO / FIXTURE in the header and again on the overview. Charts have a table of the same server-calculated figures.
