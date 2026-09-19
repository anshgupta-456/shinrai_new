import type { Metadata } from "next";
import { IBM_Plex_Sans, Inter } from "next/font/google";
import { AppProvider } from "@/lib/app-context";
import { AstryxProviders } from "@/components/providers/AstryxProviders";
// JA fonts are SELF-HOSTED via fontsource (OFL-1.1): next/font has no japanese
// subset for the Zen families (verified in its font metadata 2026-06-11), so
// JA glyphs silently fell back to system fonts. Fontsource ships the google
// unicode-range slices through the bundle — zero external font calls (on-prem).
import "@fontsource/zen-kaku-gothic-new/japanese-400.css";
import "@fontsource/zen-kaku-gothic-new/japanese-500.css";
import "@fontsource/zen-kaku-gothic-new/japanese-700.css";
// Zen Old Mincho — the DISPLAY face DESIGN-LANGUAGE §4 names. It has been in
// package.json since the contract was written and was never imported, so every
// heading fell through to the body sans and the product lost the serif voice the
// contract specifies. Education scopes it on (globals.css); nothing else changes.
// LATIN as well as japanese: the subsets are unicode-range gated, so importing
// only the JA slices left every English heading falling through to the body
// sans. A bilingual product must not change typeface when the locale flips --
// one face across both scripts is the whole reason to choose this one.
import "@fontsource/zen-old-mincho/latin-400.css";
import "@fontsource/zen-old-mincho/latin-600.css";
import "@fontsource/zen-old-mincho/latin-700.css";
import "@fontsource/zen-old-mincho/japanese-400.css";
import "@fontsource/zen-old-mincho/japanese-600.css";
import "@fontsource/zen-old-mincho/japanese-700.css";
import "./globals.css";

const inter = Inter({ subsets: ["latin"], variable: "--font-inter" });
const ibmPlexSans = IBM_Plex_Sans({ subsets: ["latin"], weight: ["400", "500", "600", "700"], variable: "--font-fraunces" });

export const metadata: Metadata = {
    title: "SHINRAI",
    description: "Trust, on-prem — Shristyverse G.K",
    icons: { icon: "/icon" },
};

// Light-only — never dark or system/OS preference.
const themeBoot = `(function(){try{var scales=[0.875,1,1.125,1.25,1.5];var textScale=1;var s=localStorage.getItem('shinrai.prefs');if(s){var j=JSON.parse(s);if(j.locale)document.documentElement.lang=j.locale;if(typeof j.textScale==='number')textScale=Math.max(0,Math.min(4,Math.round(j.textScale)));if(j.theme&&j.theme!=='light'){j.theme='light';localStorage.setItem('shinrai.prefs',JSON.stringify(j));}}document.documentElement.dataset.theme='light';document.documentElement.style.colorScheme='light';document.documentElement.style.setProperty('--text-scale',String(scales[textScale]||1));document.documentElement.dataset.textScale=String(textScale);}catch(e){document.documentElement.dataset.theme='light';document.documentElement.style.colorScheme='light';document.documentElement.style.setProperty('--text-scale','1');}})();`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
    return (
        // font variable classes live on <html>: custom properties resolve var()
        // refs AT THE DECLARING ELEMENT — :root tokens composing
        // var(--font-fraunces) need the hashed vars ON :root (live-debugged
        // 2026-06-11; on <body> they computed to guaranteed-invalid → empty).
        <html lang="en" data-theme="light" className={`${inter.variable} ${ibmPlexSans.variable}`} suppressHydrationWarning>
            <head>
                <script dangerouslySetInnerHTML={{ __html: themeBoot }} />
            </head>
            <body className="antialiased" style={{ fontFamily: "var(--font-body)" }}>
                <AstryxProviders>
                    <AppProvider>{children}</AppProvider>
                </AstryxProviders>
            </body>
        </html>
    );
}
