"""ULID encoding, and the ordering property the runtime actually relies on."""

from __future__ import annotations

import pytest

from spark.common.clock import FakeClock
from spark.common.ids import (
    decode_ulid_timestamp,
    encode_ulid,
    new_lease_id,
    new_request_id,
    new_session_id,
)

ZERO_ENTROPY = bytes(10)


def test_encoding_is_26_characters() -> None:
    assert len(encode_ulid(0, ZERO_ENTROPY)) == 26


def test_timestamp_survives_a_round_trip() -> None:
    timestamp_ms = 1_800_000_000_123
    assert decode_ulid_timestamp(encode_ulid(timestamp_ms, ZERO_ENTROPY)) == timestamp_ms


def test_later_ids_sort_after_earlier_ones() -> None:
    """The property that makes a log or queue dump readable in arrival order."""
    earlier = encode_ulid(1_800_000_000_000, bytes([255] * 10))
    later = encode_ulid(1_800_000_000_001, ZERO_ENTROPY)
    # Note the entropy: even with maximal randomness in the earlier id, the timestamp
    # prefix must dominate the comparison.
    assert earlier < later


def test_alphabet_excludes_ambiguous_characters() -> None:
    encoded = encode_ulid(1_800_000_000_123, bytes(range(10)))
    assert not (set(encoded) & set("ILOU"))


@pytest.mark.parametrize("timestamp", [-1, 1 << 48])
def test_timestamp_outside_48_bits_is_refused(timestamp: int) -> None:
    with pytest.raises(ValueError, match="ULID range"):
        encode_ulid(timestamp, ZERO_ENTROPY)


def test_wrong_entropy_width_is_refused() -> None:
    with pytest.raises(ValueError, match="random bytes"):
        encode_ulid(0, bytes(9))


def test_decoding_rejects_a_foreign_character() -> None:
    with pytest.raises(ValueError, match="Crockford"):
        decode_ulid_timestamp("I" * 26)


def test_decoding_rejects_wrong_length() -> None:
    with pytest.raises(ValueError, match="26-character"):
        decode_ulid_timestamp("ABC")


def test_minted_ids_carry_the_clocks_timestamp() -> None:
    clock = FakeClock(start_wall_ms=1_800_000_000_500)
    for minted in (new_request_id(clock), new_lease_id(clock), new_session_id(clock)):
        assert decode_ulid_timestamp(minted) == 1_800_000_000_500


def test_minted_ids_are_unique_at_the_same_instant() -> None:
    """Two requests in the same millisecond must not collide."""
    clock = FakeClock(start_wall_ms=1_800_000_000_000)
    minted = {new_request_id(clock) for _ in range(1_000)}
    assert len(minted) == 1_000
