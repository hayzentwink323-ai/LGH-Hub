/** @type {import('tailwindcss').Config} */
module.exports = {
  content: [
    './templates/**/*.html',
    './static/js/**/*.js',
  ],
  theme: {
    extend: {
      colors: {
        /* ── Surface / Backgrounds (from mockups) ── */
        surface: {
          page: '#0a0a0c',
          shell: '#0c1018',
          card: '#131317',
          input: '#101522',
          elevated: '#171821',
          hover: 'rgba(255, 255, 255, 0.045)',
          active: 'rgba(79, 70, 229, 0.16)',
          overlay: 'rgba(10, 10, 12, 0.86)',
        },

        /* ── Accent — Indigo / Violet gradient system ── */
        accent: {
          DEFAULT: '#6366f1',
          light: '#818cf8',
          dark: '#4f46e5',
          violet: '#8b5cf6',
          'violet-dark': '#7c3aed',
          muted: 'rgba(99, 102, 241, 0.15)',
          ring: 'rgba(99, 102, 241, 0.50)',
        },

        /* ── Text hierarchy ── */
        content: {
          primary: '#ffffff',
          secondary: '#cbd5e1',
          muted: '#94a3b8',
          faint: '#64748b',
          inverse: '#0a0a0c',
        },

        /* ── Borders ── */
        line: {
          DEFAULT: 'rgba(255, 255, 255, 0.05)',
          subtle: 'rgba(255, 255, 255, 0.05)',
          strong: 'rgba(255, 255, 255, 0.12)',
          accent: 'rgba(99, 102, 241, 0.35)',
          accentStrong: 'rgba(99, 102, 241, 0.62)',
        },

        /* ── Status / Semantic ── */
        status: {
          online: '#34d399',
          'online-muted': 'rgba(52, 211, 153, 0.15)',
          active: '#4ade80',
          warning: '#fb923c',
          'warning-muted': 'rgba(251, 146, 60, 0.15)',
          danger: '#ef4444',
          'danger-muted': 'rgba(239, 68, 68, 0.15)',
          info: '#60a5fa',
          'info-muted': 'rgba(96, 165, 250, 0.15)',
          waiting: '#38bdf8',
          verified: '#3b82f6',
        },

        /* ── Stat card icon tints (Overview page) ── */
        stat: {
          purple: '#a78bfa',
          green: '#34d399',
          blue: '#60a5fa',
          pink: '#f472b6',
          yellow: '#facc15',
        },
      },

      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'Roboto', 'sans-serif'],
      },

      fontSize: {
        '2xs': ['0.6875rem', { lineHeight: '1rem' }],
      },

      borderRadius: {
        card: '0.75rem',
        btn: '0.625rem',
        pill: '9999px',
      },

      boxShadow: {
        card: '0 18px 60px rgba(0, 0, 0, 0.32)',
        soft: '0 10px 28px rgba(0, 0, 0, 0.22)',
        glow: '0 0 22px rgba(99, 102, 241, 0.18)',
        'glow-strong': '0 0 34px rgba(99, 102, 241, 0.38)',
        btn: '0 10px 28px rgba(79, 70, 229, 0.34)',
      },

      backgroundImage: {
        'gradient-primary': 'linear-gradient(135deg, #4f46e5 0%, #6d28d9 52%, #8b5cf6 100%)',
        'gradient-primary-hover': 'linear-gradient(135deg, #6366f1 0%, #7c3aed 52%, #a78bfa 100%)',
        'gradient-sidebar-active': 'linear-gradient(90deg, rgba(79,70,229,0.22) 0%, rgba(79,70,229,0.08) 56%, transparent 100%)',
        'gradient-hero': 'linear-gradient(135deg, rgba(79,70,229,0.34) 0%, rgba(124,58,237,0.18) 48%, rgba(10,10,12,0.15) 100%)',
      },

      spacing: {
        sidebar: '16rem',
        rail: '20rem',
      },

      transitionDuration: {
        DEFAULT: '200ms',
      },

      animation: {
        'fade-in': 'fadeIn 0.3s ease-out',
        'fade-in-up': 'fadeInUp 0.35s ease-out',
        'slide-down': 'slideDown 0.25s ease-out',
      },

      keyframes: {
        fadeIn: {
          from: { opacity: '0' },
          to: { opacity: '1' },
        },
        fadeInUp: {
          from: { opacity: '0', transform: 'translateY(12px)' },
          to: { opacity: '1', transform: 'translateY(0)' },
        },
        slideDown: {
          from: { opacity: '0', transform: 'translateY(-8px)' },
          to: { opacity: '1', transform: 'translateY(0)' },
        },
      },
    },
  },
  plugins: [],
};
