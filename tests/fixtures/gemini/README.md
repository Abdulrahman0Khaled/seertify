# Gemini offline contract fixtures

`reconstructed-builder-request.json` was serialized by the installed `google-genai 2.31.0` using the adapter before this investigation and fictional browser input. It is **not** an original captured request. Its HTTP rejection is doubled from the saved message, not a newly received Google response.

`json-text-request-profile.json` is an application-specific projection of [Google's downloadable OpenAPI](https://ai.google.dev/static/api/interactions.openapi.json), retrieved 2026-10-21 (SHA-256 `e99222a8d099cfe89df9a1b6ffddb358bb83e922670e75ad36e464cb6b46e77f`). It selects string input, text JSON output and the fields this adapter uses, and adds strict application requirements. Model-specific thinking/output constraints come from the [3.8 Flash model card](https://ai.google.dev/gemini-api/docs/models/gemini-3.8-flash). It is not the complete Google specification or a server validator.

The actual OpenAPI permits deprecated `temperature` and an arbitrary dictionary variant of `ResponseFormat`. Therefore a passing SDK validation, or failure against our deliberately stricter wrapper profile, does not establish what caused the historical server error. The reconstructed wrapped request passes this profile.

Offline checks use real SDK serialization/deserialization with `httpx.Client.send` replaced and a socket guard. Dependencies are declared in `tests/requirements-gemini-contract.txt`, including jsonschema as a validation-only dependency. The verified environment used google-genai 2.31.0, httpx 0.28.1, pydantic 2.14.1 and jsonschema 4.10.3. Run:

```sh
.runtime/resume-venv/bin/python -m unittest tests.test_gemini_interactions_contract -v
node tests/browser_gemini_rejection.cjs
```

Neither command contacts Gemini. Do not enable the separate live-acceptance environment flags without new explicit authorization. The historical two-call allowance is exhausted.
