/* Keyboard focus for a dialog made in the app: the chat list's drawer, the AI panel over a page. */

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled])'
const DIALOG = '.modal-backdrop, [aria-modal="true"]'
// a comes before b in the page (Node.DOCUMENT_POSITION_FOLLOWING)
const before = (a, b) => (a.compareDocumentPosition(b) & 4) !== 0

// Tab and Shift+Tab stay inside `box` (also from a heading in it that only has the focus, not a tab stop)
export function keepTabInside(e, box) {
  if (e.key !== 'Tab' || !box) return
  const items = [...box.querySelectorAll(FOCUSABLE)].filter((el) => el.getClientRects().length)
  if (!items.length) return
  const first = items[0]
  const last = items[items.length - 1]
  const at = document.activeElement
  if (!box.contains(at)) { e.preventDefault(); first.focus() }
  else if (e.shiftKey && (at === first || before(at, first))) { e.preventDefault(); last.focus() }
  else if (!e.shiftKey && (at === last || before(last, at))) { e.preventDefault(); first.focus() }
}

// Another dialog is open, on top of `own` or inside it: the keys are that one's
export const otherDialogOpen = (own) => [...document.querySelectorAll(DIALOG)].some((el) => el !== own && el.getClientRects().length > 0)
