import unittest
from flask import template_rendered

import test_search
from app.db import get_db


class StudentAcademicProfileTests(unittest.TestCase):
    setUp = test_search.SearchTests.setUp
    as_user = test_search.SearchTests.as_user

    def load_profile(self, student_id=None):
        captured = []
        def record(sender, template, context, **extra):
            captured.append(context)
        with template_rendered.connected_to(record, self.app):
            response = self.client.get(f'/perfil/{student_id or self.student}')
        return response, captured[-1] if captured else None

    def add_grades_and_history(self):
        with self.app.app_context():
            db = get_db()
            self.enrolment = db.execute('SELECT id FROM Matriculas WHERE aluno_id=?', (self.student,)).fetchone()[0]
            # Preferences deliberately differ from the actual enrolment.
            db.execute('UPDATE Alunos SET curso_preferido_id=3, ano_preferido=12 WHERE id=?', (self.student,))
            db.executemany('INSERT INTO NotasTrimestrais(matricula_id,turma_disciplina_id,trimestre,nota) VALUES (?,?,?,?)',
                           [(self.enrolment,self.assignment,1,0), (self.enrolment,self.assignment,2,16)])
            year = db.execute('SELECT id FROM AnoLectivo WHERE ano=2026').fetchone()[0]
            old_class = db.execute("INSERT INTO Turmas(curso_id,ano_lectivo_id,ano,designacao) VALUES (1,?,10,'Historica')", (year,)).lastrowid
            old_subject = db.execute('INSERT INTO TurmaDisciplinas(turma_id,disciplina_id) VALUES (?,?)', (old_class,self.subject_id)).lastrowid
            self.old_enrolment = db.execute("INSERT INTO Matriculas(aluno_id,turma_id,status) VALUES (?,?,'concluida')", (self.student,old_class)).lastrowid
            db.execute('INSERT INTO NotasTrimestrais(matricula_id,turma_disciplina_id,trimestre,nota) VALUES (?,?,1,11)', (self.old_enrolment,old_subject))
            other_m = db.execute('SELECT id FROM Matriculas WHERE aluno_id=?', (self.other_student,)).fetchone()[0]
            db.execute('INSERT INTO NotasTrimestrais(matricula_id,turma_disciplina_id,trimestre,nota) VALUES (?,?,1,19.5)', (other_m,self.other_assignment))
            db.commit()

    def test_actual_course_class_grades_and_history_are_separate_from_preferences(self):
        self.add_grades_and_history()
        self.as_user(self.admin)
        response, context = self.load_profile()
        self.assertEqual(response.status_code,200)
        records = context['academic_records']
        self.assertEqual(len(records),2)
        self.assertEqual(records[0]['status'],'ativa')
        self.assertEqual(records[0]['curso_nome'],'CFB')
        self.assertEqual(records[0]['designacao'],'10A')
        self.assertEqual(records[0]['classe'],10)
        self.assertEqual(records[0]['disciplinas'][0]['notas'],{1:0.0,2:16.0})
        self.assertEqual(records[0]['disciplinas'][0]['media'],8.0)
        self.assertEqual(records[1]['status'],'concluida')
        self.assertEqual(records[1]['disciplinas'][0]['notas'],{1:11.0})
        text = response.get_data(as_text=True)
        self.assertIn('Preferências da candidatura',text)
        self.assertIn('CHu',text)
        self.assertIn('12ª Classe',text)
        self.assertIn('0.0',text)
        self.assertNotIn('19.5',text)
        self.assertIn('Matrícula Concluída',text)
        self.assertIn('não representa uma classificação final',text)
        self.assertIn(f'/admin/curso/1',text)
        self.assertIn(f'/admin/turma/{self.class_id}',text)
        self.assertIn(f'/admin/disciplina/{self.subject_id}',text)
        self.assertIn(f'/admin/turma/{self.class_id}/notas?trimestre=2#aluno-{self.student}',text)
        gradebook = self.client.get(f'/admin/turma/{self.class_id}/notas?trimestre=2')
        self.assertEqual(gradebook.status_code,200)
        self.assertIn(f'id="aluno-{self.student}"',gradebook.get_data(as_text=True))

    def test_student_sees_own_grades_with_student_links_only(self):
        self.add_grades_and_history()
        self.as_user(self.student_user)
        response, context = self.load_profile()
        self.assertEqual(response.status_code,200)
        self.assertEqual(len(context['academic_records']),2)
        text = response.get_data(as_text=True)
        self.assertIn(f'/student/student_area#turma-{self.class_id}',text)
        self.assertNotIn('href="/admin/',text)
        self.assertNotIn('19.5',text)
        area = self.client.get('/student/student_area')
        self.assertEqual(area.status_code,200)
        self.assertIn(f'id="turma-{self.class_id}"',area.get_data(as_text=True))

    def test_other_students_teachers_and_visitors_cannot_read_private_profile(self):
        self.add_grades_and_history()
        self.as_user(self.student_user)
        response, context = self.load_profile(self.other_student)
        self.assertEqual(response.status_code,302)
        self.assertIsNone(context)
        self.as_user(self.teacher_user)
        self.assertEqual(self.load_profile()[0].status_code,302)
        self.as_user(self.secretary)
        self.assertEqual(self.load_profile()[0].status_code,302)
        with self.client.session_transaction() as session:
            session.clear()
        self.assertEqual(self.load_profile()[0].status_code,302)

    def test_student_without_enrolment_has_clear_empty_state(self):
        self.as_user(self.admin)
        with self.app.app_context():
            db = get_db()
            id = db.execute("INSERT INTO Alunos(nome,data_nascimento,email,numero_bilhete) VALUES ('Sem Matrícula','2010-01-01','empty@example.test','EMPTY')").lastrowid
            db.commit()
        response, context = self.load_profile(id)
        self.assertEqual(response.status_code,200)
        self.assertEqual(context['academic_records'],[])
        self.assertIn('ainda não tem matrícula numa turma',response.get_data(as_text=True))
        self.assertNotIn('Média das notas lançadas',response.get_data(as_text=True))

    def test_ungraded_subjects_have_no_average_and_empty_class_is_clear(self):
        self.as_user(self.admin)
        response, context = self.load_profile()
        subject = context['academic_records'][0]['disciplinas'][0]
        self.assertEqual(subject['notas'],{})
        self.assertIsNone(subject['media'])
        with self.app.app_context():
            db = get_db()
            db.execute('DELETE FROM Docencia WHERE turma_disciplina_id=?',(self.assignment,))
            db.execute('DELETE FROM TurmaDisciplinas WHERE id=?',(self.assignment,))
            db.commit()
        response, context = self.load_profile()
        self.assertEqual(response.status_code,200)
        self.assertIn('ainda não tem disciplinas associadas',response.get_data(as_text=True))

    def test_pending_application_still_shows_approval_and_preferred_course(self):
        self.as_user(self.admin)
        with self.app.app_context():
            db = get_db()
            db.execute("""INSERT INTO PreInscricoes(id,nome,data_nascimento,email,numero_bilhete,
                       curso_preferido_id,ano_preferido,username,password)
                       VALUES (9999,'Pendente','2010-01-01','pending@example.test','PENDING',1,10,'pending','test')""")
            db.commit()
        response, context = self.load_profile(9999)
        self.assertEqual(response.status_code,200)
        self.assertEqual(context['academic_records'],[])
        text = response.get_data(as_text=True)
        self.assertIn('Validar candidatura e matricular em turma',text)
        self.assertIn('ainda não tem uma matrícula associada',text)
        self.assertIn('CFB',text)


if __name__ == '__main__':
    unittest.main()
