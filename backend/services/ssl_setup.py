"""
Configure trusted SSL certificates before any market-data HTTP calls.

Windows Store Python often lacks CA bundles. Use `truststore` (OS cert store)
with `certifi` fallback so Yahoo / Gemini HTTPS calls succeed.
"""

from __future__ import annotations

import os
import ssl


def configure_ssl() -> None:
    try:
        import truststore

        truststore.inject_into_ssl()
        return
    except ImportError:
        pass

    try:
        import certifi

        ca_bundle = certifi.where()
        os.environ.setdefault("SSL_CERT_FILE", ca_bundle)
        os.environ.setdefault("REQUESTS_CA_BUNDLE", ca_bundle)
        os.environ.setdefault("CURL_CA_BUNDLE", ca_bundle)

        def _verified_context() -> ssl.SSLContext:
            return ssl.create_default_context(cafile=ca_bundle)

        ssl._create_default_https_context = _verified_context  # type: ignore[attr-defined]
    except ImportError:
        pass


configure_ssl()
