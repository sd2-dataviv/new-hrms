/** @type {import('tailwindcss').Config} */
import defaultTheme from 'tailwindcss/defaultTheme'
import twColors from 'tailwindcss/colors'

export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter Variable', 'Inter', ...defaultTheme.fontFamily.sans],
      },
      colors: {
        // Phase 17 E (WCAG 2.1 AA): the two light greys used for secondary text are darkened so text in them
        // reaches 4.5:1 on white, slate-50/100 and the light tinted panels (was 2.5 and 4.3).
        slate: { ...twColors.slate, 400: '#5f6b7d', 500: '#566275' },
        // Primary brand scale — a deep, desaturated corporate blue. Every
        // accent in the app goes through `brand-*`, so a rebrand is this block.
        brand: {
          50:  '#eff5ff',
          100: '#dbe8fe',
          200: '#bfd6fe',
          300: '#93bafd',
          400: '#6096fa',
          500: '#3b73f6',
          600: '#2557e0',
          700: '#1e44c0',
          800: '#1e3a9b',
          900: '#1e347a',
          950: '#15204a',
        },
        // Sidebar / dark surfaces.
        ink: {
          800: '#172033',
          900: '#0f172a',
          950: '#0b1120',
        },
      },
      boxShadow: {
        card: '0 1px 2px 0 rgb(15 23 42 / 0.04), 0 1px 3px 0 rgb(15 23 42 / 0.06)',
        pop:  '0 10px 30px -10px rgb(15 23 42 / 0.25)',
      },
    },
  },
  plugins: [],
}
