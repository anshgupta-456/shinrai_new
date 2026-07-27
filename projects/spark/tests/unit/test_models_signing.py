"""Minisign verification, against signatures this suite actually produces.

The tests that matter are the negative ones, and they are written to fail for the right reason:
a tampered manifest flips one bit rather than becoming a different document, and a tampered
trusted comment leaves the file itself authentic. A verifier that only checked lengths, or that
skipped the global signature, passes every positive test in this file and none of those two.
"""

from __future__ import annotations

import base64

import pytest

from spark.common.errors import ConfigurationError
from spark.common.result import Err, Ok
from spark.models.signing import (
    AcceptUnsigned,
    MinisignVerifier,
    RefuseUnsigned,
    SigningFailure,
    parse_public_key,
    parse_signature,
)
from tests.fixtures import manifests
from tests.fixtures.signing import Signer

MESSAGE = manifests.valid_bytes()


def code(outcome: object) -> str:
    assert isinstance(outcome, Err)
    return str(outcome.error.code)


# -- the happy paths ----------------------------------------------------------------------


def test_a_signature_over_the_prehashed_form_verifies() -> None:
    """The ``ED`` form, which is what current minisign emits."""
    signer = Signer.generate()

    assert isinstance(signer.verifier().verify(MESSAGE, signer.sign(MESSAGE)), Ok)


def test_a_signature_over_the_raw_file_verifies() -> None:
    """The legacy ``Ed`` form. Accepted, and therefore exercised: an accepted format with no
    test is a branch nobody has run."""
    signer = Signer.generate()

    signature = signer.sign(MESSAGE, prehashed=False)

    assert isinstance(signer.verifier().verify(MESSAGE, signature), Ok)


def test_any_of_several_configured_keys_may_have_signed() -> None:
    """Rotation otherwise requires re-signing every artifact in the same window as swapping
    the key — and a rotation that has to be atomic is one that gets postponed until it is an
    incident."""
    old = Signer.generate(key_id=b"\x01" * 8)
    new = Signer.generate(key_id=b"\x02" * 8)
    verifier = MinisignVerifier((old.public_key(), new.public_key()))

    assert isinstance(verifier.verify(MESSAGE, old.sign(MESSAGE)), Ok)
    assert isinstance(verifier.verify(MESSAGE, new.sign(MESSAGE)), Ok)
    assert verifier.key_ids == ((b"\x01" * 8).hex(), (b"\x02" * 8).hex())


# -- the failures that matter --------------------------------------------------------------


def test_a_manifest_changed_by_one_byte_no_longer_verifies() -> None:
    """The whole point. A manifest's numbers govern how many bytes a foreign process is
    granted, so an edit after signing must not be loadable."""
    signer = Signer.generate()
    signature = signer.sign(MESSAGE)
    tampered = MESSAGE.replace(b"weight_bytes: 15032385536", b"weight_bytes: 15032385537")
    assert tampered != MESSAGE

    assert code(signer.verifier().verify(tampered, signature)) == SigningFailure.BAD_SIGNATURE


def test_a_forged_signature_from_another_key_is_refused() -> None:
    """Same key id, different private key: the attacker knows the format and the id, which
    are both public, and has everything except the secret."""
    real = Signer.generate()
    attacker = Signer.generate(key_id=real.key_id)

    outcome = real.verifier().verify(MESSAGE, attacker.sign(MESSAGE))

    assert code(outcome) == SigningFailure.BAD_SIGNATURE


def test_a_signature_from_an_unconfigured_key_is_refused() -> None:
    real = Signer.generate(key_id=b"\x01" * 8)
    stranger = Signer.generate(key_id=b"\x09" * 8)

    outcome = real.verifier().verify(MESSAGE, stranger.sign(MESSAGE))

    assert code(outcome) == SigningFailure.UNKNOWN_KEY


def test_a_rewritten_trusted_comment_is_refused_even_though_the_file_is_authentic() -> None:
    """The global signature is why the trusted comment is trustworthy.

    A verifier that skipped it would confirm the file and let anyone with write access to the
    signature rewrite the version and provenance that release tooling puts in that field.
    """
    signer = Signer.generate()

    outcome = signer.verifier().verify(MESSAGE, signer.sign(MESSAGE, corrupt_global=True))

    assert code(outcome) == SigningFailure.BAD_TRUSTED_COMMENT


def test_a_comment_lifted_from_another_artifacts_signature_does_not_transfer() -> None:
    """Splicing, which is the realistic attack on a signature file.

    Line 1 is this manifest's genuine signature; lines 3 and 4 are the trusted comment and
    global signature from a *different* artifact's ``.minisig``, signed by the same key. Every
    line is authentic. The pairing is not, because the global signature binds the comment to
    the signature it was made with — which is precisely what an implementation that verified
    the comment "because the key checks out" would miss.
    """
    signer = Signer.generate()
    genuine = signer.sign(MESSAGE, trusted_comment="release:1.0.0").splitlines()
    elsewhere = signer.sign(b"a different manifest", trusted_comment="release:9.9.9").splitlines()
    spliced = b"\n".join([genuine[0], genuine[1], elsewhere[2], elsewhere[3]]) + b"\n"

    assert code(signer.verifier().verify(MESSAGE, spliced)) == SigningFailure.BAD_TRUSTED_COMMENT


def test_a_corrupted_signature_body_is_refused() -> None:
    signer = Signer.generate()

    outcome = signer.verifier().verify(MESSAGE, signer.sign(MESSAGE, corrupt_signature=True))

    assert code(outcome) == SigningFailure.BAD_SIGNATURE


