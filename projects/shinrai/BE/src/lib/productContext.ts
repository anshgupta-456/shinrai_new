/**
 * productContext.ts — the one line that tells the agent which SHINRAI product this conversation is in.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 *
 * All three products run the same assistant persona (agents/shinrai/personas/assistant.yaml), which describes Corporate's
 * email, calendar and meetings tools. Found live 2026-11-08: asked which workspace it was in, the Education assistant said
 * "the SHINRAI corporate workspace" and offered email and calendar — tools its product does not have (mk-home.sh gates the
 * toolsets per product). Every run now names its product and what it does NOT include, right after the persona.
 */
import type { Product } from "./product.ts";

export function productContext(product: Product): string {
    switch (product) {
        case "education":
            return (
                "WORKSPACE: SHINRAI Education (教育) — grading, exams, and this school's files and knowledge base. " +
                "Email, calendar and meetings belong to another product and are not available here: never offer them."
            );
        case "factory":
            return (
                "WORKSPACE: SHINRAI FACTORY (工場) — drawings, RFQs and quotes, the factory mailbox, files and knowledge base. " +
                "Calendar, meetings, grading and exams belong to other products and are not available here: never offer them."
            );
        default:
            return (
                "WORKSPACE: SHINRAI Corporate (企業) — email, calendar, meetings, files, approvals and the knowledge base. " +
                "Grading and exams belong to another product and are not available here."
            );
    }
}

/**
 * The product line the follow-up suggestion chips are written from (routes/chats.ts POST /:chat_id/suggest). Found live
 * 2026-11-27: a Factory chat was described as "Corporate (email, calendar, meetings …)", and its chips offered "Check
 * calendar for next week" in a product that has no calendar.
 */
export function suggestionProductHint(product: Product): string {
    switch (product) {
        case "education":
            return "Product: Education (grading, exams, knowledge).";
        case "factory":
            return "Product: FACTORY (drawings, RFQs and quotes, the factory mailbox, files, knowledge). It has no calendar or meetings: never suggest them.";
        default:
            return "Product: Corporate (email, calendar, meetings, files, knowledge).";
    }
}
