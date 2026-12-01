import dataclasses
import sys
from datetime import UTC, datetime

import cbor2
import pytest

from pylongfellow import mdoc
from pylongfellow.backends import BackendUnavailableError, isrg_rust

from .conftest import ISRG_RUST_AVAILABLE

_AWARE = datetime(2024, 10, 1, 9, 0, 0, tzinfo=UTC)

skip_without_isrg_rust = pytest.mark.skipif(
    not ISRG_RUST_AVAILABLE, reason="isrg-rust backend not built"
)


_NAMESPACE = "org.iso.18013.5.1"

# Encodings an mdoc may hold for an elementValue; each must come back as the same bytes.
ELEMENT_VALUES = (
    b"\x78\x0aMustermann",
    b"\x6aMustermann",
    b"\x18\x01",
    b"\x19\x00\x01",
    b"\x20",
    b"\x42\x01\x02",
    b"\x5f\x41\x01\x41\x02\xff",
    b"\x82\x01\x02",
    b"\x9f\x01\x02\xff",
    b"\xa1\x61a\x01",
    b"\xbf\x61a\x01\xff",
    b"\xd9\x03\xec\x6a2024-03-15",
    b"\xf5",
    b"\xf9\x3e\x00",
    b"\xfb\x3f\xf8\x00\x00\x00\x00\x00\x00",
)

# elementValue encodings that are not one well-formed data item ending the IssuerSignedItem.
MALFORMED_ELEMENT_VALUES = (
    b"",
    b"\x1c",
    b"\xff",
    b"\x19\x00",
    b"\x5a\x00\x00\x00\x10",
    b"\x82\x01",
    b"\x9f\x01",
)


def _issuer_signed_item(identifier: str, element_value: bytes) -> bytes:
    return (
        b"\xa4"
        + cbor2.dumps("digestID")
        + cbor2.dumps(0)
        + cbor2.dumps("random")
        + cbor2.dumps(bytes(16))
        + cbor2.dumps("elementIdentifier")
        + cbor2.dumps(identifier)
        + cbor2.dumps("elementValue")
        + element_value
    )


def _device_response(*items: bytes) -> bytes:
    namespaces = {_NAMESPACE: [cbor2.CBORTag(24, item) for item in items]}
    return cbor2.dumps({"documents": [{"issuerSigned": {"nameSpaces": namespaces}}]})


def _dummy_state() -> object:
    return isrg_rust._LoadedCircuit(b"", 6, 1)


def _one_attr() -> list[mdoc.RequestedAttribute]:
    return [mdoc.RequestedAttribute("org.iso.18013.5.1", "issue_date", b"\x01")]


def test_load_rejects_bad_version(vendored_vector):
    with pytest.raises(ValueError, match="unsupported circuit version"):
        isrg_rust.BACKEND.load_circuit(vendored_vector.circuit, 5, 1)


def test_prove_rejects_mixed_namespaces():
    attrs = [
        mdoc.RequestedAttribute("ns.a", "x", b"\x01"),
        mdoc.RequestedAttribute("ns.b", "y", b"\x02"),
    ]
    with pytest.raises(ValueError, match="one namespace"):
        isrg_rust.BACKEND.prove(_dummy_state(), b"", mdoc.PublicKey(1, 2), b"", attrs, _AWARE)


@pytest.mark.parametrize("element_value", ELEMENT_VALUES, ids=lambda v: v.hex())
def test_element_values_are_the_issuer_signed_bytes(element_value):
    response = _device_response(_issuer_signed_item("family_name", element_value))
    assert isrg_rust._element_values(response, _NAMESPACE) == {"family_name": element_value}


def test_element_values_of_indefinite_length_item():
    item = (
        b"\xbf"
        + cbor2.dumps("elementIdentifier")
        + cbor2.dumps("family_name")
        + cbor2.dumps("elementValue")
        + b"\x78\x0aMustermann"
        + b"\xff"
    )
    response = _device_response(item)
    assert isrg_rust._element_values(response, _NAMESPACE) == {"family_name": b"\x78\x0aMustermann"}


