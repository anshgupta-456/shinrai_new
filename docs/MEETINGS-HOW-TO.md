# Meetings — how it works and how to use it (Corporate)

Written 2026-11-04, after the email/meetings security review. Every step below was checked against the code
(`projects/shinrai`). Meetings is a **Corporate** feature: the page is `/corporate/meetings`; the API refuses it for
Education and Factory.

## 1. What must be running or connected first

| Needed for | What |
|---|---|
| Any transcript | The ASR sidecar (`asr/`, port 8211) with its models in `SHINRAI_ASR_MODELS` (default `/models/asr`): kotoba-whisper-v2.0-faster, faster-whisper-large-v3-turbo-ct2 and the sherpa-onnx diarizer. |
| Live captions | Set `SHINRAI_ASR_URL` on Core **explicitly**. Without it, recordings use `http://127.0.0.1:8211` but captions use `http://asr:8211`, so captions say "temporarily unavailable" while uploads work. |
| Playing back .qta, .caf, .mov … | `ffmpeg` on PATH (Core makes an MP3 copy for the browser). |
| Minutes | The minutes model: `SHINRAI_GENIUS_URL` (or the Spark seam via `SHINRAI_INFERENCE_SEAM_MEETINGS`). Without it you get a `[TBD]` review draft. Approving minutes also needs `SHINRAI_MOAT_SECRET`. |
| Asking the Assistant about a meeting | `SHINRAI_BRAIN_URL` (transcripts are indexed into the Brain). |
| Calendar events on the page | Google connected in Settings (calendar permission). |
| Google Meet transcript import | A Google **Workspace** account whose meetings Google transcribes (personal Gmail never gets transcripts) · the Google Meet REST API enabled in the GCP project · the `meetings.space.readonly` permission (an account connected before it was added shows "Reconnect Google once") · `SHINRAI_SYNC_ENABLED=1` for the automatic import (otherwise press "Check now"). |
| The Meet recorder extension | Chrome or Edge 116 or newer. |

## 2. Step by step

**1. Pick the meeting.** The page loads calendar events from 14 days back to 14 days ahead and selects today's first
event. Click an event in the timeline or list to make it the workspace: everything you record or upload is filed under
that event.

**2. Record or upload.**
- "● Record" uses the microphone. "● Record this Meet" (shown when the Meet recorder extension is installed and the event
  has a Meet link) records the Meet in its own tab — the other participants and you — with no share dialog: at once when
  the Meet is open and you are in the call, otherwise as soon as you join. Only without the extension is there "● Record
  Meet (screen share)", which opens the browser's share dialog (pick the Meet tab, tick "Also share tab audio"); nothing
  opens that dialog by itself any more — "Join Google Meet" never does.
- "Start instant meeting" stays on the instant meeting (it used to jump to today's first calendar event, filing the
  recording there).
- The recording lives only in the page until you press Stop, which uploads it. Do not reload or close the tab before that.
- "Upload audio" takes m4a, mp3, wav, webm, ogg, opus, flac, qta, caf, aiff, amr, 3gp, wma, mov, mp4, mkv and similar,
  up to 240 MB.
- The card shows Transcribing… then Transcribed. A failure shows the reason and retries by itself if the transcriber
  was away.
- Language: uploads and in-page recordings ask the transcriber for the **current UI language** (EN/JA switch). Switch
  the UI to the language spoken in the meeting before recording or uploading.

