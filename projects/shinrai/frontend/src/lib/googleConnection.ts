/**
 * googleConnection.ts — when the Google card must offer "Connect" again although an account is stored.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */

/** The parts of GET /agent/oauth/google/status this decision reads. */
export interface GoogleConnectionState {
    connected: boolean;
    /** The stored login no longer works (revoked, or a "Testing" Google app's 7-day token). */
    login_expired?: boolean;
    /** Permissions added since this account connected (a reconnect grants them). */
    missing_scopes?: string[];
}

/** A stored login Google no longer accepts: nothing new syncs until Google is connected again. */
export function googleLoginExpired(s: GoogleConnectionState | null | undefined): boolean {
    return !!s?.connected && s.login_expired === true;
}

/** Connected, but Google must be connected again: the login expired, or a newer permission was never granted. */
export function googleNeedsReconnect(s: GoogleConnectionState | null | undefined): boolean {
    return !!s?.connected && (s.login_expired === true || (s.missing_scopes?.length ?? 0) > 0);
}

const OAUTH_FAILURE: Record<string, { en: string; ja: string }> = {
    access_denied: {
        en: "Google did not allow it: the sign-in was cancelled, or this Google account is not on the app's test users (Google Auth Platform → Audience).",
        ja: "Google が許可しませんでした。サインインがキャンセルされたか、この Google アカウントがアプリのテストユーザーに登録されていません（Google Auth Platform → 対象）。",
    },
    invalid_state: {
        en: "The sign-in link expired (it lasts a few minutes). Press Connect Google again.",
        ja: "サインインの有効期限が切れました（数分間有効）。もう一度「Google を接続」を押してください。",
    },
    state_already_used: {
        en: "This sign-in link was already used. Press Connect Google again.",
        ja: "このサインインのリンクは使用済みです。もう一度「Google を接続」を押してください。",
    },
    link_expired: {
        en: "The sign-in was not finished in time (it lasts a few minutes). Press Connect Google again.",
        ja: "サインインが時間内に完了しませんでした（数分間有効）。もう一度「Google を接続」を押してください。",
    },
    link_not_yours: {
        en: "This Google sign-in was started by a different account, so it was not connected here. If you want to connect Google, press Connect Google yourself.",
        ja: "この Google サインインは別のアカウントが開始したものなので、ここには接続していません。Google を接続する場合は、ご自身で「Google を接続」を押してください。",
    },
    missing_code: {
        en: "Google came back without a sign-in code. Press Connect Google again.",
        ja: "Google からサインインコードが返りませんでした。もう一度「Google を接続」を押してください。",
    },
    no_refresh_token: {
        en: "Google did not return a lasting login. Remove SHINRAI at myaccount.google.com → Security → Third-party connections, then connect again.",
        ja: "Google から継続ログインが返りませんでした。myaccount.google.com → セキュリティ → サードパーティ接続 で SHINRAI を削除してから、もう一度接続してください。",
    },
    exchange_failed: {
        en: "The server could not finish the sign-in with Google. Try again; if it repeats, the server log says why.",
        ja: "サーバーが Google とのサインインを完了できませんでした。もう一度お試しください。繰り返す場合はサーバーログに理由があります。",
    },
    redirect_uri_mismatch: {
        en: "Google rejected the return address (redirect_uri_mismatch) — see the setup help below.",
        ja: "Google が戻り先アドレスを拒否しました（redirect_uri_mismatch）。下のセットアップ手順をご確認ください。",
    },
    admin_policy_enforced: {
        en: "Your Google Workspace administrator does not allow this app.",
        ja: "Google Workspace の管理者がこのアプリを許可していません。",
    },
    org_internal: {
        en: "This Google app is limited to its own organisation's accounts.",
        ja: "この Google アプリは自組織のアカウントに限定されています。",
    },
};

/** What a failed Google sign-in (`?oauth=error&reason=…`) means, in the UI language; unknown reasons are shown as they came. */
export function oauthFailureText(reason: string | null, locale: string): string {
    const ja = locale === "ja";
    const known = reason ? OAUTH_FAILURE[reason] : undefined;
    if (known) return ja ? known.ja : known.en;
    const head = ja ? "Google との連携に失敗しました" : "Google connection failed";
    return reason ? `${head} (${reason.slice(0, 60)})` : head;
}