def test_element_values_keep_the_last_item_with_an_identifier():
    response = _device_response(
        _issuer_signed_item("family_name", cbor2.dumps("Musterfrau")),
        _issuer_signed_item("family_name", cbor2.dumps("Mustermann")),
    )
    assert isrg_rust._element_values(response, _NAMESPACE) == {
        "family_name": cbor2.dumps("Mustermann")
    }


@pytest.mark.parametrize("element_value", MALFORMED_ELEMENT_VALUES, ids=lambda v: v.hex())
def test_element_values_of_malformed_item_are_empty(element_value):
    response = _device_response(_issuer_signed_item("family_name", element_value))
    assert isrg_rust._element_values(response, _NAMESPACE) == {}


def test_element_values_of_item_that_is_not_a_map_are_empty():
    response = _device_response(cbor2.dumps(["family_name", "Mustermann"]))
    assert isrg_rust._element_values(response, _NAMESPACE) == {}


def test_element_values_of_absent_namespace_are_empty():
    response = _device_response(_issuer_signed_item("family_name", cbor2.dumps("Mustermann")))
    assert isrg_rust._element_values(response, "org.example") == {}


def test_element_values_of_undecodable_mdoc_are_empty():
    assert isrg_rust._element_values(b"\x1c", _NAMESPACE) == {}


def test_prove_rejects_claimed_value_that_differs():
    response = _device_response(_issuer_signed_item("family_name", cbor2.dumps("Mustermann")))
    attrs = [mdoc.RequestedAttribute(_NAMESPACE, "family_name", cbor2.dumps("Musterfrau"))]
    with pytest.raises(ValueError, match="family_name"):
        isrg_rust.BACKEND.prove(_dummy_state(), response, mdoc.PublicKey(1, 2), b"", attrs, _AWARE)


def test_prove_rejects_claimed_value_in_another_encoding():
    # cbor2 encodes the text with a one-byte head; the mdoc holds it with a two-byte head.
    response = _device_response(_issuer_signed_item("family_name", b"\x78\x0aMustermann"))
    attrs = [mdoc.RequestedAttribute(_NAMESPACE, "family_name", cbor2.dumps("Mustermann"))]
    with pytest.raises(ValueError, match="family_name"):
        isrg_rust.BACKEND.prove(_dummy_state(), response, mdoc.PublicKey(1, 2), b"", attrs, _AWARE)


def test_prove_rejection_message_holds_neither_value():
    held = cbor2.dumps("Mustermann")
    claimed = cbor2.dumps("Musterfrau")
    response = _device_response(_issuer_signed_item("family_name", held))
    attrs = [mdoc.RequestedAttribute(_NAMESPACE, "family_name", claimed)]
    with pytest.raises(ValueError, match="family_name") as excinfo:
        isrg_rust.BACKEND.prove(_dummy_state(), response, mdoc.PublicKey(1, 2), b"", attrs, _AWARE)
    message = str(excinfo.value)
    for value in (held, claimed):
        assert cbor2.loads(value) not in message
        assert repr(value) not in message
        assert value.hex() not in message
        assert value.hex().upper() not in message


def test_prove_passes_claimed_value_in_the_mdoc_encoding_to_the_backend(monkeypatch):
    monkeypatch.setitem(sys.modules, "pylongfellow.backends._zk_cred", None)
    response = _device_response(_issuer_signed_item("family_name", b"\x78\x0aMustermann"))
    attrs = [mdoc.RequestedAttribute(_NAMESPACE, "family_name", b"\x78\x0aMustermann")]
    with pytest.raises(BackendUnavailableError):
        isrg_rust.BACKEND.prove(_dummy_state(), response, mdoc.PublicKey(1, 2), b"", attrs, _AWARE)


def test_prove_passes_claim_absent_from_the_mdoc_to_the_backend(monkeypatch):
    monkeypatch.setitem(sys.modules, "pylongfellow.backends._zk_cred", None)
    response = _device_response(_issuer_signed_item("family_name", cbor2.dumps("Mustermann")))
    attrs = [mdoc.RequestedAttribute(_NAMESPACE, "given_name", cbor2.dumps("Erika"))]
    with pytest.raises(BackendUnavailableError):
        isrg_rust.BACKEND.prove(_dummy_state(), response, mdoc.PublicKey(1, 2), b"", attrs, _AWARE)


