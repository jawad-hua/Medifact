import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        navy: {
          50: "#f2f6fb",
          100: "#e2ebf5",
          200: "#c5d5e9",
          300: "#9bb5d3",
          400: "#6a8fb8",
          500: "#47709e",
          600: "#355a84",
          700: "#2a4769",
          800: "#16304f",
          900: "#0B2545",
          950: "#07182f",
        },
        teal: {
          50: "#effaf7",
          100: "#d7f2ec",
          200: "#b3e5da",
          300: "#82d1c3",
          400: "#4db5a6",
          500: "#2a978b",
          600: "#0F766E",
          700: "#0f5e59",
          800: "#104b48",
          900: "#113f3d",
        },
      },
      boxShadow: {
        card: "0 1px 2px rgba(11,37,69,0.06), 0 4px 16px rgba(11,37,69,0.05)",
      },
    },
  },
  plugins: [],
};

export default config;
