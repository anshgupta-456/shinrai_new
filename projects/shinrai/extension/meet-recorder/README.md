# SHINRAI Meet recorder (Chrome / Edge extension)

Records a Google Meet for SHINRAI **when Google is not transcribing it** (a personal Gmail account, or a Workspace meeting with transcription off). The person presses **Record** once, inside the Meet tab; after that recording, transcription and minutes are automatic. **No screen-share or tab-capture dialog** is involved. Audio goes **only** to the company's own SHINRAI server.

## How it works

1. **Connect once.** In SHINRAI → Meetings, press **Connect the Meet recorder** (or just **Join Google Meet** / **Record this Meet**: they connect it first when needed). SHINRAI gives the extension a *recorder-only* token (it can upload meeting audio and nothing else; every other SHINRAI route refuses it, and it stops working if the user's password changes or the user is disabled).
2. **Join from SHINRAI.** The **Join** button tells the extension which SHINRAI meeting the Meet link belongs to, then opens Meet. (Joining from a calendar invite or a Gmail link also works: the server matches the Meet code to the calendar event.)
3. **Google first.** In the call, the extension waits ~20 s to see whether Meet itself announces transcription — or Gemini's note-taking ("Gemini is taking notes"). If so, it does nothing: SHINRAI imports Google's transcript afterwards (Workspace only; Settings → Google must be connected). When the connected Google account is a Workspace one, it waits ~60 s and its question also says how to turn on Google's transcript.
4. **One click.** Otherwise a bar appears inside the Meet tab: *Record this meeting with SHINRAI?* — **Record** / *Not now*. A visible "● Recording by SHINRAI" bar stays on screen the whole time, with a **Stop** button, and reminds the person to tell participants. **Record this Meet** on the SHINRAI page is the same approval: the open Meet tab starts recording at once, or the Meet starts recording as soon as the person joins.
5. **Recording.** The recording is made in the Meet tab: the other participants' audio that Meet plays, mixed with this person's microphone, cut into ~5 s pieces. The microphone follows Meet's own mute button. Each piece goes through the extension to the server as soon as it exists (with retries). Nothing is kept in the browser. The server keeps every piece on disk the moment it arrives.
6. **End.** Leaving the call, closing the tab or pressing Stop sends the rest and tells the server to finish; it joins the pieces and transcribes them with SHINRAI's own speech recognition (speaker labels, minutes). If the laptop closes or the tab crashes, the server finishes the meeting by itself after ~8 quiet minutes — audio already sent is never lost.
7. **If Google's transcript also arrives** for the same meeting, Google's is shown and indexed; the extension's is kept but hidden.

## How the other participants' audio is reached

`meet-hook.js` runs inside the Meet page itself (`world: "MAIN"`, before Meet's scripts). It notes the WebRTC audio tracks Meet receives — it wraps one method, `RTCPeerConnection.prototype.setRemoteDescription`, which calls straight through — and does nothing else until the person approves a recording. Then (on a `shinrai-expose-audio` event from `content.js`) it puts each remote audio track in a hidden, muted `<audio>` element, where `content.js` picks it up together with the audio elements Meet itself uses. It never changes what Meet sends or plays, never stops a track, and sends nothing anywhere.

## Install (development / pilot)

1. `chrome://extensions` (or `edge://extensions`) → turn on **Developer mode** → **Load unpacked** → choose this folder (`projects/shinrai/extension/meet-recorder`). After updating the files press **Reload** on the extension card, then **reload any open Meet tab**. Until you do, Chrome keeps running the old background worker while the toolbar popup is already the new one; the popup notices (the worker reports its build, `BUILD` in `logic.js`, which must match the manifest's `version`) and offers **Reload the recorder** instead of a start the old worker cannot carry out (0.1.0 answered that with `capture_failed`). Bump `version` and `BUILD` together, or the popup cannot tell the copies apart.

**When a meeting is not recorded, the extension says why (0.2.1).** Nothing about a failed attempt used to be kept or shown: the Meet tab went on saying "Recording" while the server refused every piece, the popup said "Connected" from the pairing it had stored, and a failed start showed the bare word "failed". Now:
- the popup asks the server each time it opens: **Connected**, **SHINRAI no longer accepts this recorder** (pair again on the Meetings page) or **SHINRAI is not answering**;
- while recording, audio that is not arriving is shown on the Meet tab's bar and in the popup (refused · not answering · a part not accepted), and called off when it arrives again;
- a start that fails shows its real reason, and every failure is kept as **Last problem** (`lastError` in the extension's storage) — also a meeting that ended with nothing, or only part, on the server;
- a call to the server gives up after 6 s (the popup's check after 3 s), so a busy server cannot hold up the start; and a Meet tab that was open before the extension was loaded starts at once instead of answering "join the call first".

**A "Transcripts" label no longer silences the recorder (0.2.3).** Any text on the Meet page that mentioned a transcript — a menu item or tab called "Transcripts", a tooltip — was taken for Google's "Transcription started" notice, and the extension then stayed quiet for the whole meeting: no question, no recording, nothing kept to say why. Reproduced in a real browser with one `role="menuitem"` reading "Transcripts". Now (a) text inside menus, menu items, tabs, list options and tooltips is not read as a notice, and (b) Google transcribing keeps SHINRAI quiet **only when SHINRAI can bring Google's transcript in** (a Workspace Google account with the Meet permission). On a personal Gmail account, or with no Google account connected, Google's transcript can never reach SHINRAI, so the recorder asks as usual; the popup says which case it is.

To check the real thing (not the fakes in `tests/`): run the extension in a throwaway Edge profile with Playwright (`channel: "msedge"`, `--load-extension`), serve a stand-in Meet page for `https://meet.google.com/**` with `context.route`, pair by writing `pairing` into `chrome.storage.local` from the service worker, and call the worker's own `startInTab(tabId)`.
2. The extension's ID is fixed: `hphilbchgnpjpgohnpppkpnbcgffobma` (from the `key` in `manifest.json`).
3. Open SHINRAI → Meetings → **Connect the Meet recorder**.

The microphone is the Meet page's own permission (the one Meet asked for when you joined), so the extension has no microphone page of its own.

### A company's own SHINRAI address

The manifest ships with `localhost:3137`, `127.0.0.1:3137` and `shinrai.shristyverse.com`. For another address open the extension's **Options** page and add the SHINRAI web address **and** its server (API) address; Chrome asks permission for exactly those two origins.

## Other ways to start

- **Alt+Shift+R** (Mac: ⌥⇧R), **right-click the Meet page → "Record this meeting with SHINRAI"**, or **toolbar icon → Start recording** start the recorder in the Meet tab the same way. A Meet tab opened before the extension was installed gets the recorder put into it then.
- The browser lets a page use audio only after one click on it. Joining a Meet is such a click, so recording normally starts at once; if not, the bar says *Click Record to start* and recording begins on that click (it is not retried in the background).

If the extension is installed but **not paired**, the Meet page says so once (*"not connected yet — open SHINRAI → Meetings and press Connect the Meet recorder"*) instead of staying silent.

## What has been verified

- With fakes for the browser (`npm test`, no browser needed): the decisions, the uploader, the service worker (pairing, which meeting, relaying pieces only from the recording tab, finishing on Stop / leaving / closing), the in-tab recorder (remote audio added once each, the person's microphone but never Meet's copy of it twice, Meet's mute followed, pieces in order with "end" after the last, no track of the call ever stopped, waiting for the person's click when the browser wants one) and the sender.
- The 0.1 extension (tab capture) was run in a real Microsoft Edge against the running SHINRAI with a stand-in for Meet.

**Not verified yet:** this 0.2 in-tab recording in a real Chrome / Edge on the real Google Meet (it needs a Google login). Meet's markup and internals are Google's and change: "am I in the call" is detected by Meet's leave-call button, "Google is transcribing" by on-screen notices, the mute state by Meet's microphone button (`data-is-muted`), and the other participants' audio by Meet's WebRTC tracks. If a recording turns out to hold only your own voice, check the popup (toolbar icon) and report it. Chrome Web Store packaging is not exercised.

**Chrome 137+ and `--load-extension`:** branded Chrome ignores the command-line switch for loading unpacked extensions; use *Load unpacked* in `chrome://extensions` (it works), or Edge.

Known limits: Chrome / Edge only; a piece still being sent when the browser closes is lost (everything already sent is kept); Gemini's notes alone (without "Also start a transcript") stay in Google Docs and are not imported, although the extension then does not ask to record.

## Development

```bash
npm test   # node --test, no browser needed
```

Files: `manifest.json` · `background.js` (service worker: pairing, which meeting, start / finish, relaying pieces) · `meet-hook.js` (Meet page, main world: makes the remote audio reachable) · `content.js` (Meet page: the bar, the recorder) · `offscreen.js` (sends the pieces to the server, with retries) · `page.js` (SHINRAI-page bridge) · `popup.*` · `options.*` · `logic.js` (pure decisions + uploader, shared and tested).

`tools/make-key-and-icons.mjs` produced the pinned ID and the icons. For the Chrome Web Store, remove `key` from the manifest (the store assigns its own ID, and the page bridge needs no ID).
