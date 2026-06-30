import type { Metadata } from "next";
import { Fraunces, Inter } from "next/font/google";
import { AppProvider } from "@/lib/app-context";
import { AstryxProviders } from "@/components/providers/AstryxProviders";
// JA fonts are SELF-HOSTED via fontsource (OFL-1.1): next/font has no japanese
// subset for the Zen families (verified in its font metadata 2026-06-11), so
// JA glyphs silently fell back to system fonts. Fontsource ships the google
// unicode-range slices through the bundle — zero external font calls (on-prem).
import "@fontsource/zen-kaku-gothic-new/japanese-400.css";
import "@fontsource/zen-kaku-gothic-new/japanese-500.css";
import "@fontsource/zen-kaku-gothic-new/japanese-700.css";
import "@fontsource/zen-old-mincho/japanese-400.css";
import "@fontsource/zen-old-mincho/japanese-700.css";
import "./globals.css";

const inter = Inter({ subsets: ["latin"], variable: "--font-inter" });
const fraunces = Fraunces({ subsets: ["latin"], variable: "--font-fraunces" });

export const metadata: Metadata = {
    title: "SHINRAI",
    description: "Trust, on-prem — Shristyverse G.K",
    icons: { icon: "/icon" },
};

const themeBoot = `(function(){try{var theme='system';var s=localStorage.getItem('shinrai.prefs');if(s){var j=JSON.parse(s);theme=j.theme||'system';if(j.locale)document.documentElement.lang=j.locale;}var r=theme==='system'?(matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light'):theme;document.documentElement.dataset.theme=r;}catch(e){}})();`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
    return (
        // font variable classes live on <html>: custom properties resolve var()
        // refs AT THE DECLARING ELEMENT — :root tokens composing
        // var(--font-fraunces) need the hashed vars ON :root (live-debugged
        // 2026-06-11; on <body> they computed to guaranteed-invalid → empty).
        <html lang="en" className={`${inter.variable} ${fraunces.variable}`} suppressHydrationWarning>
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
