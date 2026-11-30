# Plataforma de Gestão Escolar

Este projecto tem como objectivo criar uma plataforma simples para gestão de escolas do ensino secundário em Angola.  
A aplicação é desenvolvida em **Python (Flask)** com uma base de dados **SQLite** e um frontend em **HTML, CSS e JavaScript**.
## Funcionalidades Principais
- Gestão de alunos  
- Gestão de professores  
- Gestão de turmas e disciplinas  
- Registo de notas e avaliações  
- Autenticação de utilizadores (admin, professor, secretário)  
- Painel de administração

## Tecnologias Utilizadas
- **Backend:** Python + Flask  
- **Base de Dados:** SQLite  
- **Frontend:** HTML, CSS, JavaScript  
- **Outras:** Jinja2, Bootstrap (opcional)

## Estrutura do Projecto
```
project/
│── app.py
│── schema.sql
│── requirements.txt
│── README.md
│
├── static/
│ ├── css/
│ ├── js/
│ └── img/
└── templates/
└── *.html
```


## Comprovativo de candidatura

Após uma pré-inscrição válida, o candidato é encaminhado para uma página de
confirmação com a referência da candidatura e um botão para baixar o PDF.
O comprovativo inclui os dados da candidatura, a data de submissão (UTC) e a
confirmação de receção dos documentos. Não confirma a aprovação da matrícula.

O download pode ser repetido durante 24 horas no navegador que submeteu o
formulário, enquanto a sessão estiver disponível. Não exige login prévio.
Não são necessárias alterações à base de dados. Os PDFs são gerados em memória.
As fontes Noto Sans estão incluídas em `app/static/fonts`, com a licença OFL.
Em produção, configure uma `SECRET_KEY` privada e persistente em
`instance/config.py` para proteger as sessões Flask.

Para executar os testes com uma base de dados temporária:

```powershell
python -B -m unittest discover -s tests -v
```

## Pesquisa na escola

Após entrar, use a barra de pesquisa no cabeçalho. A pesquisa aceita partes de
nomes e ignora diferenças entre maiúsculas, minúsculas e acentos. Na página de
resultados, pode filtrar por categoria e abrir o registo correspondente.

- Administradores: alunos, professores, cursos, turmas, disciplinas e avisos.
- Professores: alunos das suas docências ativas, turmas, disciplinas e avisos.
- Alunos: turmas e disciplinas das suas matrículas ativas e avisos.
- Secretaria: avisos, respeitando o acesso atualmente disponível no sistema.

São exibidos até 20 resultados por categoria; refine o termo para encontrar mais.
Não são necessárias novas dependências nem alterações à base de dados.

## Perfil académico do aluno

O perfil aberto pela pesquisa apresenta as matrículas reais do aluno, com curso,
turma, classe, ano letivo, período, sala e notas trimestrais por disciplina.
As matrículas ativas aparecem primeiro e o histórico permanece separado por ano.
As preferências da candidatura continuam identificadas numa secção própria.

Administradores podem abrir o curso, a turma, a disciplina e a pauta do trimestre,
com ligação direta à linha do aluno. O aluno pode consultar apenas o próprio
perfil e abrir a sua área de estudante. As médias apresentadas consideram somente
as notas já lançadas e não representam classificações finais.
