"""HTTPS access for the internet lookups and the update search (stdlib only)."""

import ssl
import sys
import urllib.error
import urllib.request

from . import __version__

USER_AGENT = (f"K26K-ActivityWatch-Categorizer/{__version__} "
              "(+https://github.com/unikum-sol/K26K-ActivityWatch-Categorizer) python-urllib")
_opener = None


def _tls_context():
    """The built macOS / Linux programs bring their own OpenSSL, which looks for certificates in folders of the
    build machine. truststore (part of these programs) uses the certificates of the system instead."""
    if getattr(sys, "frozen", False) and sys.platform != "win32":
        try:
            import truststore
            return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        except ImportError:
            pass
    return ssl.create_default_context()


class _HttpsRedirects(urllib.request.HTTPRedirectHandler):
    """A redirect must stay on HTTPS (GitHub redirects release downloads to its file server)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith("https://"):
            raise urllib.error.URLError(f"redirected to an address without HTTPS: {newurl[:100]}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def urlopen(req, timeout):
    """urllib.request.urlopen with the settings above."""
    global _opener
    if _opener is None:
        _opener = urllib.request.build_opener(_HttpsRedirects, urllib.request.HTTPSHandler(context=_tls_context()))
    return _opener.open(req, timeout=timeout)
