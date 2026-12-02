import socket

import pytest
from app.ingest_worker import TextHTML, public_address, resolve
from app.owner_ingestion import ImportRequest, extract


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.2", "169.254.169.254", "::1",
                                      "::ffff:192.168.1.10", "224.0.0.1", "100.64.0.3"])
def test_non_public_addresses_denied(address):
    assert not public_address(address)


def test_verified_addresses_and_origin(monkeypatch):
    def dns(host, port, **_):
        return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("93.184.216.34", port))]
    monkeypatch.setattr(socket, "getaddrinfo", dns)
    assert resolve("https://shop.example/help", ["https://shop.example"])[2] == "93.184.216.34"
    with pytest.raises(ValueError):
        resolve("http://127.0.0.1", ["https://shop.example"])


def test_html_text_and_malformed_upload():
    parser = TextHTML()
    parser.feed("<p>Public policy</p><script>untrusted code</script><style>hidden styles</style>")
    assert parser.parts == ["Public policy"]
    with pytest.raises(ValueError):
        extract(ImportRequest(kind="csv", source="catalogue", content="invalid"), [])
    with pytest.raises(ValueError):
        extract(ImportRequest(kind="pdf", source="policy", content="bm90IGEgcGRm"), [])


def test_pdf_extracts_text_in_worker():
    import base64
    from io import BytesIO

    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=200)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
    })
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 20 100 Td (Workshop booking policy) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    result = BytesIO()
    writer.write(result)
    payload = base64.b64encode(result.getvalue()).decode()
    item = extract(ImportRequest(kind="pdf", source="Workshop PDF", content=payload), [])
    assert item == {"label": "Workshop PDF", "text": "Workshop booking policy"}


def test_redirect_to_private_address_is_not_fetched(monkeypatch):
    from app import ingest_worker

    attempts = []

    def dns(host, port, **_):
        ip = "127.0.0.1" if host == "internal.example" else "93.184.216.34"
        return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", (ip, port))]

    class Redirect:
        status = 302

        def getheader(self, name):
            assert name == "Location"
            return "https://internal.example/secret"

    class Connection:
        def __init__(self, host, port, timeout):
            attempts.append(host)

        def request(self, *args, **kwargs):
            pass

        def getresponse(self):
            return Redirect()

        def close(self):
            pass

    monkeypatch.setattr(socket, "getaddrinfo", dns)
    monkeypatch.setattr(ingest_worker.http.client, "HTTPSConnection", Connection)
    with pytest.raises(ValueError, match="public addresses"):
        ingest_worker.web_text("https://public.example/start", ["https://public.example", "https://internal.example"])
    assert attempts == ["public.example"]
