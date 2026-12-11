/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx,ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Geist"', 'system-ui', 'sans-serif'],
        mono: ['"Geist Mono"', 'ui-monospace', 'monospace'],
      },
      colors: {
        ground: '#F4F8FD',
        card: '#FFFFFF',
        inset: '#EAF1FA',
        subtle: '#F8FAFC',
        line: '#D6E3F3',
        lineStrong: '#C5D7EE',
        navyDeep: '#051336',
        navyMid: '#0B2259',
        navyBright: '#102E78',
        cobalt: '#1D4ED8',
        inkPrimary: '#051336',
        inkSecondary: '#334866',
        inkMuted: '#5B708E',
        calmText: '#065F46',
        calmBg: '#ECFDF5',
        calmBorder: '#A7F3D0',
        watchText: '#1E40AF',
        watchBg: '#EFF6FF',
        watchBorder: '#BFDBFE',
        warnText: '#92400E',
        warnBg: '#FFFBEB',
        warnBorder: '#FDE68A',
        critText: '#991B1B',
        critBg: '#FEF2F2',
        critBorder: '#FECACA',
      },
      transitionTimingFunction: {
        weighted: 'cubic-bezier(0.22, 1, 0.36, 1)',
      },
    },
  },
  plugins: [],
};