def test_encode_public_key(vendored_vector):
    encoded = isrg_rust._encode_public_key(vendored_vector.issuer_pk)
    assert encoded == vendored_vector.issuer_pk_sec1
    assert len(encoded) == 65
    assert encoded[0] == 0x04


def test_circuit_version_maps_both():
    class _Versions:
        V6 = object()
        V7 = object()

    class _Zk:
        CircuitVersion = _Versions

    assert isrg_rust._circuit_version(_Zk, 6) is _Versions.V6
    assert isrg_rust._circuit_version(_Zk, 7) is _Versions.V7


def test_prove_reports_unavailable_backend(monkeypatch):
    monkeypatch.setitem(sys.modules, "pylongfellow.backends._zk_cred", None)
    with pytest.raises(BackendUnavailableError, match="isrg-rust/build"):
        isrg_rust.BACKEND.prove(_dummy_state(), b"", mdoc.PublicKey(1, 2), b"", _one_attr(), _AWARE)


def test_verify_reports_unavailable_backend(monkeypatch):
    monkeypatch.setitem(sys.modules, "pylongfellow.backends._zk_cred", None)
    with pytest.raises(BackendUnavailableError, match="isrg-rust/build"):
        isrg_rust.BACKEND.verify(
            _dummy_state(), mdoc.PublicKey(1, 2), b"", _one_attr(), _AWARE, b"", "doc", b"\xa0"
        )


@pytest.mark.slow
@skip_without_isrg_rust
def test_round_trip_verifies(isrg, isrg_proof, vendored_vector):
    v = vendored_vector
    assert isrg_proof
    isrg.verify(
        v.issuer_pk,
        v.transcript,
        v.attrs,
        v.timestamp,
        isrg_proof,
        v.doctype,
        device_namespaces=v.device_namespaces,
    )


@pytest.mark.slow
@skip_without_isrg_rust
def test_verify_rejects_tampered_proof(isrg, isrg_proof, vendored_vector):
    v = vendored_vector
    tampered = bytearray(isrg_proof)
    tampered[100] ^= 0xFF
    with pytest.raises(mdoc.VerifierError) as excinfo:
        isrg.verify(
            v.issuer_pk,
            v.transcript,
            v.attrs,
            v.timestamp,
            bytes(tampered),
            v.doctype,
            device_namespaces=v.device_namespaces,
        )
    assert excinfo.value.code is None
    assert str(excinfo.value) == str(excinfo.value.__cause__)


@pytest.mark.slow
@skip_without_isrg_rust
def test_verify_rejects_non_empty_device_namespaces(isrg, isrg_proof, vendored_vector):
    v = vendored_vector
    device_namespaces = cbor2.dumps({"org.iso.18013.5.1": {"age_over_18": True}})
    with pytest.raises(mdoc.VerifierError):
        isrg.verify(
            v.issuer_pk,
            v.transcript,
            v.attrs,
            v.timestamp,
            isrg_proof,
            v.doctype,
            device_namespaces=device_namespaces,
        )


@pytest.mark.slow
@skip_without_isrg_rust
def test_prove_rejects_unknown_claim(isrg, vendored_vector):
    v = vendored_vector
    attrs = [dataclasses.replace(v.attrs[0], id="definitely_not_present")]
    with pytest.raises(mdoc.ProverError) as excinfo:
        isrg.prove(v.mdoc_bytes, v.issuer_pk, v.transcript, attrs, v.timestamp)
    assert excinfo.value.code is None
    assert str(excinfo.value) == str(excinfo.value.__cause__)


@pytest.mark.slow
@skip_without_isrg_rust
def test_prove_rejects_issue_date_in_another_encoding(isrg, vendored_vector):
    v = vendored_vector
    # The mdoc holds the full-date text with a one-byte head; this claim uses a two-byte head.
    attrs = [dataclasses.replace(v.attrs[0], cbor_value=b"\xd9\x03\xec\x78\x0a2024-03-15")]
    with pytest.raises(ValueError, match="issue_date"):
        isrg.prove(v.mdoc_bytes, v.issuer_pk, v.transcript, attrs, v.timestamp)
