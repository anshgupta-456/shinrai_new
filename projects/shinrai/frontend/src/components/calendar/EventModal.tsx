"use client";

/**
 * EventModal — structured event creation through the moat: the form hands a
 * precise instruction to the calendar dock agent, which MINTS a
 * calendar_create draft → ApprovalCard. No direct calendar write exists.
 * Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社
 */
import { Modal } from "@/components/ui/Modal";
import { dockAsk } from "@/components/dock/AssistantDock";
import { useApp } from "@/lib/app-context";
import { useState } from "react";

interface EventModalProps {
    open: boolean;
    onClose: () => void;
}

function todayISO(): string {
    const d = new Date();
    d.setDate(d.getDate() + 1);
    return d.toISOString().slice(0, 10);
}

export function EventModal({ open, onClose }: EventModalProps) {
    const { messages } = useApp();
    const [title, setTitle] = useState("");
    const [date, setDate] = useState(todayISO);
    const [start, setStart] = useState("10:00");
    const [end, setEnd] = useState("11:00");
    const [location, setLocation] = useState("");
    const [notes, setNotes] = useState("");
    const [guests, setGuests] = useState("");
    const [attachMeet, setAttachMeet] = useState(true);

    const submit = (e: React.FormEvent<HTMLFormElement>) => {
        e.preventDefault();
        const fd = new FormData(e.currentTarget);
        const titleVal = String(fd.get("event-title") ?? "").trim();
        const dateVal = String(fd.get("event-date") ?? date);
        const startVal = String(fd.get("event-start") ?? start);
        const endVal = String(fd.get("event-end") ?? end);
        const locationVal = String(fd.get("event-location") ?? "").trim();
        const notesVal = String(fd.get("event-notes") ?? "").trim();
        const guestList = String(fd.get("event-guests") ?? "")
            .split(/[,;\s]+/)
            .map((g) => g.trim())
            .filter((g) => /^[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+$/.test(g));
        const extras = [
            locationVal ? `Location: ${locationVal}.` : "",
            notesVal ? `Description: ${notesVal}.` : "",
            guestList.length
                ? `Invite these guests (set attendees to exactly "${guestList.join(",")}"); they are emailed the invitation when I approve.`
                : "",
            attachMeet
                ? "Attach a Google Meet video conference (set attach_meet true)."
                : "Do not attach Google Meet (set attach_meet false).",
        ]
            .filter(Boolean)
            .join(" ");
        const prompt =
            `Create a calendar event using your calendar tool: title "${titleVal}", ` +
            `on ${dateVal} from ${startVal} to ${endVal} (local time). ${extras} ` +
            `Mint the draft for my approval.`;
        dockAsk("calendar", prompt);
        setTitle("");
        setLocation("");
        setNotes("");
        setGuests("");
        onClose();
    };

    return (
        <Modal
            open={open}
            title={messages.newEvent}
            subtitle={messages.composeMoatNote}
            onClose={onClose}
        >
            <form className="space-y-4" onSubmit={submit}>
                <label className="block text-sm">
                    <span className="mb-1.5 block font-medium">{messages.eventTitleLabel}</span>
                    <input
                        name="event-title"
                        required
                        autoFocus
                        className="shinrai-field"
                        value={title}
                        onChange={(e) => setTitle(e.target.value)}
                    />
                </label>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                    <label className="block text-sm">
                        <span className="mb-1.5 block font-medium">{messages.eventDate}</span>
                        <input
                            name="event-date"
                            type="date"
                            required
                            className="shinrai-field tabular"
                            value={date}
                            onChange={(e) => setDate(e.target.value)}
                        />
                    </label>
                    <label className="block text-sm">
                        <span className="mb-1.5 block font-medium">{messages.eventStart}</span>
                        <input
                            name="event-start"
                            type="time"
                            required
                            className="shinrai-field tabular"
                            value={start}
                            onChange={(e) => setStart(e.target.value)}
                        />
                    </label>
                    <label className="block text-sm">
                        <span className="mb-1.5 block font-medium">{messages.eventEnd}</span>
                        <input
                            name="event-end"
                            type="time"
                            required
                            className="shinrai-field tabular"
                            value={end}
                            onChange={(e) => setEnd(e.target.value)}
                        />
                    </label>
                </div>
                <label className="block text-sm">
                    <span className="mb-1.5 block font-medium">{messages.eventLocation}</span>
                    <input
                        name="event-location"
                        className="shinrai-field"
                        value={location}
                        onChange={(e) => setLocation(e.target.value)}
                    />
                </label>
                <label className="block text-sm">
                    <span className="mb-1.5 block font-medium">{messages.eventGuests}</span>
                    <input
                        name="event-guests"
                        type="text"
                        inputMode="email"
                        autoComplete="off"
                        placeholder="name@example.com, name2@example.com"
                        className="shinrai-field"
                        value={guests}
                        onChange={(e) => setGuests(e.target.value)}
                    />
                    <span className="mt-1 block text-xs text-slate-500">{messages.eventGuestsHint}</span>
                </label>
                <label className="block text-sm">
                    <span className="mb-1.5 block font-medium">{messages.eventNotes}</span>
                    <textarea
                        name="event-notes"
                        rows={3}
                        className="shinrai-field resize-y"
                        value={notes}
                        onChange={(e) => setNotes(e.target.value)}
                    />
                </label>
                <label className="flex items-center gap-2 text-sm">
                    <input
                        type="checkbox"
                        checked={attachMeet}
                        onChange={(e) => setAttachMeet(e.target.checked)}
                    />
                    <span>{messages.addGoogleMeet}</span>
                </label>
                <div className="flex justify-end gap-2 pt-1">
                    <button type="button" className="shinrai-btn shinrai-btn-ghost" onClick={onClose}>
                        {messages.cancel}
                    </button>
                    <button type="submit" className="shinrai-btn shinrai-btn-primary">
                        {messages.eventDraft}
                    </button>
                </div>
            </form>
        </Modal>
    );
}
