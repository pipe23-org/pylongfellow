"""UniFFI bindings to abetterinternet/zk-cred-longfellow (ISRG) behind the Backend protocol."""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from datetime import UTC
from typing import TYPE_CHECKING, Any, cast

import cbor2

from ..mdoc._errors import ProverError, VerifierError
from . import BackendUnavailableError

if TYPE_CHECKING:
    from datetime import datetime

    from ..mdoc._types import PublicKey, RequestedAttribute

_VERSIONS = frozenset({6, 7})


def _zk() -> Any:
    try:
        from ._zk_cred import zk_cred_longfellow
    except ImportError as e:
        raise BackendUnavailableError(
            "the isrg-rust backend is not built; source builds omit it when configured "
            "with PYLONGFELLOW_BUILD_ISRG=OFF, and a dev checkout builds it with "
            "native/isrg-rust/build.py"
        ) from e
    return zk_cred_longfellow


def _decompress(compressed: bytes) -> bytes:
    import zstandard

    return zstandard.ZstdDecompressor().stream_reader(io.BytesIO(compressed)).read()


def _circuit_version(zk: Any, version: int) -> Any:
    return zk.CircuitVersion.V6 if version == 6 else zk.CircuitVersion.V7


def _fmt_timestamp(timestamp: datetime) -> str:
    """Render timestamp as `YYYY-MM-DDTHH:MM:SSZ`."""
    return timestamp.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _encode_public_key(public_key: PublicKey) -> bytes:
    """Encode a public key as a 65-byte uncompressed point.

    Args:
        public_key: The key to encode.

    Returns:
        The 65-byte uncompressed point: the 0x04 prefix followed by x and y.
    """
    return b"\x04" + public_key.x.to_bytes(32, "big") + public_key.y.to_bytes(32, "big")


def _single_namespace(claims: list[RequestedAttribute]) -> str:
    namespaces = {claim.namespace for claim in claims}
    if len(namespaces) != 1:
        raise ValueError("all claims must share one namespace")
    return namespaces.pop()


def _head(data: bytes, offset: int) -> tuple[int, int | None, int]:
    """The major type, argument (None when indefinite), and end offset of a CBOR head."""
    major, info = data[offset] >> 5, data[offset] & 0x1F
    offset += 1
    if info < 24:
        return major, info, offset
    if info < 28:
        size = 1 << (info - 24)
        if offset + size > len(data):
            raise ValueError("truncated CBOR head")
        return major, int.from_bytes(data[offset : offset + size], "big"), offset + size
    if info == 31 and major in (2, 3, 4, 5):
        return major, None, offset
    raise ValueError("malformed CBOR head")


def _item_end(data: bytes, offset: int) -> int:
    """Return the offset past the CBOR data item that starts at `offset`."""
    major, argument, offset = _head(data, offset)
    if argument is None:
        while data[offset] != 0xFF:
            offset = _item_end(data, offset)
        return offset + 1
    if major in (2, 3):
        if offset + argument > len(data):
            raise ValueError("truncated CBOR string")
        return offset + argument
    if major in (4, 5):
        for _ in range(argument * (major - 3)):
            offset = _item_end(data, offset)
        return offset
    if major == 6:
        return _item_end(data, offset)
    return offset


def _map_fields(encoded: bytes) -> dict[object, bytes]:
    """Map each key of an encoded CBOR map to the encoded bytes of its value, as they appear."""
    major, count, offset = _head(encoded, 0)
    if major != 5:
        raise ValueError("not a CBOR map")
    fields: dict[object, bytes] = {}
    pairs = 0
    while encoded[offset] != 0xFF if count is None else pairs < count:
        key_end = _item_end(encoded, offset)
        value_end = _item_end(encoded, key_end)
        fields[cbor2.loads(encoded[offset:key_end])] = encoded[key_end:value_end]
        offset = value_end
        pairs += 1
    return fields


def _element_values(mdoc: bytes, namespace: str) -> dict[object, bytes]:
    """Map each identifier in the namespace to its elementValue bytes; {} for an unparsed mdoc."""
    try:
        items = cbor2.loads(mdoc)["documents"][0]["issuerSigned"]["nameSpaces"][namespace]
        values: dict[object, bytes] = {}
        # A later item with the same identifier replaces an earlier one, as in
        # zk-cred-longfellow's attribute lookup.
        for item in items:
            fields = _map_fields(item.value)
            values[cbor2.loads(fields["elementIdentifier"])] = fields["elementValue"]
    except (
        AttributeError,
        LookupError,
        RecursionError,
        TypeError,
        ValueError,
        cbor2.CBORDecodeError,
    ):
        return {}
    return values


def _require_claimed_values(mdoc: bytes, namespace: str, claims: list[RequestedAttribute]) -> None:
    """Ensure each claim's cbor_value equals the encoded elementValue the mdoc holds for it."""
    values = _element_values(mdoc, namespace)
    for claim in claims:
        held = values.get(claim.id)
        if held is not None and held != claim.cbor_value:
            raise ValueError(
                f"cbor_value of claim ({namespace!r}, {claim.id!r}) differs from the "
                "elementValue the mdoc holds"
            )


