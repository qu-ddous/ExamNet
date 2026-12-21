/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        navy: {
          950: "#0D1322",
          900: "#131B2E",
          800: "#19233C",
          700: "#233154",
        },
      },
      boxShadow: {
        card: "0 1px 3px 0 rgba(15, 23, 42, 0.04), 0 1px 2px -1px rgba(15, 23, 42, 0.04)",
        "card-hover": "0 8px 20px -4px rgba(15, 23, 42, 0.08)",
      },
    },
  },
  plugins: [],
};
