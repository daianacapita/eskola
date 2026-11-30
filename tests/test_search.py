import secrets
import tempfile
import unittest
from pathlib import Path

from app import create_app
from app.db import get_db


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.app = create_app({'TESTING': True, 'SECRET_KEY': secrets.token_hex(32),
                               'DATABASE': str(Path(self.temp.name) / 'test.sqlite')})
        with self.app.app_context():
            db = get_db()
            db.executescript(Path(self.app.root_path, 'schema.sql').read_text(encoding='utf-8'))
            def insert(sql, params=()):
                return db.execute(sql, params).lastrowid
            self.admin = insert("INSERT INTO Usuarios(username,password,email,papel) VALUES ('search-admin','test','admin@example.test','admin')")
            self.teacher = insert("INSERT INTO Professores(nome,email,numero_bilhete,especialidade) VALUES ('Ana Professora','ana@example.test','T001','Língua Portuguesa')")
            self.teacher_user = insert("INSERT INTO Usuarios(username,password,email,papel,professor_id) VALUES ('search-teacher','test','teacher@example.test','professor',?)", (self.teacher,))
            self.student = insert("INSERT INTO Alunos(nome,data_nascimento,email,numero_bilhete) VALUES ('João da Conceição','2010-01-01','joao-private@example.test','S001')")
            self.other_student = insert("INSERT INTO Alunos(nome,data_nascimento,email,numero_bilhete) VALUES ('Carla Oculta','2010-01-01','carla-private@example.test','S002')")
            self.student_user = insert("INSERT INTO Usuarios(username,password,email,papel,aluno_id) VALUES ('search-student','test','student@example.test','aluno',?)", (self.student,))
            self.secretary = insert("INSERT INTO Usuarios(username,password,email,papel) VALUES ('search-secretary','test','secretary@example.test','secretaria')")
            year = db.execute('SELECT id FROM AnoLectivo ORDER BY ano DESC LIMIT 1').fetchone()[0]
            self.class_id = insert("INSERT INTO Turmas(curso_id,ano_lectivo_id,ano,designacao) VALUES (1,?,10,'10A')", (year,))
            self.other_class = insert("INSERT INTO Turmas(curso_id,ano_lectivo_id,ano,designacao) VALUES (1,?,10,'10B')", (year,))
            self.subject_id = db.execute("SELECT id FROM Disciplinas WHERE curso_id=1 AND nome='Língua Portuguesa'").fetchone()[0]
            self.other_subject = insert("INSERT INTO Disciplinas(curso_id,ano,nome) VALUES (1,10,'Química Reservada')")
            self.assignment = insert('INSERT INTO TurmaDisciplinas(turma_id,disciplina_id) VALUES (?,?)', (self.class_id,self.subject_id))
            self.other_assignment = insert('INSERT INTO TurmaDisciplinas(turma_id,disciplina_id) VALUES (?,?)', (self.other_class,self.other_subject))
            insert('INSERT INTO Docencia(turma_disciplina_id,professor_id) VALUES (?,?)', (self.assignment,self.teacher))
            # Ended assignments must not grant access to the other class.
            insert("INSERT INTO Docencia(turma_disciplina_id,professor_id,data_fim) VALUES (?,?,'2025-01-01')", (self.other_assignment,self.teacher))
            insert('INSERT INTO Matriculas(aluno_id,turma_id) VALUES (?,?)', (self.student,self.class_id))
            insert('INSERT INTO Matriculas(aluno_id,turma_id) VALUES (?,?)', (self.other_student,self.other_class))
            self.announcement = insert("INSERT INTO Anuncios(titulo,conteudo,admin_id) VALUES ('Reunião de pais','Consulta do calendário escolar.',?)", (self.admin,))
            db.commit()
        self.client = self.app.test_client()

    def as_user(self, id):
        with self.client.session_transaction() as session:
            session.clear()
            session['user_id'] = id

    def search(self, query='', category='todos'):
        return self.client.get('/pesquisa/', query_string={'q':query, 'tipo':category})

    def test_login_required_and_header_search_only_for_signed_in_users(self):
        self.assertEqual(self.search('Joao').status_code, 302)
        self.assertNotIn('id="global-search-input"', self.client.get('/').get_data(as_text=True))
        self.as_user(self.admin)
        self.assertIn('id="global-search-input"', self.client.get('/').get_data(as_text=True))

    def test_admin_searches_all_six_categories_and_opens_people(self):
        self.as_user(self.admin)
        for query, category, expected in [
            ('JOAO conceicao','alunos','João da Conceição'),
            ('Ana','professores','Ana Professora'),
            ('fisicas biologicas','cursos','Ciências Físicas e Biológicas'),
            ('10A','turmas','10A'), ('lingua portuguesa','disciplinas','Língua Portuguesa'),
            ('reuniao','avisos','Reunião de pais')]:
            with self.subTest(category=category):
                response = self.search(query,category)
                self.assertEqual(response.status_code,200)
                self.assertIn('search-results',response.get_data(as_text=True))
                self.assertIn(expected,response.get_data(as_text=True))
        profile = self.client.get(f'/pesquisa/professores/{self.teacher}')
        self.assertEqual(profile.status_code,200)
        self.assertIn('ana@example.test',profile.get_data(as_text=True))
        self.assertEqual(self.client.get(f'/perfil/{self.student}').status_code,200)
        self.assertEqual(self.client.get(f'/pesquisa/avisos/{self.announcement}').status_code,200)
        self.assertEqual(self.client.get('/pesquisa/professores/999999').status_code,404)
        self.assertEqual(self.client.get('/pesquisa/avisos/999999').status_code,404)

    def test_teacher_only_finds_current_students_and_assigned_subjects(self):
        self.as_user(self.teacher_user)
        response = self.search('joao')
        text = response.get_data(as_text=True)
        self.assertIn('João da Conceição',text)
        self.assertNotIn('joao-private@example.test',text)
        self.assertIn(f'/professor/turma_disciplina/{self.assignment}/notas',text)
        self.assertNotIn('search-results',self.search('Carla').get_data(as_text=True))
        self.assertNotIn('search-results',self.search('Reservada').get_data(as_text=True))
        self.assertIn('search-results',self.search('Portuguesa').get_data(as_text=True))
        self.assertEqual(self.client.get(f'/pesquisa/professores/{self.teacher}').status_code,403)

    def test_student_cannot_search_people_or_other_classes(self):
        self.as_user(self.student_user)
        for query, category in [('Joao','alunos'),('Carla','alunos'),('Ana','professores'),('10B','turmas'),('Reservada','disciplinas')]:
            with self.subTest(query=query):
                self.assertNotIn('search-results',self.search(query,category).get_data(as_text=True))
        self.assertIn('search-results',self.search('10A','turmas').get_data(as_text=True))
        self.assertIn('search-results',self.search('portuguesa','disciplinas').get_data(as_text=True))
        self.assertIn('search-results',self.search('reuniao').get_data(as_text=True))
        self.assertEqual(self.client.get(f'/pesquisa/professores/{self.teacher}').status_code,403)

    def test_secretary_gets_announcements_without_expanding_directory_access(self):
        self.as_user(self.secretary)
        self.assertIn('search-results',self.search('reuniao').get_data(as_text=True))
        self.assertNotIn('search-results',self.search('Joao','alunos').get_data(as_text=True))
        self.assertEqual(self.client.get(f'/pesquisa/professores/{self.teacher}').status_code,403)

    def test_validation_literal_wildcards_sql_and_html_escaping(self):
        self.as_user(self.admin)
        for query in ['', 'x', 'x'*101, '\u0301\u0301', '%', '%%', "%' OR 1=1 --", '<script>alert(1)</script>']:
            with self.subTest(query=query):
                response = self.search(query)
                self.assertEqual(response.status_code,200)
                self.assertNotIn('search-results',response.get_data(as_text=True))
                self.assertNotIn('<script>alert(1)</script>',response.get_data(as_text=True))
        self.assertIn('Nenhum resultado encontrado',self.search('inexistente').get_data(as_text=True))

    def test_limit_is_reported_and_category_filter_excludes_other_results(self):
        self.as_user(self.admin)
        with self.app.app_context():
            db = get_db()
            db.executemany("INSERT INTO Alunos(nome,data_nascimento,email,numero_bilhete) VALUES (?,'2010-01-01',?,?)",
                [(f'Match Aluno {i:02}',f'match{i}@example.test',f'MATCH{i}') for i in range(25)])
            db.commit()
        text = self.search('Match','alunos').get_data(as_text=True)
        self.assertIn('Mostrando os primeiros 20 resultados',text)
        self.assertEqual(text.count('<span class="search-open">'),20)
        text = self.search('Portuguesa','professores').get_data(as_text=True)
        self.assertIn('Ana Professora',text)
        self.assertNotIn('id="search-group-disciplinas"',text)
        self.assertIn('private, no-store',self.search('Joao').headers['Cache-Control'])


if __name__ == '__main__':
    unittest.main()
