from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from app.auth import login_required
from app.db import get_db

bp = Blueprint('perfil', __name__, url_prefix='/perfil')

STATUS_LABELS = {
    'pendente': 'Em análise',
    'aprovado': 'Inscrição aceite',
    'rejeitado': 'Inscrição não aceite',
    'ativo': 'Registo ativo'
}

STATUS_STYLES = {
    'pendente': 'status-pendente',
    'aprovado': 'status-aprovado',
    'rejeitado': 'status-rejeitado',
    'ativo': 'status-aprovado'
}


def _get_preinscricao_by_aluno(db, aluno):
    return db.execute(
        '''
        SELECT * FROM PreInscricoes
        WHERE email = ? OR numero_bilhete = ?
        ORDER BY id DESC
        LIMIT 1
        ''',
        (aluno['email'], aluno['numero_bilhete'])
    ).fetchone()


def _get_academic_records(db, aluno_id):
    """Load actual enrolments and grades, keeping each school year separate."""
    enrolments = db.execute(
        """SELECT m.id AS matricula_id, m.status, m.data_matricula,
                  t.id AS turma_id, t.designacao, t.ano AS classe, t.periodo, t.sala_aula,
                  c.id AS curso_id, c.nome AS curso_nome, c.descricao AS curso_descricao,
                  y.ano AS ano_letivo
           FROM Matriculas m
           JOIN Turmas t ON t.id = m.turma_id
           JOIN Cursos c ON c.id = t.curso_id
           JOIN AnoLectivo y ON y.id = t.ano_lectivo_id
           WHERE m.aluno_id = ?
           ORDER BY CASE WHEN m.status = 'ativa' THEN 0 ELSE 1 END,
                    y.ano DESC, m.id DESC""", (aluno_id,)
    ).fetchall()
    if not enrolments:
        return []
    subjects = db.execute(
        """SELECT m.id AS matricula_id, td.id AS turma_disciplina_id,
                  d.id AS disciplina_id, d.nome AS nome
           FROM Matriculas m
           JOIN TurmaDisciplinas td ON td.turma_id = m.turma_id
           JOIN Disciplinas d ON d.id = td.disciplina_id
           WHERE m.aluno_id = ? ORDER BY d.nome, d.id""", (aluno_id,)
    ).fetchall()
    grade_rows = db.execute(
        """SELECT n.matricula_id, n.turma_disciplina_id, n.trimestre, n.nota
           FROM NotasTrimestrais n
           JOIN Matriculas m ON m.id = n.matricula_id
           JOIN TurmaDisciplinas td ON td.id = n.turma_disciplina_id AND td.turma_id = m.turma_id
           WHERE m.aluno_id = ?""", (aluno_id,)
    ).fetchall()
    grades = {}
    for row in grade_rows:
        grades.setdefault((row['matricula_id'], row['turma_disciplina_id']), {})[row['trimestre']] = row['nota']
    records = {row['matricula_id']: dict(row, disciplinas=[]) for row in enrolments}
    for row in subjects:
        marks = grades.get((row['matricula_id'], row['turma_disciplina_id']), {})
        records[row['matricula_id']]['disciplinas'].append({
            'id': row['disciplina_id'], 'nome': row['nome'], 'notas': marks,
            'media': round(sum(marks.values()) / len(marks), 1) if marks else None,
        })
    return list(records.values())


@bp.route('/', defaults={'aluno_id': None})
@bp.route('/<int:aluno_id>')
@login_required
def perfil(aluno_id):
    db = get_db()
    is_admin = g.user['papel'] == 'admin'
    
    # Controle de acesso
    if not is_admin:
        if g.user['papel'] != 'aluno':
            flash('Acesso negado.')
            return redirect(url_for('index'))
        # Aluno: acesso apenas ao próprio perfil
        if aluno_id is None:
            aluno_id = g.user['aluno_id']
        elif aluno_id != g.user['aluno_id']:
            flash('Acesso negado: você só pode ver seu próprio perfil.')
            return redirect(url_for('index'))
    else:
        # Admin: precisa especificar um ID
        if aluno_id is None:
            flash('Informe o ID do aluno.')
            return redirect(url_for('index'))

    aluno = None
    preinscricao = None

    # Buscar dados em Alunos (aluno aprovado/matriculado)
    if aluno_id is not None:
        aluno = db.execute('SELECT * FROM Alunos WHERE id = ?', (aluno_id,)).fetchone()

    # Se encontrou aluno aprovado, buscar também a pré-inscrição (para histórico de docs)
    if aluno:
        preinscricao = _get_preinscricao_by_aluno(db, aluno)
    # Se não encontrou aluno aprovado, procurar em PreInscricoes (pendente/rejeitado)
    elif is_admin:
        preinscricao = db.execute(
            'SELECT * FROM PreInscricoes WHERE id = ?', (aluno_id,)
        ).fetchone()

    if not aluno and not preinscricao:
        flash('Perfil não encontrado.')
        return redirect(url_for('index'))

    perfil_data = aluno if aluno else preinscricao

    curso = None
    if perfil_data and perfil_data['curso_preferido_id']:
        curso = db.execute(
            'SELECT nome FROM Cursos WHERE id = ?', (perfil_data['curso_preferido_id'],)
        ).fetchone()

    # Determinar status baseado na origem dos dados
    status_value = None
    data_source = None  # 'aluno' ou 'preinscricao'
    if aluno:
        # Aluno aprovado/matriculado: status vem do usuário
        data_source = 'aluno'
        if is_admin:
            status_value = 'ativo'
        else:
            status_value = g.user['status'] if g.user['papel'] == 'aluno' else 'ativo'
    elif preinscricao:
        # Pré-inscrição pendente/rejeitada
        data_source = 'preinscricao'
        status_value = preinscricao['status']

    status_label = STATUS_LABELS.get(status_value, 'Sem status')
    status_style = STATUS_STYLES.get(status_value, 'status-pendente')

    turmas = []
    if preinscricao and preinscricao['curso_preferido_id'] and preinscricao['ano_preferido']:
        turmas = db.execute(
            '''
            SELECT t.id, t.designacao, c.nome as curso_nome
            FROM Turmas t
            JOIN Cursos c ON t.curso_id = c.id
            WHERE t.curso_id = ? AND t.ano = ?
            ''',
            (preinscricao['curso_preferido_id'], preinscricao['ano_preferido'])
        ).fetchall()

    academic_records = _get_academic_records(db, aluno['id']) if aluno else []

    return render_template(
        'perfil.html',
        perfil=perfil_data,
        aluno=aluno,
        curso=curso,
        preinscricao=preinscricao,
        status_label=status_label,
        status_style=status_style,
        data_source=data_source,
        turmas=turmas,
        is_admin=is_admin,
        academic_records=academic_records,
        enrollment_labels={
            'ativa': 'Ativa', 'suspensa': 'Suspensa',
            'anulada': 'Anulada', 'concluida': 'Concluída',
        },
        period_labels={'matinal': 'Matinal', 'vespertino': 'Vespertino', 'pos_laboral': 'Pós-laboral'},
    )
