"""Application receipts available only to the browser that submitted them."""
import io
import secrets
import time
from datetime import datetime
from pathlib import Path

from flask import abort, current_app, session
from fpdf import FPDF

from .db import get_db

RECEIPT_LIFETIME = 24 * 60 * 60
APPLICATION_NOTICE = (
    "Este comprovativo confirma a submissão da candidatura. "
    "A matrícula só fica confirmada após validação pela escola."
)


def authorize_receipt(application_id):
    token = secrets.token_urlsafe(32)
    session['application_receipt'] = {
        'id': application_id, 'token': token, 'issued_at': time.time()
    }
    return token


def get_receipt_application(token):
    receipt = session.get('application_receipt', {})
    if (not receipt or not secrets.compare_digest(token, receipt.get('token', ''))
            or not 0 <= time.time() - receipt.get('issued_at', 0) < RECEIPT_LIFETIME):
        abort(404)
    application = get_db().execute(
        '''SELECT p.id, p.nome, p.ano_preferido, p.data_preinscricao,
                  p.documento_anterior_path, p.bilhete_path,
                  c.nome AS curso_nome, c.descricao AS curso_descricao
           FROM PreInscricoes p LEFT JOIN Cursos c ON c.id = p.curso_preferido_id
           WHERE p.id = ?''', (receipt['id'],)
    ).fetchone()
    if application is None:
        abort(404)
    return application


def receipt_details(application):
    submitted = application['data_preinscricao']
    if not isinstance(submitted, datetime):
        submitted = datetime.fromisoformat(submitted)
    return {
        'reference': f"PRE-{submitted.year}-{application['id']:06d}",
        'submitted_at': submitted.strftime('%d/%m/%Y %H:%M') + ' UTC',
        'course': ' - '.join(filter(None, (
            application['curso_nome'], application['curso_descricao']
        ))) or 'Não indicado',
    }


def private_receipt_response(response):
    response.headers['Cache-Control'] = 'private, no-store'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


def build_receipt_pdf(application):
    details = receipt_details(application)
    static = Path(current_app.static_folder)
    pdf = FPDF()
    pdf.set_margins(20, 18, 20)
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.add_font('NotoSans', fname=str(static / 'fonts' / 'NotoSans-Regular.ttf'))
    pdf.add_font('NotoSans', style='B', fname=str(static / 'fonts' / 'NotoSans-Bold.ttf'))
    pdf.add_page()
    pdf.image(str(static / 'logo_liceu.png'), x=20, y=18, w=22)
    pdf.set_xy(48, 20)
    pdf.set_text_color(46, 92, 138)
    pdf.set_font('NotoSans', 'B', 17)
    pdf.cell(0, 9, 'LICEU DE CABINDA', new_x='LMARGIN', new_y='NEXT')
    pdf.set_x(48)
    pdf.set_font('NotoSans', size=10)
    pdf.cell(0, 7, 'Sistema de Gestão Escolar', new_x='LMARGIN', new_y='NEXT')
    pdf.set_y(49)
    pdf.set_font('NotoSans', 'B', 16)
    pdf.multi_cell(0, 9, 'Comprovativo de inscrição', new_x='LMARGIN', new_y='NEXT')
    pdf.set_text_color(45, 45, 45)
    pdf.set_font('NotoSans', size=10)
    pdf.multi_cell(0, 6, 'Guarde este documento e indique a referência ao contactar a secretaria.',
                   new_x='LMARGIN', new_y='NEXT')
    pdf.ln(8)

    def field(label, value):
        pdf.set_font('NotoSans', 'B', 10)
        pdf.multi_cell(0, 6, label, new_x='LMARGIN', new_y='NEXT')
        pdf.set_font('NotoSans', size=11)
        pdf.multi_cell(0, 7, str(value), new_x='LMARGIN', new_y='NEXT')
        pdf.ln(4)

    field('Referência da candidatura', details['reference'])
    field('Data de submissão', details['submitted_at'])
    field('Nome do candidato', application['nome'])
    field('Curso pretendido', details['course'])
    field('Classe pretendida', f"{application['ano_preferido']}ª Classe" if application['ano_preferido'] else 'Não indicada')
    field('Estado no momento da submissão', 'Em análise')
    pdf.set_font('NotoSans', 'B', 10)
    pdf.multi_cell(0, 6, 'Documentos recebidos', new_x='LMARGIN', new_y='NEXT')
    pdf.set_font('NotoSans', size=10)
    for label, key in [('Certificado/declaração da classe anterior', 'documento_anterior_path'),
                       ('Bilhete de Identidade', 'bilhete_path')]:
        status = 'Recebido' if application[key] else 'Não recebido'
        pdf.multi_cell(0, 6, f'{label}: {status}', new_x='LMARGIN', new_y='NEXT')
    pdf.ln(7)
    pdf.set_fill_color(235, 242, 249)
    pdf.multi_cell(0, 7, APPLICATION_NOTICE, fill=True, new_x='LMARGIN', new_y='NEXT')
    pdf.ln(3)
    pdf.set_font('NotoSans', size=9)
    pdf.multi_cell(0, 6, 'A receção dos documentos não confirma a sua validação. Aguarde a decisão da escola.',
                   new_x='LMARGIN', new_y='NEXT')
    return io.BytesIO(pdf.output())
