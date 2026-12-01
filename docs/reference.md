# API Reference

## `pylongfellow`

::: pylongfellow.Pylongfellow
::: pylongfellow.LongfellowError

## `pylongfellow.mdoc`

### Data types

::: pylongfellow.mdoc.RequestedAttribute
::: pylongfellow.mdoc.PublicKey

### Errors

```
LongfellowError
└── mdoc.Error
    ├── ProverError      # .code: mdoc.ProverErrorCode or None
    ├── VerifierError    # .code: mdoc.VerifierErrorCode or None
    └── CircuitError     # .code: mdoc.CircuitGenerationErrorCode or None
```

::: pylongfellow.mdoc.Error
::: pylongfellow.mdoc.ProverError
::: pylongfellow.mdoc.VerifierError
::: pylongfellow.mdoc.CircuitError
::: pylongfellow.mdoc.ProverErrorCode
::: pylongfellow.mdoc.VerifierErrorCode
::: pylongfellow.mdoc.CircuitGenerationErrorCode

## `pylongfellow.backends`

A `Backend` implements one longfellow implementation. `Pylongfellow` takes a registry name
(`"google-cpp"`, `"isrg-rust"`, `"lf-rust"`) or a `Backend` instance.

::: pylongfellow.backends.Backend
    options:
      members: false
::: pylongfellow.backends.get_backend
::: pylongfellow.backends.BackendUnavailableError

### Backend scope

The backends differ in the following behaviour.

- **Circuit versions.** google-cpp accepts versions 5, 6, and 7 at the 1c06629 pin, each with
  attribute counts 1 to 4. lf-rust accepts the same versions and counts at the same pin.
  isrg-rust accepts versions 6 and 7.
- **Circuit generation.** `google_cpp.generate_circuit` generates the highest table version
  for an attribute count. lf-rust and isrg-rust generate no circuits.
- **Claims count.** google-cpp and lf-rust require `len(claims)` to equal the loaded circuit's
  attribute count on prove and verify. isrg-rust passes the claims through.
- **`device_namespaces`.** isrg-rust's verifier takes `device_namespaces` as a verification
  input. google-cpp and lf-rust fix DeviceNameSpacesBytes to the empty map and raise
  `ValueError` for any other value. `prove` on google-cpp and lf-rust raises `ProverError`
  for an mdoc whose device namespaces are not the empty map, with code
  `MDOC_PROVER_DEVICE_SIGNATURE_FAILURE` on google-cpp and `GeneralFailure` on lf-rust.
  isrg-rust proves such an mdoc.
- **Claimed value.** `prove` on google-cpp and lf-rust raises `ProverError` for a claim
  whose `cbor_value` differs from the value the mdoc holds. isrg-rust's prover takes no
  value. On isrg-rust, pylongfellow compares each `cbor_value` byte for byte with the encoded
  elementValue in the mdoc before the backend is called, and raises `ValueError` on a
  difference. A `cbor_value` that encodes the same value in different bytes raises.
- **`doctype`.** google-cpp rejects a `doctype` of 256 bytes or longer.
- **Error codes.** `ProverError.code` and `VerifierError.code` carry a code from the backend's
  own table on google-cpp and lf-rust and are None on isrg-rust.

## `pylongfellow.backends.google_cpp`

Binds the vendored google/longfellow-zk C++ library through cffi.

::: pylongfellow.backends.google_cpp.ZkSpec
::: pylongfellow.backends.google_cpp.circuit_id
::: pylongfellow.backends.google_cpp.find_zk_spec
::: pylongfellow.backends.google_cpp.zk_specs
::: pylongfellow.backends.google_cpp.generate_circuit

### Logging

**`PYLONGFELLOW_GOOGLE_CPP_LOG_LEVEL`** sets the stderr log level of google/longfellow-zk, read
once when the backend first loads in the process. Values (case-insensitive): `error`, `warning`,
`info`, `silent`. The default is `warning`, which hides upstream's per-call info output but
keeps genuine errors and warnings.

google/longfellow-zk logs to stderr, not through Python `logging`, and exposes no callback to
bridge. There is no Python API and no runtime reconfiguration. The isrg-rust backend emits no
log output.

## `pylongfellow.backends.isrg_rust`

Binds the vendored abetterinternet/zk-cred-longfellow Rust library through generated UniFFI
bindings.

## `pylongfellow.backends.lf_rust`

Binds the Rust implementation in the vendored longfellow-zk/longfellow-zk repository through
generated UniFFI bindings.

::: pylongfellow.backends.lf_rust.ProverErrorCode
::: pylongfellow.backends.lf_rust.VerifierErrorCode

## `pylongfellow.mdoc.testing`

### Functions

::: pylongfellow.mdoc.testing.create_presentation
::: pylongfellow.mdoc.testing.create_certificate
::: pylongfellow.mdoc.testing.sign_device_authentication
::: pylongfellow.mdoc.testing.verify_device_authentication

### Data types

::: pylongfellow.mdoc.testing.PresentationSpecimen
