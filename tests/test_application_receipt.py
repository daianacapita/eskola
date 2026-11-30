import io
import secrets
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from app import create_app
from app.db import get_db


class ApplicationReceiptTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.app = create_app({
            'TESTING': True, 'SECRET_KEY': secrets.token_hex(32),
            'DATABASE': str(Path(self.temp.name) / 'test.sqlite'),
        })
        with self.app.app_context():
            get_db().executescript(Path(self.app.root_path, 'schema.sql').read_text(encoding='utf-8'))
        self.client = self.app.test_client()
        self.uploads = patch('app.auth.save_uploaded_file', side_effect=self.save_upload)
        self.uploads.start()
        self.addCleanup(self.uploads.stop)

    def save_upload(self, upload, application_id, kind):
        path = Path(self.temp.name) / f'{application_id}_{kind}.pdf'
        upload.save(path)
        return str(path)

    def submit(self, **overrides):
        data = {
            'nome': 'João da Conceição Živković', 'data_nascimento': '2010-04-12',
            'email': 'candidate@example.test', 'numero_bilhete': '123456789AB001',
            'genero': 'M', 'curso_preferido_id': '1', 'ano_preferido': '10',
            'username': 'candidate', 'password': 'test-only-password',
            'documento_anterior': (io.BytesIO(b'%PDF-1.4\ncertificate'), 'certificate.pdf'),
            'bilhete': (io.BytesIO(b'%PDF-1.4\nid'), 'id.pdf'),
        }
        data.update(overrides)
        return self.client.post('/auth/pre_register', data=data, content_type='multipart/form-data')

    def count(self):
        with self.app.app_context():
            return get_db().execute('SELECT COUNT(*) FROM PreInscricoes').fetchone()[0]

    def test_submission_confirmation_and_repeat_download(self):
        response = self.submit()
        self.assertEqual(response.status_code, 303)
        location = response.headers['Location']
        confirmation = self.client.get(location)
        self.assertEqual(confirmation.status_code, 200)
        text = confirmation.get_data(as_text=True)
        self.assertIn('João da Conceição Živković', text)
        self.assertIn('PRE-', text)
        self.assertIn('LICEU DE CABINDA', text)
        self.assertIn('class="receipt-download"', text)
        self.assertIn('download="comprovativo_Liceu_de_Cabinda_', text)
        self.assertIn('Em análise', text)
        self.assertIn('A matrícula só fica confirmada após validação pela escola.', text)
        for _ in range(2):
            pdf = self.client.get(location + '/comprovativo.pdf')
            self.assertEqual(pdf.status_code, 200)
            self.assertEqual(pdf.mimetype, 'application/pdf')
            self.assertTrue(pdf.data.startswith(b'%PDF-'))
            self.assertIn('attachment;', pdf.headers['Content-Disposition'])
            self.assertIn('comprovativo_Liceu_de_Cabinda_PRE-', pdf.headers['Content-Disposition'])
            self.assertIn('no-store', pdf.headers['Cache-Control'])
            self.assertNotIn(b'test-only-password', pdf.data)
        self.assertEqual(self.count(), 1)
        self.client.get(location)
        self.assertEqual(self.count(), 1)

    def test_other_browser_tampered_token_and_expired_session_are_denied(self):
        location = self.submit().headers['Location']
        other = self.app.test_client()
        for suffix in ['', '/comprovativo.pdf']:
            self.assertEqual(other.get(location + suffix).status_code, 404)
            self.assertEqual(self.client.get(location + 'x' + suffix).status_code, 404)
        with self.client.session_transaction() as session:
            receipt = dict(session['application_receipt'])
            receipt['issued_at'] = time.time() - 86401
            session['application_receipt'] = receipt
        self.assertEqual(self.client.get(location).status_code, 404)
        self.assertEqual(self.client.get(location + '/comprovativo.pdf').status_code, 404)

    def test_invalid_submission_does_not_issue_receipt(self):
        response = self.submit(nome='')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.count(), 0)
        with self.client.session_transaction() as session:
            self.assertNotIn('application_receipt', session)

    def test_upload_failure_does_not_issue_receipt(self):
        with patch('app.auth.save_uploaded_file', return_value=None):
            response = self.submit()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.count(), 0)
        with self.client.session_transaction() as session:
            self.assertNotIn('application_receipt', session)

    def test_duplicate_submission_preserves_original_receipt(self):
        location = self.submit().headers['Location']
        self.assertEqual(self.submit().status_code, 200)
        self.assertEqual(self.count(), 1)
        self.assertEqual(self.client.get(location + '/comprovativo.pdf').status_code, 200)

    def test_pdf_failure_keeps_application_and_allows_retry(self):
        location = self.submit().headers['Location']
        with patch('app.auth.build_receipt_pdf', side_effect=RuntimeError('test render failure')):
            with self.assertRaises(RuntimeError):
                self.client.get(location + '/comprovativo.pdf')
        self.assertEqual(self.count(), 1)
        self.assertEqual(self.client.get(location + '/comprovativo.pdf').status_code, 200)

    def test_deleted_application_is_not_downloadable(self):
        location = self.submit().headers['Location']
        with self.app.app_context():
            get_db().execute('DELETE FROM PreInscricoes')
            get_db().commit()
        self.assertEqual(self.client.get(location + '/comprovativo.pdf').status_code, 404)


if __name__ == '__main__':
    unittest.main()
