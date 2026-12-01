import dataclasses

import cbor2
import pytest

from pylongfellow import Pylongfellow, mdoc

from .conftest import ISRG_RUST_AVAILABLE, LF_RUST_AVAILABLE


def _prove(longfellow, inputs):
    longfellow.load_circuit(inputs.circuit, inputs.version, inputs.num_attributes)
    return longfellow.prove(
        inputs.mdoc_bytes,
        inputs.issuer_pk,
        inputs.transcript,
        inputs.attrs,
        inputs.timestamp,
    )


def _attr(inputs, **changes):
    return dataclasses.replace(inputs, attrs=[dataclasses.replace(inputs.attrs[0], **changes)])


def test_prove_then_verify(google, mdoc_eu_av):
    inputs = mdoc_eu_av
    proof = _prove(google, inputs)
    assert proof
    # The proof we just made must verify against the same inputs, on the
    # instance that proved it.
    google.verify(
        inputs.issuer_pk,
        inputs.transcript,
        inputs.attrs,
        inputs.timestamp,
        proof,
        inputs.doctype,
        device_namespaces=b"\xa0",
    )


# prove() must reject every input it validates. (The transcript it only binds,
# so a tampered transcript would still prove — that's a verify-side failure,
# not here.)
@pytest.mark.parametrize(
    "mutate",
    [
        lambda inputs: dataclasses.replace(
            inputs, mdoc_bytes=inputs.mdoc_bytes[: len(inputs.mdoc_bytes) // 2]
        ),  # truncated
        lambda inputs: dataclasses.replace(
            inputs, issuer_pk=mdoc.PublicKey(inputs.issuer_pk.y, inputs.issuer_pk.x)
        ),
        lambda inputs: dataclasses.replace(inputs, timestamp=inputs.timestamp.replace(year=2020)),
        lambda inputs: _attr(inputs, id="definitely_not_present"),
        lambda inputs: _attr(inputs, cbor_value=cbor2.dumps(False)),
    ],
    ids=["mdoc", "pubkey", "timestamp", "id", "value"],
)
def test_prove_rejects(google, mdoc_eu_av, mutate):
    with pytest.raises(mdoc.ProverError):
        _prove(google, mutate(mdoc_eu_av))


@pytest.mark.parametrize("resize", [lambda a: a + a, lambda a: []], ids=["over", "under"])
def test_prove_rejects_attr_count_mismatch(google, mdoc_eu_av, resize):
    # 3 of the 4 count-mismatch quadrants SIGABRT in C (DenseFiller overfill /
    # Ligero subfield check); the guard keeps them out of C entirely.
    inputs = mdoc_eu_av
    with pytest.raises(ValueError, match="num_attributes"):
        _prove(google, dataclasses.replace(inputs, attrs=resize(inputs.attrs)))


# The vendored mdoc holds issue_date 2024-03-15; each backend is asked to prove 2024-03-16.
_MISMATCHED_ISSUE_DATE = b"\xd9\x03\xec\x6a" + b"2024-03-16"


def test_prove_rejects_mismatched_value_on_google_cpp(vendored_vector):
    v = vendored_vector
    longfellow = Pylongfellow(backend="google-cpp")
    longfellow.load_circuit(v.circuit, v.version, v.num_attributes)
    attrs = [dataclasses.replace(v.attrs[0], cbor_value=_MISMATCHED_ISSUE_DATE)]
    with pytest.raises(mdoc.ProverError):
        longfellow.prove(v.mdoc_bytes, v.issuer_pk, v.transcript, attrs, v.timestamp)


@pytest.mark.slow
@pytest.mark.skipif(not ISRG_RUST_AVAILABLE, reason="isrg-rust backend not built")
def test_prove_rejects_mismatched_value_on_isrg_rust(vendored_vector):
    v = vendored_vector
    longfellow = Pylongfellow(backend="isrg-rust")
    longfellow.load_circuit(v.circuit, v.version, v.num_attributes)
    attrs = [dataclasses.replace(v.attrs[0], cbor_value=_MISMATCHED_ISSUE_DATE)]
    with pytest.raises(ValueError, match="issue_date"):
        longfellow.prove(v.mdoc_bytes, v.issuer_pk, v.transcript, attrs, v.timestamp)


@pytest.mark.slow
@pytest.mark.skipif(not LF_RUST_AVAILABLE, reason="lf-rust backend not built")
def test_prove_rejects_mismatched_value_on_lf_rust(vendored_vector):
    v = vendored_vector
    longfellow = Pylongfellow(backend="lf-rust")
    longfellow.load_circuit(v.circuit, v.version, v.num_attributes)
    attrs = [dataclasses.replace(v.attrs[0], cbor_value=_MISMATCHED_ISSUE_DATE)]
    with pytest.raises(mdoc.ProverError):
        longfellow.prove(v.mdoc_bytes, v.issuer_pk, v.transcript, attrs, v.timestamp)
