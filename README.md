# Layout BI Studio

Editor local para abrir projetos Power BI PBIP/PBIR, manipular os visuais de
uma página e atualizar os arquivos do relatório. O Studio não usa IA.

## Executar no VS Code

O ambiente virtual fica na pasta `.venv` deste projeto; os arquivos do app
permanecem na raiz. Na primeira configuração, abra a pasta do projeto no VS Code
e execute no terminal:

```powershell
py -3 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

O VS Code seleciona esse Python e ativa o `.venv` nos novos terminais. Ao abrir
a pasta, a tarefa automática inicia o Streamlit em segundo plano na porta 8502.
Se o VS Code pedir autorização para tarefas automáticas, permita para iniciar o
app ao abrir o projeto.

Para abrir a interface dentro do VS Code, pressione **Ctrl+Shift+P**, escolha
**Simple Browser: Show** e informe `http://127.0.0.1:8502`.

O Studio procura `Dash_Import.pbip` primeiro na raiz do projeto e depois em
pastas `dash_imp` ancestrais. Para escolher outro, informe o caminho do `.pbip`
ou use o seletor de arquivos. O PBIP precisa referenciar exatamente um
relatório PBIR acessível nessa máquina.

## Editar e atualizar o relatório

- Selecione uma página para editar seu canvas PBIR.
- Arraste os visuais para movê-los; use a alça no canto inferior direito para
  redimensionar. Com o visual focado, as setas movem e **Shift + seta**
  redimensiona.
- Use o inspetor para escolher um visual e informar X, Y, largura e altura.
- **Organizar automaticamente** aplica o layout escolhido como rascunho.
  **Descartar rascunho** retorna às posições atualmente salvas no relatório.
- Paletas e padrões alteram a aparência do canvas. **Aplicar tema e fundo**
  grava o tema e o fundo SVG em todas as páginas, sem mexer nas posições.
- **Salvar posições desta página** grava apenas X, Y, largura e altura dos
  visuais alterados na página selecionada. O backup ZIP está ativado por padrão.
- **Exportar layout JSON** baixa as posições atuais de todas as páginas,
  incluindo rascunhos. O formato `layout-bi-studio` versão 1 pode ser editado
  por outra ferramenta; mantenha os IDs, as dimensões das páginas e todos os
  visuais, alterando somente `x`, `y`, `width` e `height`.
- **Importar como rascunho** valida o JSON e carrega as posições de todas as
  páginas sem gravar no projeto. Use **Salvar todas as páginas** para aplicar
  os rascunhos importados ou editados; é criado um único backup ZIP antes da
  gravação quando o backup está ativado.

O canvas representa os visuais PBIR como blocos identificados por nome e tipo;
ele não renderiza gráficos nem dados do modelo. As posições e dimensões editadas
são as propriedades reais dos objetos PBIR.

Para visualizar o resultado no Power BI Desktop, reabra o arquivo `.pbip` após
salvar. Se o relatório já estiver aberto no Desktop, feche-o antes de gravar
para evitar conflito. Se posições forem alteradas externamente enquanto o
Studio estiver aberto, o rascunho local da página será descartado para proteger
as mudanças mais recentes.

## Aplicar pelo terminal

O script também pode ser usado diretamente:

```powershell
& .\.venv\Scripts\python.exe .\aplicar_design.py --pbip "C:\caminho\Projeto.pbip" `
  --palette verde_industrial --layout duas_colunas --pattern grade_sutil `
  --margin 24 --gap 14 --accent "#16805D"
```

O comando cria um backup em `backups\` ao lado do relatório antes de aplicar o
design.

Opções disponíveis:

- `--palette`: `azul_executivo`, `verde_industrial`, `ambar_logistico`,
  `grafite_escuro`
- `--layout`: `executivo`, `compacto`, `duas_colunas`
- `--pattern`: `faixa_executiva`, `limpo`, `grade_sutil`

## Testes

```powershell
& .\.venv\Scripts\python.exe -m unittest discover -v
```
