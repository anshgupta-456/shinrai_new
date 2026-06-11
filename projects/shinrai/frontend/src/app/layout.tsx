import type { Metadata } from "next";
import { Fraunces, Inter } from "next/font/google";
import { AppProvider } from "@/lib/app-context";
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

const themeBoot = `(function(){try{var s=localStorage.getItem('shinrai.session');if(!s)return;var j=JSON.parse(s);var m=j.theme||'system';var r=m==='system'?(matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light'):m;document.documentElement.dataset.theme=r;if(j.locale)document.documentElement.lang=j.locale;}catch(e){}})();`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
    return (
        <html lang="en" suppressHydrationWarning>
            <head>
                <script dangerouslySetInnerHTML={{ __html: themeBoot }} />
            </head>
            <body
                className={`${inter.variable} ${fraunces.variable} antialiased`}
                style={{
                    fontFamily:
                        'var(--font-inter), "Zen Kaku Gothic New", system-ui, sans-serif',
                }}
            >
                <AppProvider>{children}</AppProvider>
            </body>
        </html>
    );
}
