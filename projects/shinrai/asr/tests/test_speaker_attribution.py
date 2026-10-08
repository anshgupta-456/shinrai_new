"""Speaker attribution after diarization — no models needed.
Producer: SHRISTYVERSE G.K (JAPAN) / スリスティバース合同会社

Whisper segments by sentence and pause, not by speaker, so one segment can hold the end
of one turn and the start of the next. Measured 2026-10-06 on a two-voice clip (David,
then Zira, then David, 1.1 s apart): Whisper returned "Monday. Great. The decision is to
renew…" as ONE segment, so Zira's last word went to David. With word timestamps each word
takes its own speaker and the segment is cut where the speaker changes.

The diarizer's cluster ids are not a numbering either: the same clip came back as speakers
S1 and S3, which a meeting transcript shows as a third person who never spoke.
"""
from shinrai_asr import server

# The 2026-10-06 clip's diarization, as the diarizer labelled it (cluster ids 0 and 2).
TURNS = [(0.0, 11.4, "S1"), (13.2, 20.6, "S3"), (21.7, 31.0, "S1")]


def seg(start: float, end: float, text: str) -> dict:
    return {"start": start, "end": end, "text": text, "speaker": "S1"}


def words(*items: tuple[float, float, str]) -> list[dict]:
    return [{"start": a, "end": b, "word": w} for a, b, w in items]


SEGMENTS = [
    seg(5.88, 11.28, "The renewal date is 15 November."),
    seg(13.3, 20.02, "Sato will send it to legal on"),
    seg(20.02, 29.22, "Monday. Great. The decision is to renew."),
]
WORDS = [
    words((5.88, 7.0, " The"), (7.0, 8.4, " renewal"), (8.4, 9.6, " date"), (9.6, 11.28, " is 15 November.")),
    words((13.3, 14.0, " Sato"), (14.0, 15.0, " will"), (15.0, 17.0, " send it"), (17.0, 19.6, " to legal"), (19.6, 20.02, " on")),
    words((20.02, 20.5, " Monday."), (21.8, 22.3, " Great."), (22.4, 23.0, " The"), (23.0, 29.22, " decision is to renew.")),
]


def attributed():
    return server._attribute_speakers(SEGMENTS, WORDS, TURNS)


def test_a_segment_spanning_a_turn_change_is_cut_where_the_speaker_changes():
    out, _ = attributed()
    assert [(s["speaker"], s["text"]) for s in out] == [
        ("S1", "The renewal date is 15 November."),
        ("S2", "Sato will send it to legal on"),
        ("S2", "Monday."),
        ("S1", "Great. The decision is to renew."),
    ]


def test_a_cut_falls_on_word_times_and_the_outer_edges_stay_whispers():
    # Whisper's segment edges (19.95, 29.4) need not match its first and last word times
    out, _ = server._attribute_speakers(
        [seg(19.95, 29.4, "Monday. Great. The decision is to renew.")],
        [words((20.02, 20.5, " Monday."), (21.8, 22.3, " Great."), (22.4, 29.22, " The decision is to renew."))],
        TURNS,
    )
    assert [(s["start"], s["end"]) for s in out] == [(19.95, 20.5), (21.8, 29.4)]


def test_speakers_are_numbered_in_order_of_appearance_with_no_gaps():
    out, speakers = attributed()
    assert speakers == ["S1", "S2"]
    assert {s["speaker"] for s in out} == {"S1", "S2"}


def test_whoever_speaks_first_is_s1_whatever_the_diarizer_called_them():
    out, speakers = server._attribute_speakers(SEGMENTS[1:], WORDS[1:], TURNS)
    assert speakers == ["S1", "S2"]
    assert out[0]["speaker"] == "S1"  # Zira speaks first here
    assert out[-1]["speaker"] == "S2"


def test_a_word_in_the_pause_between_turns_takes_the_nearest_turn():
    out, _ = server._attribute_speakers([seg(20.7, 21.0, "Right.")], [words((20.7, 21.0, " Right."))], TURNS)
    # 0.1 s after Zira's turn ends, 0.7 s before David's starts
    assert out[0]["text"] == "Right."
    raw = server._attribute_speakers([seg(13.3, 21.0, "Yes. Right.")], [words((13.3, 14.0, " Yes."), (20.7, 21.0, " Right."))], TURNS)[0]
    assert [s["speaker"] for s in raw] == ["S1"], "both words belong to the same (nearest) turn"


def test_without_word_timestamps_a_segment_takes_the_turn_it_overlaps_most():
    out, speakers = server._attribute_speakers(SEGMENTS, [[], [], []], TURNS)
    assert [s["speaker"] for s in out] == ["S1", "S2", "S1"]
    assert [s["text"] for s in out] == [s["text"] for s in SEGMENTS], "nothing is cut without word times"
    assert speakers == ["S1", "S2"]


def test_word_lists_never_reach_the_response():
    out, _ = attributed()
    assert all(set(s) == {"start", "end", "text", "speaker"} for s in out)


def test_no_turns_leaves_one_speaker():
    out, speakers = server._attribute_speakers(SEGMENTS, WORDS, [])
    assert speakers == ["S1"]
    assert [s["text"] for s in out] == [s["text"] for s in SEGMENTS]
