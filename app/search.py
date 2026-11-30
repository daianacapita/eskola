"""Search school records within the signed-in user's existing access."""
import unicodedata

from flask import Blueprint, abort, g, make_response, render_template, request, url_for

from .auth import login_required
from .db import get_db

bp = Blueprint('search', __name__, url_prefix='/pesquisa')
RESULT_LIMIT = 20
LABELS = {'alunos': 'Alunos', 'professores': 'Professores', 'cursos': 'Cursos',
          'turmas': 'Turmas', 'disciplinas': 'Disciplinas', 'avisos': 'Avisos'}


def fold(value):
    return ''.join(char for char in unicodedata.normalize('NFKD', str(value or '')).casefold()
                   if not unicodedata.combining(char))


def categories_for(role):
    if role == 'admin':
        return LABELS.copy()
    if role == 'professor':
        return {key: LABELS[key] for key in ('alunos', 'turmas', 'disciplinas', 'avisos')}
    if role == 'aluno':
        return {key: LABELS[key] for key in ('turmas', 'disciplinas', 'avisos')}
    return {'avisos': LABELS['avisos']}


def private_page(template, **context):
    response = make_response(render_template(template, **context))
    response.headers['Cache-Control'] = 'private, no-store'
    response.headers['Referrer-Policy'] = 'same-origin'
    return response


