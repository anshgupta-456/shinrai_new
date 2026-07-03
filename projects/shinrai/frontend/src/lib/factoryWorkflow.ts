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

export type FactoryAgent = {
    id: string;
    stage: FactoryWorkflowStageId;
    name: FactoryLocalized;
    role: FactoryLocalized;
    responsibility: FactoryLocalized;
    status: "active" | "review" | "draft" | "pending";
};

export type FactoryDemoCase = {
    id: string;
    customer: FactoryLocalized;
    title: FactoryLocalized;
    tier: "easy" | "standard" | "complex";
    status: FactoryWorkflowStageId;
    due: string;
    files: number;
    attention: FactoryLocalized;
};

/** Factory cockpit chrome — one locale at a time via factoryPageText(). */
export const FACTORY_PAGE_COPY = {
    workflow: {
        sidebarFlowTitle: { en: "RFQ Flow", ja: "RFQフロー" },
        agentsKicker: { en: "Agents", ja: "Agents" },
        agentsSubtitle: {
            en: "They stop where human judgment is required",
            ja: "人が確認すべき場所で止めます",
        },
        caseBoardKicker: { en: "Case cockpit", ja: "Case cockpit" },
        caseBoardTitle: { en: "Case work by RFQ", ja: "案件ごとの作業状態" },
        openCaseFiles: { en: "Open case files", ja: "案件ファイルを見る" },
        dueLabel: { en: "Due", ja: "納期" },
        filesLabel: { en: "files", ja: "ファイル" },
        drawingEmailsWaiting: {
            en: "{count} drawing email waiting for case confirmation.",
            ja: "{count}件の図面メールが案件確認を待っています。",
        },
        drawingEmailsWaitingPlural: {
            en: "{count} drawing emails waiting for case confirmation.",
            ja: "{count}件の図面メールが案件確認を待っています。",
        },
    },
    drawings: {
        bannerTitle: { en: "RFQ cockpit", ja: "RFQコックピット" },
        bannerSubtitle: {
            en: "Manage email intake, case folders, file understanding, CAD review, quote drafting, and approval as one manufacturing workflow.",
            ja: "メールから案件、ファイル理解、CAD確認、見積、承認送付までを1つの流れで管理します。",
        },
        metricDrawingMail: { en: "Drawing mail", ja: "図面メール" },
        metricVlmEval: { en: "VLM eval", ja: "VLM評価" },
        metricVlmRunning: { en: "running", ja: "実行中" },
        metricCadTruth: { en: "CAD truth", ja: "製造正データ" },
        flowKicker: { en: "Operating flow", ja: "運用フロー" },
        flowTitle: { en: "Exhibition-ready standard flow", ja: "展示用の標準フロー" },
        intakeKicker: { en: "Live intake", ja: "ライブ受付" },
        intakeTitle: { en: "Drawing emails and case candidates", ja: "図面メールと案件候補" },
        openEmail: { en: "Open email", ja: "メールへ" },
        unread: { en: "Unread", ja: "未読" },
        createCase: { en: "Create case", ja: "案件化" },
        emptyHint: {
            en: "For the exhibition, load the AI test corpus into Files, then run page understanding and CAD review in Sketch.",
            ja: "展示ではAIテストデータをFilesへ取り込み、Sketchでページ理解とCAD確認を実行できます。",
        },
    },
    email: {
        bannerTitle: { en: "RFQ email intake", ja: "RFQメール受付" },
        bannerSubtitle: {
            en: "Detect drawings, order sheets, and quote requests, then create or update the case folder before file understanding.",
            ja: "図面・注文書・見積依頼を検知し、新規顧客なら案件フォルダを作ってからファイル理解へ渡します。",
        },
        metricThreads: { en: "Threads", ja: "スレッド" },
        metricUnread: { en: "Unread", ja: "未読" },
        metricPendingSeal: { en: "Pending seal", ja: "承認待ち" },
    },
    files: {
        bannerTitle: { en: "Case files and GBrain", ja: "案件ファイルとGBrain" },
        bannerSubtitle: {
            en: "Organize RFQs, drawings, specs, quote history, and CAD outputs like an operating system, then index page understanding into Factory Brain.",
            ja: "OSのフォルダのようにRFQ、図面、仕様、過去見積、CAD成果物を分け、ページ理解をFactory Brainへ索引します。",
        },
        metricIndexed: { en: "Indexed", ja: "索引済み" },
        metricOcr: { en: "OCR", ja: "OCR" },
        metricBoundary: { en: "Boundary", ja: "境界" },
    },
    sketch: {
        bannerTitle: {
            en: "Drawing understanding to CAD review",
            ja: "図面理解からCAD確認へ",
        },
        bannerSubtitle: {
            en: "Review every PDF page, confirm extracted dimensions, and generate OpenSCAD from SketchIR. Mesh previews are reference only, not manufacturing truth.",
            ja: "PDF全ページを見ながら寸法を確認し、SketchIRからOpenSCADを生成します。メッシュは参考表示で、製造正データではありません。",
        },
        metricStatus: { en: "Status", ja: "状態" },
        metricIdle: { en: "idle", ja: "待機" },
        metricSourcePages: { en: "Source pages", ja: "ソースページ" },
        metricOutput: { en: "Output", ja: "出力" },
        pageCaption: { en: "Page {n}", ja: "{n}ページ" },
        pagesTruncated: {
            en: "Showing {shown} of {total} pages.",
            ja: "{total}ページ中 {shown}ページを表示しています。",
        },
    },
    quotes: {
        bannerTitle: {
            en: "Mitsumori draft and evidence review",
            ja: "見積ドラフトと根拠確認",
        },
        bannerSubtitle: {
            en: "Connect confirmed drawing specs to quote history, material, process, and lead-time evidence, then stop at approval before sending.",
            ja: "確定した図面仕様を過去見積・材料・工程・納期の根拠に接続し、送信前は承認ゲートで止めます。",
        },
        metricSpecInput: { en: "Spec input", ja: "仕様入力" },
        metricReady: { en: "ready", ja: "あり" },
        metricMissing: { en: "missing", ja: "未入力" },
        metricMatches: { en: "Matches", ja: "類似見積" },
        metricDraft: { en: "Draft", ja: "ドラフト" },
        metricDraftReady: { en: "ready", ja: "作成済み" },
        metricNotYet: { en: "not yet", ja: "未作成" },
        workbenchKicker: { en: "Mitsumori", ja: "見積" },
        workbenchTitle: { en: "Quote input", ja: "見積入力" },
        draftQuote: { en: "Draft quote", ja: "見積ドラフトを作成" },
        drafting: { en: "Drafting…", ja: "ドラフト作成中…" },
        loadSample: { en: "Load RFQ sample", ja: "RFQサンプルを入力" },
        workbenchHint: {
            en: "Drafts are not sent. Confirm price and lead time, then use the approval gate before sending.",
            ja: "ドラフトは送信されません。価格・納期を確認し、送付前に承認ゲートを通してください。",
        },
        draftKicker: { en: "Draft", ja: "Draft" },
        draftTitle: { en: "Quote draft", ja: "見積ドラフト" },
        copy: { en: "Copy", ja: "コピー" },
        evidenceKicker: { en: "Evidence", ja: "Evidence" },
        evidenceTitle: { en: "Similar quote evidence", ja: "類似見積" },
        draftError: {
            en: "Could not create quote draft.",
            ja: "見積ドラフトを作成できませんでした。",
        },
        sampleBrief: {
            en: "Tanaka Trading / Flange Part A / SS400 / 160mm x 100mm / φ40 center hole / 4 x φ12 bolt holes / tolerance ±0.1mm / no surface treatment / qty 50",
            ja: "田中商事 / フランジ部品A / SS400 / 160mm x 100mm / φ40中心穴 / 4 x φ12ボルト穴 / 公差±0.1mm / 表面処理なし / 数量50個",
        },
    },
    cockpit: {
        listTitle: { en: "RFQ cases", ja: "RFQ案件一覧" },
        listSubtitle: {
            en: "Select a case to open the unified RFQ cockpit.",
            ja: "案件を選んで統合RFQコックピットを開きます。",
        },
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
        quotePane: { en: "Quote estimate", ja: "見積概算" },
        quoteDraft: { en: "Draft", ja: "ドラフト" },
        noSketch: { en: "Upload a drawing in Sketch and link the CAD job to this case.", ja: "Sketchで図面をアップロードし、CADジョブを案件に紐付けてください。" },
        noCad: { en: "No CAD preview yet.", ja: "CADプレビューはまだありません。" },
        cadValid: { en: "Valid", ja: "検証済み" },
        openSketch: { en: "Open CAD review", ja: "CAD確認を開く" },
        openFiles: { en: "Open files", ja: "ファイルを開く" },
        openEmail: { en: "Open email", ja: "メールを開く" },
        draftQuote: { en: "Draft mitsumori", ja: "見積ドラフト作成" },
        previewQuote: { en: "Preview quote", ja: "見積プレビュー" },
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

export const FACTORY_AGENTS: FactoryAgent[] = [
    {
        id: "intake",
        stage: "email",
        name: { en: "Intake Agent", ja: "受付エージェント" },
        role: { en: "RFQ mail and case creation", ja: "RFQメールと案件作成" },
        responsibility: {
            en: "Classifies inbound mail, detects drawing attachments, and proposes the customer/project case.",
            ja: "受信メールを分類し、図面添付を検知して顧客・案件フォルダを提案します。",
        },
        status: "active",
    },
    {
        id: "librarian",
        stage: "files",
        name: { en: "Librarian Agent", ja: "整理エージェント" },
        role: { en: "Folders, OCR, and indexing", ja: "フォルダ・OCR・索引" },
        responsibility: {
            en: "Places files into RFQ folders and records page-level understanding in Factory Brain.",
            ja: "RFQフォルダへ資料を配置し、ページ単位の理解をFactory Brainへ記録します。",
        },
        status: "active",
    },
    {
        id: "cad",
        stage: "sketch",
        name: { en: "CAD Agent", ja: "CADエージェント" },
        role: { en: "SketchIR to deterministic CAD", ja: "SketchIRからCAD生成" },
        responsibility: {
            en: "Uses the selected vision/OCR brain to extract geometry, then asks for operator confirmation.",
            ja: "選定済みのvision/OCR脳で形状を抽出し、オペレーター確認へ渡します。",
        },
        status: "review",
    },
    {
        id: "quote",
        stage: "quotes",
        name: { en: "Mitsumori Agent", ja: "見積エージェント" },
        role: { en: "Cost, lead time, and draft quote", ja: "原価・納期・見積ドラフト" },
        responsibility: {
            en: "Combines confirmed specs with similar quotes and flags missing pricing assumptions.",
            ja: "確定仕様と類似見積を合わせ、不足する価格前提を明示します。",
        },
        status: "draft",
    },
    {
        id: "approval",
        stage: "approvals",
        name: { en: "Approval Agent", ja: "承認エージェント" },
        role: { en: "HMAC trust gate", ja: "HMAC信頼ゲート" },
        responsibility: {
            en: "Keeps every mutating action pending until a human seals it.",
            ja: "人が承認印を押すまで、すべての変更操作を保留します。",
        },
        status: "pending",
    },
];

export const FACTORY_DEMO_CASES: FactoryDemoCase[] = [
    {
        id: "RFQ-2026-0703-001",
        customer: { en: "Sample Manufacturing Co., Ltd.", ja: "株式会社サンプル製作所" },
        title: { en: "Plate bracket, SS400, qty 50", ja: "プレートブラケット、SS400、50個" },
        tier: "easy",
        status: "sketch",
        due: "2026-07-10",
        files: 5,
        attention: {
            en: "Hole positions need operator confirmation before CAD release.",
            ja: "CAD確定前に穴位置の確認が必要です。",
        },
    },
    {
        id: "RFQ-2026-0703-002",
        customer: { en: "Tanaka Precision Co., Ltd.", ja: "田中精密株式会社" },
        title: { en: "Multi-view machined cover, qty 20", ja: "多面加工カバー、20個" },
        tier: "standard",
        status: "files",
        due: "2026-07-12",
        files: 8,
        attention: {
            en: "Order sheet and drawing pages must be linked before quoting.",
            ja: "見積前に注文書ページと図面ページの紐付けが必要です。",
        },
    },
    {
        id: "RFQ-2026-0703-003",
        customer: { en: "Kobe Industrial Works", ja: "神戸インダストリアル" },
        title: { en: "Assembly packet with tolerances", ja: "公差付き組立パケット" },
        tier: "complex",
        status: "quotes",
        due: "2026-07-15",
        files: 14,
        attention: {
            en: "Material, heat treatment, and subcontract process assumptions need review.",
            ja: "材質、熱処理、外注工程の前提確認が必要です。",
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

export function factoryAgentStatusLabel(locale: string, status: FactoryAgent["status"]): string {
    const labels: Record<FactoryAgent["status"], FactoryLocalized> = {
        active: { en: "Active", ja: "稼働中" },
        review: { en: "Review", ja: "要確認" },
        draft: { en: "Draft", ja: "ドラフト" },
        pending: { en: "Pending", ja: "承認待ち" },
    };
    return factoryText(locale, labels[status]);
}
