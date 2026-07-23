/**
 * Brand art — bundled via Next so it ships in `.next/static` (Docker-safe).
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import bgJapanArt from "@/assets/bg-japan.jpg";

export const BG_JAPAN_URL: string =
    typeof bgJapanArt === "string" ? bgJapanArt : bgJapanArt.src;
