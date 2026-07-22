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
import "./globals.css";

const inter = Inter({ subsets: ["latin"], variable: "--font-inter" });
const ibmPlexSans = IBM_Plex_Sans({ subsets: ["latin"], weight: ["400", "500", "600", "700"], variable: "--font-fraunces" });

export const metadata: Metadata = {
    title: "SHINRAI",
    description: "Trust, on-prem — Shristyverse G.K",
    icons: { icon: "/icon" },
};

// Default is 'light' — this is a light-first enterprise app (spec mandate).
// Users who explicitly saved 'dark' in prefs get dark; system-preference is ignored.
const themeBoot = `(function(){try{var theme='light';var s=localStorage.getItem('shinrai.prefs');if(s){var j=JSON.parse(s);theme=j.theme||'light';if(j.locale)document.documentElement.lang=j.locale;}document.documentElement.dataset.theme=theme;}catch(e){document.documentElement.dataset.theme='light';}})();`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
    return (
        // font variable classes live on <html>: custom properties resolve var()
        // refs AT THE DECLARING ELEMENT — :root tokens composing
        // var(--font-fraunces) need the hashed vars ON :root (live-debugged
        // 2026-06-11; on <body> they computed to guaranteed-invalid → empty).
        <html lang="en" className={`${inter.variable} ${ibmPlexSans.variable}`} suppressHydrationWarning>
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
