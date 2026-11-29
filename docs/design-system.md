# Design system

The dashboard uses shadcn/ui on the Radix Nova preset, Tailwind CSS 4, and Lucide. Components live in `apps/web/src/components/ui`. Do not mix that set with Base UI primitives.

Tokens, set as CSS variables in `apps/web/src/index.css`:

| Role | Light |
| --- | --- |
| Page background | `#F8FAFC` |
| Surface | `#FFFFFF` |
| Navigation | `#0F172A` |
| Text | `#0F172A` |
| Secondary text | `#475569` |
| Primary action | `#0F766E` |
| Border | `#E2E8F0` |

The sidebar is 248px from the `md` breakpoint. Below that, navigation is a sheet. The header is 64px and holds the project switcher, search, the DEMO / FIXTURE badge when the selected project or its latest run is fixture data, and a Paid API badge driven by `capabilities.paid_api_enabled`. Monetary figures use tabular numbers.

Dark mode follows the `class` on the document root and is toggled from the header. History and project records stay in SQLite. The theme preference is a browser preference through `next-themes`.

Empty, loading, and disabled states are written as text. A disabled navigation item says Release 2. A fixture project says DEMO / FIXTURE in the header and again on the overview. Charts have a table of the same server-calculated figures.
