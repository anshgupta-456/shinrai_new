export type FactoryWorkflowStageId =
    | "email"
    | "drawings"
    | "files"
    | "sketch"
    | "quotes"
    | "approvals";

export type FactoryLocalized = {
    en: string;
    ja: string;
};

export type FactoryWorkflowStage = {
    id: FactoryWorkflowStageId;
    segment: string;
    label: FactoryLocalized;
    shortLabel: FactoryLocalized;
    detail: FactoryLocalized;
};

/** Factory cockpit copy — only strings referenced via factoryPageText(). */
export const FACTORY_PAGE_COPY = {
    workflow: {
        dueLabel: { en: "Due", ja: "納期" },
    },
    sketch: {
        pageCaption: { en: "Page {n}", ja: "{n}ページ" },
        pagesTruncated: {
            en: "Showing {shown} of {total} pages.",
            ja: "{total}ページ中 {shown}ページを表示しています。",
        },
    },
    quotes: {
        workbenchTitle: { en: "Quote input", ja: "見積入力" },
        draftQuote: { en: "Draft quote", ja: "見積ドラフトを作成" },
        drafting: { en: "Drafting…", ja: "ドラフト作成中…" },
        draftTitle: { en: "Quote draft", ja: "見積ドラフト" },
        copy: { en: "Copy", ja: "コピー" },
        evidenceTitle: { en: "Similar quote evidence", ja: "類似見積" },
        draftError: {
            en: "Could not create quote draft.",
            ja: "見積ドラフトを作成できませんでした。",
        },
    },
    cockpit: {
        listTitle: { en: "RFQ cases", ja: "RFQ案件一覧" },
        intakeTitle: { en: "Drawing emails and case candidates", ja: "図面メールと案件候補" },
        openCase: { en: "Open cockpit", ja: "コックピットを開く" },
        priorityHigh: { en: "High", ja: "高" },
        priorityNormal: { en: "Normal", ja: "通常" },
        owner: { en: "Owner", ja: "担当" },
        progress: { en: "Progress", ja: "進捗" },
        folderTree: { en: "Case folder", ja: "案件フォルダ" },
        filesTitle: { en: "Files", ja: "ファイル" },
        timeline: { en: "Timeline", ja: "タイムライン" },
        sketchPane: { en: "Sketch preview", ja: "図面プレビュー" },
        cadPane: { en: "CAD preview", ja: "CADプレビュー" },
        quotePane: { en: "Mitsumori", ja: "見積" },
        quoteDraft: { en: "Draft", ja: "ドラフト" },
        noSketch: { en: "No drawing linked.", ja: "図面未リンク" },
        noCad: { en: "No CAD linked.", ja: "CAD未リンク" },
        noQuote: { en: "No quote draft yet.", ja: "見積ドラフト未作成" },
        cadValid: { en: "Valid", ja: "検証済み" },
        openSketch: { en: "Open CAD review", ja: "CAD確認を開く" },
        openFiles: { en: "Open files", ja: "ファイルを開く" },
        openEmail: { en: "Open email", ja: "メールを開く" },
        draftQuote: { en: "Draft mitsumori", ja: "見積ドラフト作成" },
        previewQuote: { en: "Preview quote", ja: "見積プレビュー" },
        prepareApproval: { en: "Prepare send approval", ja: "送付承認を準備" },
        openApprovals: { en: "Open approvals", ja: "承認を開く" },
        leadTime: { en: "Lead time", ja: "納期" },
        businessDays: { en: "business days", ja: "営業日" },
        subtotal: { en: "Subtotal", ja: "小計" },
        tax: { en: "Tax (10%)", ja: "消費税 (10%)" },
        total: { en: "Total", ja: "合計" },
        createFromThread: { en: "Create case", ja: "案件化" },
        newCases: { en: "new", ja: "件" },
    },
} as const satisfies Record<string, Record<string, FactoryLocalized>>;

export const FACTORY_CASE_FOLDERS: Array<{
    id: string;
    label: FactoryLocalized;
}> = [
    { id: "01_inquiry", label: { en: "Inquiry", ja: "問い合わせ" } },
    { id: "02_documents", label: { en: "Documents", ja: "資料" } },
    { id: "03_analysis", label: { en: "Analysis", ja: "分析" } },
    { id: "04_cad", label: { en: "CAD data", ja: "CADデータ" } },
    { id: "05_quote", label: { en: "Quote", ja: "見積" } },
    { id: "06_communication", label: { en: "Communication", ja: "連絡" } },
];

export const FACTORY_WORKFLOW_STAGES: FactoryWorkflowStage[] = [
    {
        id: "email",
        segment: "email",
        label: { en: "RFQ intake", ja: "RFQ受付" },
        shortLabel: { en: "Email", ja: "メール" },
        detail: {
            en: "Detect drawing RFQs, extract sender, quantity, due date, and attachments.",
            ja: "図面RFQを検知し、依頼元・数量・納期・添付を抽出します。",
        },
    },
    {
        id: "drawings",
        segment: "cases",
        label: { en: "Case folder", ja: "案件フォルダ" },
        shortLabel: { en: "Cases", ja: "案件" },
        detail: {
            en: "Create or update the customer/project case with all related messages and files.",
            ja: "顧客・案件単位でメール、添付、仕様を整理します。",
        },
    },
    {
        id: "files",
        segment: "files",
        label: { en: "File understanding", ja: "ファイル理解" },
        shortLabel: { en: "Files", ja: "ファイル" },
        detail: {
            en: "OCR drawings, order sheets, and quote history, then index them into Factory Brain.",
            ja: "図面、注文書、過去見積をOCRし、Factory Brainへ索引します。",
        },
    },
    {
        id: "sketch",
        segment: "sketch",
        label: { en: "CAD review", ja: "CAD確認" },
        shortLabel: { en: "CAD", ja: "CAD" },
        detail: {
            en: "Convert verified SketchIR into deterministic OpenSCAD/STEP-ready geometry.",
            ja: "確認済みSketchIRを決定論的なOpenSCAD/STEP候補へ変換します。",
        },
    },
    {
        id: "quotes",
        segment: "quotes",
        label: { en: "Mitsumori", ja: "見積" },
        shortLabel: { en: "Quote", ja: "見積" },
        detail: {
            en: "Match past quotes, cost assumptions, and draft the estimate for operator review.",
            ja: "過去見積と原価前提を照合し、確認用の見積ドラフトを作成します。",
        },
    },
    {
        id: "approvals",
        segment: "approvals",
        label: { en: "Approval and send", ja: "承認・送付" },
        shortLabel: { en: "Approval", ja: "承認" },
        detail: {
            en: "HMAC-sealed human approval before any quote, email, or case action lands.",
            ja: "見積・メール・案件操作はHMAC承認後にだけ実行します。",
        },
    },
];

export function factoryText(locale: string, copy: FactoryLocalized): string {
    return locale === "ja" ? copy.ja : copy.en;
}

export function factoryPageText(
    locale: string,
    page: keyof typeof FACTORY_PAGE_COPY,
    key: string,
    vars?: Record<string, string>,
): string {
    const section = FACTORY_PAGE_COPY[page] as Record<string, FactoryLocalized>;
    const copy = section[key];
    if (!copy) return key;
    let text = factoryText(locale, copy);
    if (vars) {
        for (const [k, v] of Object.entries(vars)) {
            text = text.replaceAll(`{${k}}`, v);
        }
    }
    return text;
}

export function factoryStageIndex(stage: FactoryWorkflowStageId): number {
    return Math.max(0, FACTORY_WORKFLOW_STAGES.findIndex((s) => s.id === stage));
}
