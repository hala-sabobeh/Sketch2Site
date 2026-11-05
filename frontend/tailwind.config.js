/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'Segoe UI', 'system-ui', 'sans-serif'],
        mono: ['JetBrains Mono', 'Cascadia Code', 'Consolas', 'monospace'],
      },
      colors: {
        ink: { DEFAULT: '#18181b', soft: '#3f3f46' },
        paper: '#fafaf9',
        line: '#e7e5e4',
        signal: '#e8590c',
      },
    },
  },
  plugins: [],
}
