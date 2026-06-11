// (shell)/template.tsx — re-mounts on every navigation: the entrance-only page
// transition (6px rise + fade; exit animations cost more than they give on the
// app router). Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
export default function ShellTemplate({ children }: { children: React.ReactNode }) {
    return <div className="page-enter h-full min-h-0 flex-1 overflow-hidden">{children}</div>;
}
