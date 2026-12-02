"""Restricted text extraction for owner uploads and approved public pages."""
import http.client
import json
import re
import socket
import sys
import time
from html.parser import HTMLParser
from ipaddress import ip_address
from urllib.parse import urljoin, urlsplit

MAX_BYTES = 524288
MAX_TEXT = 18000


class TextHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.blocked = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "template", "svg", "noscript"}:
            self.blocked.append(tag)

    def handle_endtag(self, tag):
        if self.blocked and self.blocked[-1] == tag:
            self.blocked.pop()

    def handle_data(self, data):
        if not self.blocked:
            self.parts.append(data)


def public_address(value):
    address = ip_address(value)
    if getattr(address, "ipv4_mapped", None):
        address = address.ipv4_mapped
    return address.is_global and not (address.is_multicast or address.is_reserved or address.is_link_local)


def resolve(url, approved):
    parts = urlsplit(url)
    port = parts.port or (443 if parts.scheme == "https" else 80)
    address = f"{parts.scheme}://{parts.netloc}"
    if (parts.scheme not in {"http", "https"} or address not in approved or not parts.hostname
            or parts.username is not None or parts.password is not None or parts.fragment
            or port != (443 if parts.scheme == "https" else 80)
            or any(ord(ch) <= 32 or ch == chr(92) for ch in url)):
        raise ValueError("Use a URL on an approved public website.")
    ips = {row[4][0] for row in socket.getaddrinfo(parts.hostname, port, type=socket.SOCK_STREAM)}
    if not ips or not all(public_address(ip) for ip in ips):
        raise ValueError("The site does not resolve exclusively to public addresses.")
    return parts, port, min(ips)


def web_text(url, approved):
    deadline = time.monotonic() + 8
    for _ in range(4):
        parts, port, pinned = resolve(url, approved)
        cls = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
        conn = cls(parts.hostname, port, timeout=2)
        # Preserve the URL hostname for HTTP Host and TLS certificate verification.
        conn._create_connection = lambda _address, timeout, source_address, endpoint=(pinned, port): socket.create_connection(
            endpoint, timeout, source_address)
        try:
            path = parts.path or "/"
            if parts.query:
                path += "?" + parts.query
            conn.request("GET", path, headers={"Accept": "text/html", "Accept-Encoding": "identity"})
            response = conn.getresponse()
            if response.status in {301, 302, 303, 307, 308}:
                location = response.getheader("Location")
                if not location or time.monotonic() > deadline:
                    raise ValueError("Website redirect could not be followed.")
                url = urljoin(url, location)
                continue
            if (response.status != 200 or response.headers.get_content_type() != "text/html"
                    or response.getheader("Content-Encoding", "identity") != "identity"):
                raise ValueError("The website must return a public HTML page.")
            body = bytearray()
            while time.monotonic() < deadline:
                block = response.read1(16384)
                if not block:
                    break
                body.extend(block)
                if len(body) > MAX_BYTES:
                    raise ValueError("Website exceeds the import size limit.")
            else:
                raise ValueError("Website request timed out.")
            parser = TextHTML()
            parser.feed(body.decode(response.headers.get_content_charset() or "utf-8", errors="replace"))
            return " ".join(parser.parts)
        finally:
            conn.close()
    raise ValueError("Too many redirects.")


def pdf_text():
    from io import BytesIO

    from pypdf import PdfReader

    content = sys.stdin.buffer.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES or not content.startswith(b"%PDF-"):
        raise ValueError("Choose a valid PDF under 512 KiB.")
    pdf = PdfReader(BytesIO(content), strict=True)
    if pdf.is_encrypted or len(pdf.pages) > 20:
        raise ValueError("Use an unencrypted PDF of at most twenty pages.")
    pieces = []
    for page in pdf.pages:
        pieces.append((page.extract_text() or "")[:MAX_TEXT])
        if sum(map(len, pieces)) >= MAX_TEXT:
            break
    return " ".join(pieces)


def main():
    if sys.platform != "win32":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (256 * 1024 * 1024,) * 2)
        resource.setrlimit(resource.RLIMIT_CPU, (4, 5))
    if sys.argv[1] == "pdf":
        content = pdf_text()
    else:
        request = json.load(sys.stdin)
        content = web_text(request["url"], request["approved"])
    normalized = re.sub(r"\s+", " ", content).strip()[:MAX_TEXT]
    if not normalized:
        raise ValueError("No readable text found.")
    print(json.dumps(normalized))


if __name__ == "__main__":
    main()
