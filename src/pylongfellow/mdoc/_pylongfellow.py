"""The Pylongfellow prover and verifier."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..backends import Backend, get_backend

if TYPE_CHECKING:
    from datetime import datetime

    # Docstring cross-references resolve through this module's imports.
    from ..backends import BackendUnavailableError  # noqa: F401
    from ._errors import ProverError, VerifierError  # noqa: F401
    from ._types import PublicKey, RequestedAttribute


class Pylongfellow:
    r"""A Longfellow prover and verifier.

    Example:
        ```python
        longfellow = Pylongfellow(backend="google-cpp")
        longfellow.load_circuit(circuit, 7, 1)
        proof = longfellow.prove(mdoc, issuer_public_key, transcript, claims, timestamp)
        longfellow.verify(
            issuer_public_key,
            transcript,
            claims,
            timestamp,
            proof,
            doctype,
            device_namespaces=b"\xa0",
        )
        ```

    Attributes:
        backend: The selected [`Backend`][pylongfellow.backends.Backend].
    """

    backend: Backend

    def __init__(self, *, backend: str | Backend) -> None:
        """Initialize with the selected backend.

        Args:
            backend: Registry name (`google-cpp` or `isrg-rust`) or a Backend
                instance.

        Raises:
            ValueError: `backend` is not a registered backend name.
            BackendUnavailableError: the backend's native dependency is not
                installed or built.
        """
        self.backend = get_backend(backend) if isinstance(backend, str) else backend
        self.backend.ensure_available()
        self._circuit: object | None = None

    def _loaded_circuit(self) -> object:
        if self._circuit is None:
            raise RuntimeError("no circuit is loaded; call load_circuit first")
        return self._circuit

    def load_circuit(self, circuit: bytes, version: int, num_attributes: int) -> None:
        """Load the circuit this instance proves and verifies with.

        A second call replaces the loaded circuit.

        Args:
            circuit: Circuit bytes, as from
                [`generate_circuit`][pylongfellow.backends.google_cpp.generate_circuit]
                or from disk.
            version: Version of the ZK specification the circuit is declared to be.
            num_attributes: Number of attributes the circuit is declared to prove over.

        Raises:
            ValueError: No circuit has the declared version and attribute count
                (google-cpp); `version` is not 6 or 7 (isrg-rust).
        """
        self._circuit = self.backend.load_circuit(circuit, version, num_attributes)

    def prove(
        self,
        mdoc: bytes,
        issuer_public_key: PublicKey,
        transcript: bytes,
        claims: list[RequestedAttribute],
        timestamp: datetime,
    ) -> bytes:
        """Prove the claims hold over the mdoc, bound to the transcript.

        Args:
            mdoc: CBOR-encoded mdoc credential.
            issuer_public_key: The issuer's public key.
            transcript: Session transcript to bind the proof to.
            claims: Claims to prove; `len(claims)` must equal the loaded circuit's
                `num_attributes`.
            timestamp: Timezone-aware verification time.

        Returns:
            Proof bytes.

        Raises:
            RuntimeError: No circuit is loaded.
            ValueError: `timestamp` is naive; `len(claims)` does not match the
                loaded circuit's `num_attributes` (google-cpp); or `claims` do not
                share one namespace, or a claim's `cbor_value` differs from the
                encoded elementValue the mdoc holds for it (isrg-rust). On isrg-rust
                pylongfellow compares the bytes before the backend is called.
            ProverError: The prover rejected the inputs; on google-cpp and lf-rust
                this includes a claim whose `cbor_value` differs from the value the
                mdoc holds.
        """
        state = self._loaded_circuit()
        if timestamp.tzinfo is None:
            raise ValueError("timestamp must be timezone-aware")
        return self.backend.prove(state, mdoc, issuer_public_key, transcript, claims, timestamp)

    def verify(
        self,
        issuer_public_key: PublicKey,
        transcript: bytes,
        claims: list[RequestedAttribute],
        timestamp: datetime,
        proof: bytes,
        doctype: str,
        *,
        device_namespaces: bytes,
    ) -> None:
        """Verify a proof that the claims hold, against the transcript.

        Args:
            issuer_public_key: The issuer's public key.
            transcript: Session transcript the proof is bound to.
            claims: Claims to verify; `len(claims)` must equal the loaded circuit's
                `num_attributes`.
            timestamp: Timezone-aware verification time.
            proof: Proof bytes from [`prove`][pylongfellow.Pylongfellow.prove].
            doctype: mdoc doctype the proof is scoped to.
            device_namespaces: Inner bytes of the tag-24 DeviceNameSpacesBytes.

        Raises:
            RuntimeError: No circuit is loaded.
            ValueError: `timestamp` is naive; `len(claims)` does not match the
                loaded circuit's `num_attributes` or `doctype` is 256 bytes or longer
                (google-cpp); or `device_namespaces` is not the encoded empty map
                (google-cpp, lf-rust).
            VerifierError: The proof does not hold.
        """
        state = self._loaded_circuit()
        if timestamp.tzinfo is None:
            raise ValueError("timestamp must be timezone-aware")
        self.backend.verify(
            state,
            issuer_public_key,
            transcript,
            claims,
            timestamp,
            proof,
            doctype,
            device_namespaces,
        )
