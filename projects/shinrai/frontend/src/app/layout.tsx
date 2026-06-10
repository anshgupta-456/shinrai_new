import type { Metadata } from "next";
import { Fraunces, Inter, Zen_Kaku_Gothic_New, Zen_Old_Mincho } from "next/font/google";
import { AppProvider } from "@/lib/app-context";
import "./globals.css";

const inter = Inter({ subsets: ["latin"], variable: "--font-inter" });
const fraunces = Fraunces({ subsets: ["latin"], variable: "--font-fraunces" });
const zenKaku = Zen_Kaku_Gothic_New({
    weight: ["400", "500", "700"],
    subsets: ["latin"],
    variable: "--font-zen-kaku",
});
const zenOld = Zen_Old_Mincho({ weight: ["400", "700"], subsets: ["latin"], variable: "--font-zen-old" });

export const metadata: Metadata = {
    title: "SHINRAI",
    description: "Trust, on-prem — Shristyverse G.K",
    icons: { icon: "/icon" },
};

const themeBoot = `(function(){try{var s=localStorage.getItem('shinrai.session');if(!s)return;var j=JSON.parse(s);var m=j.theme||'system';var r=m==='system'?(matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light'):m;document.documentElement.dataset.theme=r;}catch(e){}})();`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
    return (
        <html lang="en" suppressHydrationWarning>
            <head>
                <script dangerouslySetInnerHTML={{ __html: themeBoot }} />
            </head>
            <body
                className={`${inter.variable} ${fraunces.variable} ${zenKaku.variable} ${zenOld.variable} antialiased`}
                style={{
                    fontFamily: "var(--font-inter), var(--font-zen-kaku), system-ui, sans-serif",
                }}
            >
                <AppProvider>{children}</AppProvider>
            </body>
        </html>
    );
}
