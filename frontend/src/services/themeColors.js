/* 50 F: a theme colour for places where CSS variables don't work (chart and map SVG attributes).
 * `name` is a token from src/index.css :root, e.g. cssColor('--brand-600') or cssColor('--slate-400', 0.6). */
export function cssColor(name, alpha = 1) {
  const v = typeof document === 'undefined' ? '' : getComputedStyle(document.documentElement).getPropertyValue(name).trim()
  const [r, g, b] = (v || '100 116 139').split(/\s+/)
  return alpha < 1 ? `rgba(${r}, ${g}, ${b}, ${alpha})` : `rgb(${r}, ${g}, ${b})`
}
