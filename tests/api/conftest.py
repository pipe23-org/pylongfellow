import base64
import importlib.util
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pytest

from pylongfellow import Pylongfellow, mdoc

_DATA = Path(__file__).parent / "data"
# upstream vectors. this will go away when test data moves to longfellow-vectors.
_VECTORS = Path(__file__).parents[2] / "vendor" / "zk-cred-longfellow" / "test-vectors" / "mdoc_zk"


def _isrg_rust_available() -> bool:
    try:
        return (
            importlib.util.find_spec("pylongfellow.backends._zk_cred.zk_cred_longfellow")
            is not None
        )
    except ModuleNotFoundError:
        return False


ISRG_RUST_AVAILABLE = _isrg_rust_available()


def _lf_rust_available() -> bool:
    try:
        return (
            importlib.util.find_spec("pylongfellow.backends._lf_rust.longfellow_zk_uniffi")
            is not None
        )
    except ModuleNotFoundError:
        return False


LF_RUST_AVAILABLE = _lf_rust_available()


@dataclass(frozen=True)
class VerifyInputs:
    circuit: bytes
    issuer_pk: mdoc.PublicKey
    transcript: bytes
    attrs: list[mdoc.RequestedAttribute]
    timestamp: datetime
    proof: bytes
    doctype: str
    version: int
    num_attributes: int


@dataclass(frozen=True)
class ProveInputs:
    circuit: bytes
    mdoc_bytes: bytes
    issuer_pk: mdoc.PublicKey
    transcript: bytes
    attrs: list[mdoc.RequestedAttribute]
    timestamp: datetime
    doctype: str
    version: int
    num_attributes: int


def _attrs(fixture) -> list[mdoc.RequestedAttribute]:
    return [
        mdoc.RequestedAttribute(
            attr["namespace"], attr["id"], bytes.fromhex(attr["cbor_value_hex"])
        )
        for attr in fixture["attrs"]
    ]


def _load_verify(name: str, version: int, num_attributes: int) -> VerifyInputs:
    fixture = json.loads((_DATA / f"{name}.json").read_text())
    return VerifyInputs(
        circuit=(_DATA / "circuits" / fixture["circuit_hash"]).read_bytes(),
        issuer_pk=mdoc.PublicKey(int(fixture["issuer_pk_x"], 16), int(fixture["issuer_pk_y"], 16)),
        transcript=base64.b64decode(fixture["transcript_b64"]),
        attrs=_attrs(fixture),
        timestamp=datetime.fromisoformat(fixture["timestamp"]),
        proof=base64.b64decode(fixture["proof_b64"]),
        doctype=fixture["doctype"],
        version=version,
        num_attributes=num_attributes,
    )


def _load_prove(name: str, version: int, num_attributes: int) -> ProveInputs:
    fixture = json.loads((_DATA / f"{name}.json").read_text())
    return ProveInputs(
        circuit=(_DATA / "circuits" / fixture["circuit_hash"]).read_bytes(),
        mdoc_bytes=bytes.fromhex(fixture["mdoc_hex"]),
        issuer_pk=mdoc.PublicKey(int(fixture["issuer_pk_x"], 16), int(fixture["issuer_pk_y"], 16)),
        transcript=bytes.fromhex(fixture["transcript_hex"]),
        attrs=_attrs(fixture),
        timestamp=datetime.fromisoformat(fixture["timestamp"]),
        doctype=fixture["doctype"],
        version=version,
        num_attributes=num_attributes,
    )


@pytest.fixture
def proof_age_over_18() -> VerifyInputs:
    return _load_verify("proof_age_over_18", 6, 1)


@pytest.fixture
def mdoc_eu_av() -> ProveInputs:
    return _load_prove("mdoc_eu_av", 7, 1)


_CIRCUIT_V6_1 = "6_1_137e5a75ce72735a37c8a72da1a8a0a5df8d13365c2ae3d2c2bd6a0e7197c7c6"
_ISSUER_PK_SEC1 = bytes.fromhex(
    "04DC1C1F55CFF4CD5C76CF4169278F7217667F86EE81D8669B63F2E19BC12A0C"
    "9F12355DD0385FED3BC33BEDC9781B9AAD47B33E4C24704B8D14288B1B3CB45C28"
)
_NAMESPACE = "org.iso.18013.5.1"
_DOCTYPE = "org.iso.18013.5.1.mDL"
_DEVICE_NAMESPACES = b"\xa0"
_ISSUE_DATE_CBOR = b"\xd9\x03\xec\x6a" + b"2024-03-15"


@dataclass(frozen=True)
class VendoredVector:
    circuit: bytes
    version: int
    num_attributes: int
    mdoc_bytes: bytes
    transcript: bytes
    attrs: list[mdoc.RequestedAttribute]
    timestamp: datetime
    issuer_pk: mdoc.PublicKey
    issuer_pk_sec1: bytes
    doctype: str
    device_namespaces: bytes
    google_interop_proof: bytes


@pytest.fixture(scope="session")
def vendored_vector() -> VendoredVector:
    # The issuer key, namespace, doctype, attribute value, and device-namespaces bytes are
    # not in the JSON. They are the values the crate's own mdoc_zk interop tests pass for
    # this vector.
    payload = json.loads((_VECTORS / "v6_v7_1attr_issue_date.json").read_text())
    return VendoredVector(
        circuit=(_VECTORS / _CIRCUIT_V6_1).read_bytes(),
        version=6,
        num_attributes=1,
        mdoc_bytes=bytes.fromhex(payload["mdoc"]),
        transcript=bytes.fromhex(payload["transcript"]),
        attrs=[mdoc.RequestedAttribute(_NAMESPACE, "issue_date", _ISSUE_DATE_CBOR)],
        timestamp=datetime.fromisoformat(payload["now"]),
        issuer_pk=mdoc.PublicKey(
            int.from_bytes(_ISSUER_PK_SEC1[1:33], "big"),
            int.from_bytes(_ISSUER_PK_SEC1[33:65], "big"),
        ),
        issuer_pk_sec1=_ISSUER_PK_SEC1,
        doctype=_DOCTYPE,
        device_namespaces=_DEVICE_NAMESPACES,
        google_interop_proof=(_VECTORS / "v6_1attr_issue_date.proof").read_bytes(),
    )


@pytest.fixture
def google() -> Pylongfellow:
    return Pylongfellow(backend="google-cpp")


@pytest.fixture(scope="session")
def isrg(vendored_vector: VendoredVector) -> Pylongfellow:
    longfellow = Pylongfellow(backend="isrg-rust")
    longfellow.load_circuit(
        vendored_vector.circuit, vendored_vector.version, vendored_vector.num_attributes
    )
    return longfellow


@pytest.fixture(scope="session")
def isrg_proof(isrg: Pylongfellow, vendored_vector: VendoredVector) -> bytes:
    v = vendored_vector
    return isrg.prove(v.mdoc_bytes, v.issuer_pk, v.transcript, v.attrs, v.timestamp)