@bp.route('/')
@login_required
def index():
    query = request.args.get('q', '').strip()
    categories = categories_for(g.user['papel'])
    category = request.args.get('tipo', 'todos')
    if category not in categories:
        category = 'todos'
    error = None
    terms = fold(query).split()
    if query and (len(query) < 2 or not terms):
        error = 'Digite pelo menos 2 caracteres para pesquisar.'
    elif len(query) > 100:
        error = 'Use no máximo 100 caracteres na pesquisa.'
    groups = []
    if len(query) >= 2 and error is None:
        db = get_db()
        db.create_function('search_fold', 1, fold, deterministic=True)

        def find(kind, sql, expression, scope='', scope_params=()):
            if category not in ('todos', kind):
                return []
            matches = ' AND '.join(f'instr(search_fold({expression}), ?) > 0' for _ in terms)
            where = f'({scope}) AND ({matches})' if scope else matches
            rows = db.execute(f'{sql} WHERE {where} ORDER BY 2, 1 LIMIT ?',
                              (*scope_params, *terms, RESULT_LIMIT + 1)).fetchall()
            return rows

        def group(kind, rows, endpoint, arg='id'):
            if not rows:
                return
            results = [{'title': row['title'], 'description': row['description'],
                        'url': url_for(endpoint, **{arg: row['id']})} for row in rows[:RESULT_LIMIT]]
            groups.append({'key': kind, 'label': categories[kind], 'results': results,
                           'limited': len(rows) > RESULT_LIMIT})

        role = g.user['papel']
        if role == 'admin':
            group('alunos', find('alunos',
                'SELECT a.id, a.nome AS title, a.email AS description FROM Alunos a',
                "a.nome || ' ' || a.email || ' ' || a.numero_bilhete"), 'perfil.perfil', 'aluno_id')
            group('professores', find('professores',
                "SELECT p.id, p.nome AS title, COALESCE(p.especialidade, p.departamento, '') AS description FROM Professores p",
                "p.nome || ' ' || p.email || ' ' || COALESCE(p.departamento, '') || ' ' || COALESCE(p.especialidade, '')"),
                'search.professor_details')
            group('cursos', find('cursos',
                'SELECT c.id, c.nome AS title, c.descricao AS description FROM Cursos c',
                "c.nome || ' ' || COALESCE(c.descricao, '')"), 'admin.curso_detalhes')
        elif role == 'professor':
            # Link to a class the teacher can already open, without exposing student contact details.
            # EXISTS avoids duplicate students when the professor teaches multiple subjects.
            rows = find('alunos', '''SELECT a.id, a.nome AS title,
                    'Aluno de uma das suas turmas' AS description FROM Alunos a''',
                'a.nome', '''EXISTS (SELECT 1 FROM Matriculas m
                    JOIN TurmaDisciplinas td ON td.turma_id = m.turma_id
                    JOIN Docencia doc ON doc.turma_disciplina_id = td.id
                    WHERE m.aluno_id = a.id AND m.status = 'ativa'
                      AND doc.professor_id = ? AND doc.data_fim IS NULL)''', (g.user['professor_id'],))
            if rows:
                results = []
                for row in rows[:RESULT_LIMIT]:
                    assignment = db.execute('''SELECT td.id FROM Matriculas m
                        JOIN TurmaDisciplinas td ON td.turma_id = m.turma_id
                        JOIN Docencia doc ON doc.turma_disciplina_id = td.id
                        WHERE m.aluno_id = ? AND m.status = 'ativa' AND doc.professor_id = ?
                          AND doc.data_fim IS NULL ORDER BY td.id LIMIT 1''',
                        (row['id'], g.user['professor_id'])).fetchone()
                    results.append({'title': row['title'], 'description': row['description'],
                        'url': url_for('professor.notas_disciplina', turma_disciplina_id=assignment['id'])})
                groups.append({'key': 'alunos', 'label': 'Alunos', 'results': results,
                               'limited': len(rows) > RESULT_LIMIT})

        if role in ('admin', 'professor', 'aluno'):
            class_scope, subject_scope, params = '', '', ()
            if role == 'professor':
                class_scope = '''EXISTS (SELECT 1 FROM TurmaDisciplinas td
                    JOIN Docencia doc ON doc.turma_disciplina_id = td.id
                    WHERE td.turma_id = t.id AND doc.professor_id = ? AND doc.data_fim IS NULL)'''
                subject_scope = '''EXISTS (SELECT 1 FROM TurmaDisciplinas td
                    JOIN Docencia doc ON doc.turma_disciplina_id = td.id
                    WHERE td.disciplina_id = d.id AND doc.professor_id = ? AND doc.data_fim IS NULL)'''
                params = (g.user['professor_id'],)
            elif role == 'aluno':
                class_scope = "EXISTS (SELECT 1 FROM Matriculas m WHERE m.turma_id = t.id AND m.aluno_id = ? AND m.status = 'ativa')"
                subject_scope = '''EXISTS (SELECT 1 FROM TurmaDisciplinas td
                    JOIN Matriculas m ON m.turma_id = td.turma_id
                    WHERE td.disciplina_id = d.id AND m.aluno_id = ? AND m.status = 'ativa')'''
                params = (g.user['aluno_id'],)
            class_rows = find('turmas', '''SELECT t.id, t.designacao AS title,
                    c.nome || ' - ' || t.ano || 'ª Classe - ' || y.ano AS description
                FROM Turmas t JOIN Cursos c ON c.id = t.curso_id
                JOIN AnoLectivo y ON y.id = t.ano_lectivo_id''',
                "t.designacao || ' ' || c.nome || ' ' || COALESCE(c.descricao, '') || ' ' || t.ano || ' ' || y.ano || ' ' || COALESCE(t.sala_aula, '')",
                class_scope, params)
            subject_rows = find('disciplinas', '''SELECT d.id, d.nome AS title,
                    c.nome || ' - ' || d.ano || 'ª Classe' AS description
                FROM Disciplinas d JOIN Cursos c ON c.id = d.curso_id''',
                "d.nome || ' ' || COALESCE(d.descricao, '') || ' ' || c.nome || ' ' || d.ano",
                subject_scope, params)
            if role == 'admin':
                group('turmas', class_rows, 'admin.turma_detalhes')
                group('disciplinas', subject_rows, 'admin.disciplina_detalhes')
            else:
                # Personal area pages already contain the allowed class/subject information.
                endpoint = 'professor.index' if role == 'professor' else 'student.student_area'
                for kind, rows in [('turmas', class_rows), ('disciplinas', subject_rows)]:
                    if rows:
                        groups.append({'key': kind, 'label': categories[kind],
                            'results': [{'title': r['title'], 'description': r['description'],
                                         'url': url_for(endpoint)} for r in rows[:RESULT_LIMIT]],
                            'limited': len(rows) > RESULT_LIMIT})
        group('avisos', find('avisos',
            'SELECT id, titulo AS title, substr(conteudo, 1, 180) AS description FROM Anuncios',
            "titulo || ' ' || conteudo"), 'search.announcement_details')
    return private_page('search/results.html', query=query, category=category,
                        categories=categories, groups=groups, error=error,
                        result_count=sum(len(group['results']) for group in groups))


@bp.route('/professores/<int:id>')
@login_required
def professor_details(id):
    if g.user['papel'] != 'admin':
        abort(403)
    professor = get_db().execute('''SELECT id, nome, email, telefone, departamento, especialidade
                                    FROM Professores WHERE id = ?''', (id,)).fetchone()
    if professor is None:
        abort(404)
    return private_page('search/professor.html', professor=professor)


@bp.route('/avisos/<int:id>')
@login_required
def announcement_details(id):
    announcement = get_db().execute('''SELECT titulo, conteudo, data_publicacao
                                       FROM Anuncios WHERE id = ?''', (id,)).fetchone()
    if announcement is None:
        abort(404)
    return private_page('search/announcement.html', announcement=announcement)
