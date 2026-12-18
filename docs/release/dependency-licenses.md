# Locked dependency licences

Evidence checked 2026-09-01. `uv.lock` is the authoritative cross-platform
name, version, index source, artifact URL, and hash inventory. It resolves 73
third-party packages plus this project. The table adds the licence expressions
from installed Core Metadata; the three platform-only rows use their PyPI Core
Metadata. It is an engineering notice audit, not a legal opinion.

| Licence | Exact locked packages |
| --- | --- |
| Apache-2.0 | CacheControl 0.14.4; cyclonedx-python-lib 11.12.0; license-expression 30.4.4; msgpack 1.2.1; opentelemetry-api 1.44.0; pip-api 0.0.34; pip-audit 2.10.1; py-serializable 2.1.0; python-multipart 0.0.32; requests 2.34.2; sortedcontainers 2.4.0; types-PyYAML 6.0.12.20260815 |
| Apache-2.0 OR BSD-2-Clause | packaging 26.3 |
| Apache-2.0 OR BSD-3-Clause | cryptography 50.0.0 |
| BSD-2-Clause | boolean.py 5.0; Pygments 2.21.0 |
| BSD-3-Clause | click 8.4.2; colorama 0.4.6 (Windows); httpcore2 2.12.0; httpx2 2.12.0; httpx2-jsfetch 1.0 (Emscripten); idna 3.19; pycparser 3.0; pypdf 6.16.2; sse-starlette 3.4.8; starlette 1.6.0; uvicorn 0.52.4 |
| MIT | annotated-types 0.8.0; anyio 4.14.2; attrs 26.1.0; build 1.5.0; charset-normalizer 3.5.1; filelock 3.32.3; h11 0.16.0; iniconfig 2.3.0; jsonschema 4.26.0; jsonschema-specifications 2025.9.1; librt 0.15.0; markdown-it-py 4.2.0; mcp 2.0.0; mcp-types 2.0.0; mdurl 0.1.2; mypy 1.20.2; mypy_extensions 1.1.0; packageurl-python 0.17.6; pdfminer.six 20260107; pip 26.2.1; pip-requirements-parser 32.0.1; platformdirs 4.11.3; pluggy 1.6.0; pydantic 2.13.4; pydantic_core 2.46.4; PyJWT 2.13.0; pyparsing 3.3.2; pyproject_hooks 1.2.0; pytest 9.1.1; PyYAML 6.0.3; referencing 0.37.0; rich 15.0.0; rpds-py 2026.6.3; ruff 0.16.4; setuptools 84.0.0; tomli 2.4.1; tomli_w 1.2.0; truststore 0.10.4; typing-inspection 0.4.4; urllib3 2.7.0 |
| MIT-0 | cffi 2.1.1 |
| MPL-2.0 | certifi 2026.7.22; pathspec 1.1.1 |
| PSF-2.0 | defusedxml 0.7.1; typing_extensions 4.16.0 |
| PSF and file-specific terms | pywin32 312 (Windows, with its own licence files authoritative) |

The required lock writer is uv 0.12.5 (`Apache-2.0 OR MIT`) and is enforced by
`tool.uv.required-version`. This inventory covers third-party dependencies; the
project itself is Apache-2.0.

No dependency is vendored in the source tree. The engine archive check verifies
that wheel and sdist archives likewise contain no dependency code. Dependencies
remain separate distributions carrying their own licence files; any future
vendoring or bundling requires updating the applicable notices.