# -- malformed input ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param(b"", id="empty"),
        pytest.param(b"untrusted comment: x\n", id="one_line"),
        pytest.param(b"untrusted comment: x\nAAAA\ntrusted comment: y\nAAAA\n", id="too_short"),
        pytest.param(b"wrong prefix\nAAAA\ntrusted comment: y\nAAAA\n", id="no_untrusted"),
        pytest.param(b"untrusted comment: x\nAAAA\nnot trusted: y\nAAAA\n", id="no_trusted"),
        pytest.param(b"untrusted comment: x\n!!!!\ntrusted comment: y\nAAAA\n", id="not_base64"),
        pytest.param(b"\xff\xfe\x00", id="not_utf8"),
    ],
)
def test_a_malformed_signature_file_is_refused_without_raising(raw: bytes) -> None:
    """Returned, not raised. A signature file is attacker-controlled input, and a parse that
    can throw turns a malformed file into a 500 on the discovery path."""
    signer = Signer.generate()

    assert code(signer.verifier().verify(MESSAGE, raw)) == SigningFailure.MALFORMED_SIGNATURE


def test_a_signature_of_the_wrong_length_is_refused_as_malformed() -> None:
    """Length is checked before any curve operation, so a truncated file cannot reach the
    verifier with a short signature."""
    signer = Signer.generate()
    lines = signer.sign(MESSAGE).splitlines()
    short = base64.b64encode(b"ED" + signer.key_id + b"\x00" * 8).decode("ascii").encode("ascii")
    broken = b"\n".join([lines[0], short, lines[2], lines[3]]) + b"\n"

    assert code(signer.verifier().verify(MESSAGE, broken)) == SigningFailure.MALFORMED_SIGNATURE


def test_an_unsupported_algorithm_tag_is_named_as_such() -> None:
    """Distinguished from a bad signature because the operator's next step differs: this is a
    signing tool the runtime does not speak, not an artifact that has been altered."""
    signer = Signer.generate()
    lines = signer.sign(MESSAGE).splitlines()
    blob = base64.b64decode(lines[1])
    retagged = base64.b64encode(b"Zz" + blob[2:]).decode("ascii").encode("ascii")
    tampered = b"\n".join([lines[0], retagged, lines[2], lines[3]]) + b"\n"

    outcome = signer.verifier().verify(MESSAGE, tampered)

    assert code(outcome) == SigningFailure.UNSUPPORTED_ALGORITHM


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param("", id="empty"),
        pytest.param("untrusted comment: x\n", id="comment_only"),
        pytest.param("untrusted comment: x\nnot base64\n", id="not_base64"),
        pytest.param("untrusted comment: x\nAAAA\n", id="too_short"),
    ],
)
def test_a_malformed_public_key_is_reported_distinctly(raw: str) -> None:
    """The one failure whose cause is on our side of the boundary, which is why it has its own
    code: everything else here means "the artifact is not one we published"."""
    assert code(parse_public_key(raw)) == SigningFailure.MALFORMED_KEY


def test_a_public_key_with_a_signature_algorithm_tag_is_refused() -> None:
    """A public key is always tagged ``Ed``; the ``ED``/``Ed`` distinction lives in the
    signature. Anything else is a different algorithm entirely."""
    signer = Signer.generate()
    blob = base64.b64decode(signer.public_key_file().splitlines()[1])
    retagged = base64.b64encode(b"ED" + blob[2:]).decode("ascii")

    assert code(parse_public_key(retagged)) == SigningFailure.MALFORMED_KEY


def test_a_bare_base64_key_line_is_accepted() -> None:
    """Operators paste the key line as often as they copy the file."""
    signer = Signer.generate()
    line = signer.public_key_file().splitlines()[1]

    assert isinstance(parse_public_key(line), Ok)


def test_parsing_a_signature_reads_the_trusted_comment_verbatim() -> None:
    signer = Signer.generate()

    parsed = parse_signature(signer.sign(MESSAGE, trusted_comment="release:1.2.3"))

    assert isinstance(parsed, Ok)
    assert parsed.value.trusted_comment == "release:1.2.3"
    assert parsed.value.key_id == signer.key_id


# -- posture ------------------------------------------------------------------------------


def test_a_verifier_cannot_be_constructed_with_no_keys() -> None:
    """The no-keys case must not be "skip verification". That is the version of this code
    that ships an unsigned model to a client site: the check appears present, the tests pass,
    and the posture is decided by whether a config file happened to list a key."""
    with pytest.raises(ConfigurationError, match="RefuseUnsigned"):
        MinisignVerifier(())


def test_refuse_unsigned_refuses_a_genuine_signature_too() -> None:
    """It is a posture, not a verifier: with no keys configured, nothing is ours."""
    signer = Signer.generate()

    assert code(RefuseUnsigned().verify(MESSAGE, signer.sign(MESSAGE))) == (
        SigningFailure.UNKNOWN_KEY
    )


def test_accepting_unsigned_models_requires_saying_so() -> None:
    """Not ceremony: it makes every construction site grep-able, and it means a production
    wiring change that reaches for this has to state in code that it is disabling
    verification."""
    with pytest.raises(ConfigurationError):
        AcceptUnsigned(i_accept_unsigned_models=False)

    accepting = AcceptUnsigned(i_accept_unsigned_models=True)

    assert isinstance(accepting.verify(MESSAGE, b"not a signature at all"), Ok)
