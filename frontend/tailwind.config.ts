import type { Config } from "tailwindcss";

// Every color is a CSS variable holding "R G B" channels (see globals.css),
// so opacity modifiers like text-foreground/60 work in both themes.
const token = (name: string) => `rgb(var(--${name}) / <alpha-value>)`;

const config: Config = {
  darkMode: "class",
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["var(--font-sans)", "ui-sans-serif", "system-ui", "sans-serif"],
        serif: ["var(--font-serif)", "ui-serif", "Georgia", "serif"],
        mono: ["var(--font-mono)", "ui-monospace", "SFMono-Regular", "Menlo", "Consolas", "monospace"],
      },
      colors: {
        background: token("background"),
        foreground: token("foreground"),
        card: token("card"),
        muted: token("muted"),
        "muted-foreground": token("muted-foreground"),
        border: token("border"),
        accent: token("accent"),
        primary: token("primary"),
        "primary-foreground": token("primary-foreground"),
        success: token("success"),
        warning: token("warning"),
        danger: token("danger"),
        sidebar: token("sidebar"),
        teal: token("teal"),
        sky: token("sky"),
      },
      borderColor: { DEFAULT: token("border") },
      boxShadow: {
        card: "0 1px 2px 0 rgb(15 23 42 / 0.04), 0 1px 3px 0 rgb(15 23 42 / 0.04)",
        pop: "0 20px 50px -20px rgb(0 0 0 / 0.45)",
      },
    },
  },
  plugins: [],
};

export default config;
