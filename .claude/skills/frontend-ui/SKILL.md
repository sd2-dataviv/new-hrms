---
name: frontend-ui
description: This HRMS's frontend skillset - the Calm Light design system, shared components, page patterns, responsive and accessibility rules, i18n in 10 languages, and the checks a UI change must pass. Use before building, restyling or reviewing any screen, form, table, dialog or layout in frontend/.
---

# Frontend UI Skillset (HRMS)

Stack: React 18, Vite 6, react-query v5, react-router v7, Tailwind 3, lucide-react, react-hot-toast, recharts.
Read the screen you change and one sibling screen first; copy their patterns rather than invent new ones.

## 1. Design system: Calm Light (roadmap §50 F)

- Colours come only from Tailwind's `slate-*` (neutrals), `brand-*` (the one accent) and `ink-*` (dark surfaces).
  Each step is a CSS variable in `src/index.css :root`, so the look changes in one place. No hex values in JSX, no
  other palettes except status colours (`red`, `amber`, `emerald`) for danger, warning, success.
- Surfaces: `.card` (border, no shadow); `shadow-pop` only for things that float (menus, drawers, popovers).
- Type: Inter Variable. Page head: `h1.page-title` + `p.page-subtitle`; sections `.section-title`.
- Shared classes (`src/index.css`): `.btn`, `.btn-primary`, `.btn-secondary`, `.btn-icon` (icon-only, 44 px on phones), `.card`, `.chip`, `.input`, `.label`,
  `.label-req`, `.field-error`, `.table-head`, `.modal-backdrop`, `.scroll-thin`, `.page-title`, `.page-subtitle`,
  `.section-title`, `.is-off`. Use them before writing long class strings.
- Icons: lucide-react, 14-20 px, `aria-hidden="true"` when a label is beside them; an icon-only button needs
  `aria-label` and `title`.
- Text contrast 4.5:1 (`node scripts/check-contrast.mjs`): `slate-400` is the lightest for real text.

## 2. Shared pieces: reuse, never copy

| Need | Use |
|---|---|
| Empty list or state | `components/EmptyState.jsx` (`icon, title, text, action, testid, compact`); `Empty` in `hiringCommon.jsx` for a card |
| A load that failed | `components/LoadError.jsx` (with retry) |
| Loading | `components/LoadingSpinner.jsx`, or a skeleton shaped like the content |
| Dialog | `Modal` (`components/salaryCommon.jsx`), `ConfirmDialog` and `Field` (`components/hiringCommon.jsx`) |
| Form error under a field / a form | `FieldError` (`hiringCommon.jsx`), `FormError` (`expenseCommon.jsx`) |
| Validation | `services/validate.js`: `checkField`, `checkForm`, `focusFirstError`, `invalidProps`, `confirmDiscard` |
| Server errors | `services/errors.js`: `errorText(e)`, `fieldErrors(e)`, `say(key, english)` (never show a raw "Request failed") |
| API | `services/api.js` (axios with token refresh); react-query for every read, `invalidateQueries` after a write |
| Module switched off | `components/ModuleOff.jsx` (`ModuleGate`, `ModuleOn`) |
| Page scroll | `components/PageScroll.jsx`: the page area scrolls, never the window |
| Menu, spaces | `components/Sidebar.jsx` (`navItems`, `useMenuShown`), `components/navSpace.js` |
| AI on a page | the top-bar sparkle only (`components/ai/AskAiButton.jsx`); a page registers what is open with `useAiRecord` |
| Money, dates | `services/money.js`, `services/hijri.js`; amounts in the entity's currency, never a fixed ₹ |

Before adding a component, search `src/components/*Common.jsx` for one that does it.

## 3. Page patterns

- Layout: `Layout.jsx` gives the sidebar, top bar and the scrolling page area. Pages fill width with a sensible
  max; tabs as a pill row that scrolls sideways on a phone (never wraps into three lines).
- Every data view has four states: loading (skeleton), empty (`EmptyState` with the next action), error
  (`LoadError` with retry), and data. A table on a phone becomes cards or scrolls inside its card.
- Forms: label above the field, `.label-req` for required, the error under the field (`aria-describedby`), the
  first error focused on submit, the submit button disabled while busy with its own words ("Saving…"), a toast on
  success, `confirmDiscard` when closing a dirty form.
- Destructive actions: `ConfirmDialog` with `danger`, naming the thing; never `window.confirm` for new work.
- Role and space: managers and HR see "Manage"; employees "My Space". Check `can('<permission>')` from
  `AuthContext`, never the role string alone, and hide what a person cannot use rather than show a 403.
- Labels in Title Case ("Request Leave", "Open Full Chat"). Messages in plain sentences.

## 4. Responsive

- Breakpoints: phone < 640 (`sm`), tablet 640-1279, desktop ≥ 1280 (`xl`). Test 360, 768, 1280 and 1440 px.
- Touch targets 44 px on touch (`min-h-11` on phones; may shrink at `sm:`). Phone tab bar: `MobileTabBar.jsx`;
  leave room for it and for `env(safe-area-inset-*)`.
- Nothing wider than the screen; long names wrap (`[overflow-wrap:anywhere]`) or truncate with a `title`.
- The window never scrolls: `e2e/page_scroll.spec.js` checks it.

## 5. Accessibility (WCAG 2.2 AA)

- Real elements: `button` for actions, `a`/`Link` for navigation, `label` tied to each input.
- Dialogs: `role="dialog" aria-modal="true" aria-labelledby`, focus moves in, Tab stays inside, Esc closes, focus
  returns to the opener.
- Visible focus ring (`focus-visible:ring-2 ring-brand-500/40`); never remove outlines without one.
- Live updates (`role="status"`) for results that appear without a page change; errors `role="alert"`.
- `prefers-reduced-motion`: no movement. Colour is never the only signal.
- axe: `e2e/a11y.spec.js`; run it for every new screen.

## 6. Languages (10) and RTL

- Languages: en, hi, ar, mr, ta, te, kn, bn, ml, ur. Text lives in `src/i18n/messages/<area>.js`
  (`{ en: {...}, hi: {...}, ... }`); `const { t } = useI18n()`; `t('area.key', { n })`.
- A new area must be added to `src/i18n/areas.js` (each language is a lazy chunk). English is the source and the
  tests match it: change English text only on purpose.
- `node scripts/check-i18n.mjs` must say "all message files complete".
- Arabic and Urdu are right-to-left: use logical classes (`ms-`, `me-`, `ps-`, `pe-`, `start-`, `end-`,
  `text-start`), never `ml-`/`mr-`/`left-`/`right-` for layout; flip arrows; wrap names in `<bdi>`.

## 7. Tests and checks (before saying done)

1. `./node_modules/.bin/vite build --logLevel error --outDir "$TEMP/f-dist" --emptyOutDir` (exit 0; note the main
   script's size: keep it under about 1 MB, lazy-load big screens).
2. `node scripts/check-i18n.mjs` and `node scripts/check-contrast.mjs`.
3. After a Sidebar change: `node scripts/build-app-map.mjs` then `--check` (it feeds the AI's map of the app).
4. A Playwright spec for the new behaviour in `e2e/`, with `data-testid` on what it clicks; keep every existing
   test id and label. Run on the tester stack with one worker (`--workers=1`), desktop and `@mobile`.
5. Look at it in a real browser (Claude in Chrome) at desktop and phone width; no console errors.

## 8. House rules

- Comments: one short line or none.
- Keep each file's line endings (`file <path>`); many are CRLF.
- Don't run Docker or the stack scripts unless the task says so; never `git commit`.
