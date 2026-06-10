# P8·4 Email + Calendar UI Spec (EN/JA)

Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Design tokens: `globals.css` — cream background, terracotta accent, `shinrai-card`, `font-display` headings.

## Settings — Connected accounts

| Element | EN | JA |
|---------|----|----|
| Section title | Connected accounts | 連携アカウント |
| Google card title | Google (Gmail + Calendar) | Google（Gmail + カレンダー） |
| Status connected | Connected | 連携済み |
| Status not connected | Not connected | 未連携 |
| Connect button | Connect Google | Google を連携 |
| Disconnect button | Disconnect | 連携解除 |
| OAuth success toast | Google account connected | Google アカウントを連携しました |
| OAuth error toast | Connection failed | 連携に失敗しました |

Wireframe: card with email pill, status badge, primary Connect / ghost Disconnect.

## Email — 3-pane inbox

```
┌─────────────┬──────────────────┬─────────────────────────────┐
│ Folders     │ Thread list      │ Reading pane                │
│ Inbox ●     │ ● Needs you      │ Subject + from + date       │
│ Sent        │   Partner Co.    │ Body (plain)                │
│ Drafts      │   Invoice Q2     │ [Open in Assistant]         │
└─────────────┴──────────────────┴─────────────────────────────┘
```

| Element | EN | JA |
|---------|----|----|
| Folders: Inbox | Inbox | 受信トレイ |
| Folders: Sent | Sent | 送信済み |
| Folders: Drafts | Drafts | 下書き |
| Needs you badge | Needs you | 要対応 |
| Refresh | Refresh | 更新 |
| Compose | Compose | 作成 |
| Empty (no Google) | Connect Google in Settings to read mail. | メールを表示するには設定で Google を連携してください。 |
| Open in Assistant | Open in Assistant | アシスタントで開く |
| No thread selected | Select a conversation | スレッドを選択 |

Mobile: stack panes; back chevron returns to list.

## Calendar — week grid

| Element | EN | JA |
|---------|----|----|
| Week toggle | Week | 週 |
| Month toggle | Month | 月 |
| New event | New event | 予定を作成 |
| Empty (no Google) | Connect Google in Settings to see your calendar. | カレンダーを表示するには設定で Google を連携してください。 |
| Event drawer: location | Location | 場所 |
| Event drawer: attendees | Attendees | 参加者 |
| Event drawer: notes | Notes | メモ |
| Pending draft ghost | Pending approval | 承認待ち |

Week grid: terracotta blocks on cream; dashed outline for pending moat drafts (future slice).
