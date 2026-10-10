/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        navy: "#0F172A",
        brand: "#2563EB",
        bright: "#3B82F6",
        cyan: "#06B6D4",
        soft: "#EFF6FF",
        page: "#F8FAFC",
        line: "#E2E8F0",
        ink: "#0F172A",
        muted: "#64748B",
        ok: "#16A34A",
        warn: "#F59E0B",
        danger: "#DC2626",
      },
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "sans-serif"],
      },
      boxShadow: {
        card: "0 1px 2px rgba(15, 23, 42, 0.04), 0 8px 24px rgba(37, 99, 235, 0.04)",
      },
      spacing: {
        sidebar: "250px",
      },
      width: {
        sidebar: "250px",
      },
    },
  },
  plugins: [],
};