@dataclass
class _LoadedCircuit:
    """The decompressed circuit, and the prover and verifier initialised from it on first use."""

    decompressed: bytes
    version: int
    num_attributes: int
    prover: Any = field(default=None)
    verifier: Any = field(default=None)


def _ensure_prover(loaded: _LoadedCircuit) -> tuple[Any, Any]:
    zk = _zk()
    if loaded.prover is None:
        loaded.prover = zk.initialize_prover(
            loaded.decompressed, _circuit_version(zk, loaded.version), loaded.num_attributes
        )
    return zk, loaded.prover


def _ensure_verifier(loaded: _LoadedCircuit) -> tuple[Any, Any]:
    zk = _zk()
    if loaded.verifier is None:
        loaded.verifier = zk.initialize_verifier(
            loaded.decompressed, _circuit_version(zk, loaded.version), loaded.num_attributes
        )
    return zk, loaded.verifier


class _IsrgRustBackend:
    """abetterinternet/zk-cred-longfellow (ISRG) via UniFFI; it cannot generate circuits."""

    name: str = "isrg-rust"

    def ensure_available(self) -> None:
        """Raise BackendUnavailableError unless the UniFFI extension is built."""
        _zk()

    def load_circuit(self, circuit: bytes, version: int, num_attributes: int) -> object:
        """Decompress a circuit and return it as circuit state.

        Args:
            circuit: zstd-compressed circuit bytes.
            version: Circuit version, 6 or 7.
            num_attributes: Number of attributes the circuit proves over, passed to
                the crate as given.

        Returns:
            The circuit state prove and verify take.

        Raises:
            ValueError: `version` is not 6 or 7.
        """
        if version not in _VERSIONS:
            raise ValueError(f"unsupported circuit version {version} (expected 6 or 7)")
        decompressed = _decompress(circuit)
        return _LoadedCircuit(decompressed, version, num_attributes)

    def prove(
        self,
        state: object,
        mdoc: bytes,
        issuer_public_key: PublicKey,
        transcript: bytes,
        claims: list[RequestedAttribute],
        timestamp: datetime,
    ) -> bytes:
        """Prove the claims hold over the mdoc, bound to the transcript.

        Args:
            state: Circuit state from `load_circuit`.
            mdoc: CBOR-encoded mdoc credential, passed through as the device response.
            issuer_public_key: The issuer's public key.
            transcript: Session transcript to bind the proof to.
            claims: Claims to prove; all must share one namespace. The crate takes no
                value, so each `cbor_value` is compared here, byte for byte, with the
                encoded elementValue the mdoc holds for the claim before the crate is
                called.
            timestamp: Timezone-aware verification time.

        Returns:
            Proof bytes.

        Raises:
            ValueError: `claims` do not share one namespace, or a claim's `cbor_value`
                differs from the encoded elementValue the mdoc holds for it.
            BackendUnavailableError: the isrg-rust backend is not built.
            ProverError: the prover rejected the inputs.
        """
        loaded = cast("_LoadedCircuit", state)
        namespace = _single_namespace(claims)
        _require_claimed_values(mdoc, namespace, claims)
        claim_ids = [claim.id for claim in claims]
        time = _fmt_timestamp(timestamp)
        zk, prover = _ensure_prover(loaded)
        try:
            return cast(bytes, zk.prove(prover, mdoc, namespace, claim_ids, transcript, time))
        except zk.MdocZkError as e:
            raise ProverError(message=str(e)) from e

    def verify(
        self,
        state: object,
        issuer_public_key: PublicKey,
        transcript: bytes,
        claims: list[RequestedAttribute],
        timestamp: datetime,
        proof: bytes,
        doctype: str,
        device_namespaces: bytes,
    ) -> None:
        """Verify a proof that the claims hold, against the transcript.

        Args:
            state: Circuit state from `load_circuit`.
            issuer_public_key: The issuer's public key.
            transcript: Session transcript the proof is bound to.
            claims: Claims to verify.
            timestamp: Timezone-aware verification time.
            proof: Proof bytes from `prove`.
            doctype: mdoc doctype the proof is scoped to.
            device_namespaces: Inner bytes of the tag-24 DeviceNameSpacesBytes; a
                verification input.

        Raises:
            BackendUnavailableError: the isrg-rust backend is not built.
            VerifierError: the proof does not hold.
        """
        time = _fmt_timestamp(timestamp)
        encoded_public_key = _encode_public_key(issuer_public_key)
        zk, verifier = _ensure_verifier(cast("_LoadedCircuit", state))
        attributes = [
            zk.Attribute(identifier=claim.id, value_cbor=claim.cbor_value) for claim in claims
        ]
        try:
            zk.verify(
                verifier,
                encoded_public_key,
                attributes,
                doctype,
                device_namespaces,
                transcript,
                time,
                proof,
            )
        except zk.MdocZkError as e:
            raise VerifierError(message=str(e)) from e


BACKEND = _IsrgRustBackend()
