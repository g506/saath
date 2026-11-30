from fastapi.testclient import TestClient
from apps.api.main import app


def test_deck_and_pdf_are_public_but_care_records_require_login():
    with TestClient(app) as client:
        response = client.get('/deck')
        assert response.status_code == 200
        assert response.url.path == '/deck/'
        assert 'text/html' in response.headers['content-type']
        assert '<title>Saath — Pitch deck</title>' in response.text
        pdf = client.get('/deck/saath-pitch-deck.pdf')
        assert pdf.status_code == 200
        assert pdf.headers['content-type'] == 'application/pdf'
        assert pdf.content.startswith(b'%PDF-')
        assert client.get('/deck/missing.html').status_code == 404
        assert client.get('/api/context').status_code == 401
