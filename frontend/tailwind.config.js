/** @type {import('tailwindcss').Config} */
import defaultTheme from 'tailwindcss/defaultTheme'

// 50 F: each colour step reads a CSS variable (src/index.css :root), so the look changes in one place;
// <alpha-value> keeps modifiers like bg-slate-900/50 working
const STEPS = [50, 100, 200, 300, 400, 500, 600, 700, 800, 900, 950]
const scale = (name, steps = STEPS) => Object.fromEntries(steps.map((s) => [s, `rgb(var(--${name}-${s}) / <alpha-value>)`]))

export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter Variable', 'Inter', ...defaultTheme.fontFamily.sans],
      },
      colors: {
        // The neutral greys (Phase 17 E: 400 and 500 stay dark enough for 4.5:1 text on white and slate-50/100)
        slate: scale('slate'),
        // Every accent in the app goes through `brand-*`
        brand: scale('brand'),
        // The few dark surfaces (code blocks, the sign-in hero)
        ink: scale('ink', [800, 900, 950]),
      },
      boxShadow: {
        card: '0 1px 2px 0 rgb(var(--slate-900) / 0.04)',     // Calm Light: .card has a border, no shadow
        pop:  '0 12px 32px -12px rgb(var(--slate-900) / 0.18), 0 2px 6px -2px rgb(var(--slate-900) / 0.06)',
      },
    },
  },
  plugins: [],
}