**3. Live captions (optional).** "Start captions", allow the microphone; lines appear as you speak, credited to you.
"Stop captions" ends the session: the server first transcribes the last words (the button says "Saving the last
words…"), then keeps the captions as the meeting's transcript — shown in the Transcript panel, usable for minutes, speaker
renaming and the Assistant. Several caption sessions of one meeting make one transcript, laid end to end. A transcript of
the meeting's recording (an upload, the extension's or Google's) replaces it; delete that and the captions' transcript
shows again. Deleting the captions' transcript deletes the captions. Captions use this computer's microphone only.
Switching to another meeting ends the caption session (its captions stay with the meeting they were said in).

**4. The Meet recorder extension.**
- Install: `chrome://extensions` → Developer mode → Load unpacked → `extension/meet-recorder` (after an update: Reload on
  the extension card, then reload open Meet tabs). For your own server, add the SHINRAI web address and API address in the
  extension's Options.
- In Meetings, press "Connect the Meet recorder" ("Join Google Meet" and "Record this Meet" also connect it when needed).
  It pairs for 30 days (changing your password ends the pairing).
- Join with "Join Google Meet" on the SHINRAI event; that tells the extension which event it is. Join never opens a
  screen-share dialog.
- About 20 s after joining (60 s on a Google Workspace account, so you can turn on Google's transcript first), if Google
  is not transcribing and Gemini is not taking notes, Meet shows "Record this meeting with SHINRAI?" — press **Record**.
  That one click is all: the extension records in the Meet tab (others' audio + your microphone, following Meet's mute), no
  shortcut, icon or share dialog needed. Alt+Shift+R, the SHINRAI icon and right-click → "Record this meeting with SHINRAI"
  also start it. A red "Recording by SHINRAI" bar shows while it records — tell the participants.
- It stops on Stop, on leaving the call (after 10 s) or on closing the tab; the audio is then transcribed with automatic
  language detection. If the laptop closes, the server finishes the recording after 8 quiet minutes. A recording whose
  first piece of audio never arrived is set aside after 60 minutes so it no longer blocks new ones.

**5. Google Meet transcripts (Workspace).** Turn on "Transcripts" in the Meet (or "Take notes with Gemini" with "Also start
a transcript": Gemini's notes alone stay in Google Docs and are not imported). Within about 10 minutes after it ends,
SHINRAI imports meetings that ended in the last 7 days ("Check now" on the "Google Meet transcripts" card imports at once).
A personal Google account (gmail.com and the like) is shown as such on that card: Google never transcribes its meetings, so
SHINRAI does not ask Google — the extension records those meetings instead. The
transcript lands on the calendar event with the same Meet link. If two events carry the same Meet link (for example an
outsider's invite that copied it), or none does, it is filed under `gmeet-<code>-<date>` instead of guessing. Speaker
names come from Google; guests and phone participants are marked "(guest)" / "(phone)". Google's transcript replaces
the extension's for the same meeting; delete Google's and the extension's comes back (shown, written up and in the Brain
again), unless another Google transcript of that meeting is still there.

**6. Rename speakers.** In the Transcript panel, type a name over S1, S2 … (attendee names are suggested). It saves after
half a second; minutes, search and the Assistant then use the names. The panel shows the whole transcript.

**7. Generate and approve minutes.** Choose a template, optionally type notes, press "Generate minutes". A preview appears
(you can export Markdown) and an approval card "Minutes for meeting …" appears in the Meetings pending list and in
Approvals. Approve it and the minutes are saved under the meeting (kind `minutes`, folder `/minutes`). Each "Generate"
makes a new card; reject the ones you do not want. Minutes are written in the UI language. Very long minutes (about
1,700 Japanese or 5,500 English characters) are too large for one approval: the page says so instead of making a card.
Shorten the notes or the template, or export the Markdown.

**8. Find it in the Assistant.** Transcripts are in the Brain as "Meeting transcript: <recording name>" (in-page
recordings are `recording-<number>`, extension recordings `meet-<code>-<date>`). Ask the Assistant about the meeting;
citations point at transcript lines with times. Approved minutes are a file, not indexed into the Brain.

**9. Playback.** The player above the transcript plays the newest recording of the meeting; click a timestamp to seek.

## 3. What changed in the 2026-11 security review (meetings part)

- Minutes are sent for approval by Core itself, from the exact text generated. The Assistant chat ("✦ minutes …") is no
  longer involved, so transcript text an outside participant spoke cannot steer an agent.
- The dock no longer receives an invite's description or attendee list (an outsider writes those); only title, time and
  event id.
- A Meet link copied into an outsider's invite can no longer capture another meeting's transcript or recording.
- The Meetings API answers only in Corporate.
- Guest and phone speakers are labelled, so a guest who types a colleague's name is not credited as that colleague.
- Deleting a recording also deletes its playback copy, and a transcription that finishes after the recording was deleted
  is discarded; deleting a Google transcript keeps it from being re-imported; a replaced transcript leaves the Brain.
- Long Japanese notes no longer break "Generate minutes" (they were sent in the URL); the caption buffer no longer grows
  without limit when the transcriber is down; rebuilding notes works twice; two Google Docs links no longer collide;
  "Print / PDF" prints.
- Live captions keep meeting time: before, each caption after a pause was stamped a little earlier, adding up over the
  meeting (up to 15 s after a transcriber outage). The first words after a long silence are now one caption, not a
  fragment and a repeat.
- A recording deleted while its MP3 playback copy is being made gets no copy, and its audio is removed too, also when
  ffmpeg fails or times out (on Windows ffmpeg keeps the file locked until it exits, so the delete could not remove it).
- Minutes whose 200th character is an emoji or a rare kanji now make an approval card instead of failing.

## 4. Known limits (not changed)

- "Start instant meeting" files recordings under the shared id `adhoc-workspace` (every instant meeting is the same
  "Instant meeting" workspace on the page).
- The extension's in-tab recording (0.2) is verified against a fake browser only, not yet in a real Chrome on the real
  Google Meet (see `extension/meet-recorder/README.md`).
- The transcription language follows the UI language rather than being detected (a product decision; extension
  recordings are detected).
- The extension decides "Google is transcribing" from text on the Meet page, so a chat message containing
  "transcription" / 「文字起こし」 suppresses its prompt; it also trusts any API address an allowed SHINRAI page gives it.
- The Google Meet import reads at most 2,000 transcript entries per meeting.
- Minutes longer than about 1,700 Japanese characters cannot be approved: the approval token is capped at 8 KB, and
  raising that cap is a decision about the approval gate, not a bug fix.

## 5. Settings (defaults)

Core: `SHINRAI_ASR_URL` (recordings `127.0.0.1:8211`, captions `http://asr:8211`) · `SHINRAI_ASR_ENGINE` (auto) ·
`SHINRAI_ASR_WINDOW_TIMEOUT_MS` (60000) · `SHINRAI_ASR_BUSY_RETRY_MS` (5000; 20 min total) ·
`SHINRAI_MEETING_CHUNK_MAX_BYTES` (1 MiB) · `SHINRAI_MEETING_SESSION_BUFFER_BYTES` (8 MiB) ·
`SHINRAI_MEETING_SESSION_IDLE_MS` (120000) · `SHINRAI_MEETING_MAX_SESSIONS` (64) · `SHINRAI_CAPTION_TICK_MS` (1200) ·
`SHINRAI_CAPTION_SEGMENT_IDLE_MS` (2500) · `SHINRAI_CAPTION_SEGMENT_MAX_MS` (15000) · `SHINRAI_CAPTION_OVERLAP_MS` (600) ·
`SHINRAI_RECORDER_MAX_MB` (1024) · `SHINRAI_RECORDER_MAX_OPEN` (6) · `SHINRAI_RECORDER_IDLE_MIN` (8) ·
`SHINRAI_RECORDER_ABANDON_MIN` (60) · `SHINRAI_MEET_IMPORT` (on; `0` = off) · `SHINRAI_MEET_IMPORT_DAYS` (7, max 60) ·
`SHINRAI_SYNC_ENABLED` (`1` for the automatic import) · `SHINRAI_BRAIN_URL` (unset = no Brain) ·
`SHINRAI_TRANSCRIPT_BRAIN_CATCHUP` (on) · `SHINRAI_RESUME_INTERRUPTED` (on) · `SHINRAI_MEETING_INTELLIGENCE` (off).

ASR sidecar: `SHINRAI_ASR_MODELS` (/models/asr) · `SHINRAI_ASR_DEVICE` (cpu) · `SHINRAI_ASR_COMPUTE` (int8) ·
`SHINRAI_ASR_MAX_CONCURRENCY` (1 on CPU, 4 on CUDA) · `SHINRAI_ASR_BEAM_SIZE` (5) · `SHINRAI_ASR_WINDOW_BEAM` (1) ·
VAD `SHINRAI_VAD_THRESHOLD` (0.5) / `_MIN_SPEECH_MS` (250) / `_MIN_SILENCE_MS` (700) / `_MAX_SPEECH_S` (30) ·
diarizer `SHINRAI_DIAR_THRESHOLD` (0.5) / `SHINRAI_DIAR_THREADS` (2). Fixed: 250 MB and 3 h per upload; recorder token
30 days; recorder piece 8 MB every 5 s; minutes model call 180 s.

## 6. Where the code is

Routes: `BE/src/routes/meetings.ts` (audio, captions, transcript, speakers, minutes, notes, Google Meet import),
`BE/src/routes/meetRecorder.ts` (extension). Libraries: `BE/src/lib/{asrTranscribe,meetingCaptions,meetingAudioSession,
meetingTranscript,meetingMinutes,meetingSpeaker,transcriptBrainIndex,meetRecorder,audioPlayback,interruptedJobs}.ts`,
`BE/src/lib/google/{meet,meetTranscripts}.ts`. Front end: `frontend/src/components/meetings/*`,
`frontend/src/app/(shell)/[product]/meetings/page.tsx`. Extension: `extension/meet-recorder`. ASR: `asr/shinrai_asr`.
