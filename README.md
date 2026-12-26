# ✨ OdontoMind — Agente Híbrido de Inteligência Artificial para Odontologia Baseada em Evidências

> **Projeto de Pesquisa & Trabalho de Conclusão de Curso (TCC)**  
> Sistema de Suporte à Decisão Clínica (*Hybrid Agentic RAG — Metodologia ECC*) com busca automatizada em tempo real no **PubMed Central (EUA)**, **SciELO Brasil (OpenAlex)** e **Europe PMC**, combinada a um **Compêndio Clínico Padrão-Ouro** de livros-texto clássicos da Odontologia.

---

## 🎯 Por que este projeto é relevante para o TCC?

Um dos maiores desafios no uso de inteligências artificiais na área da saúde é a ocorrência de **alucinações clínicas** ou falhas de recuperação quando o estudante faz perguntas práticas de clínica/cirurgia (ex: *"Qual o passo a passo de uma extração de dentes posteriores?"*) e as bases retornam apenas artigos em inglês técnico sem traduzir ou sintetizar o protocolo.

O **OdontoMind** resolve isso por meio da arquitetura **ECC Hybrid Agentic RAG**:
1. **Planejador Bilíngue de Consultas (MeSH & DeCS):** Converte perguntas naturais em português para descritores clínicos estruturados em inglês (PubMed/Europe PMC) e português limpo sem *stopwords* (SciELO Brasil), identificando automaticamente se a intenção é um **Protocolo Clínico / Passo a Passo** ou uma **Síntese de Evidências / Comparação**.
2. **Reranking Seccional e Semântico de Artigo Completo:** Em vez de ler apenas a introdução dos artigos, o motor avalia todas as seções do XML/texto completo e prioriza **Métodos, Técnica Cirúrgica, Resultados, Discussão e Conclusões**.
3. **Fusão Híbrida (Multi-Bases Ao Vivo + Compêndio Clínico Padrão-Ouro):** Combina em tempo real os artigos científicos mundiais com o **Compêndio Clínico Padrão-Ouro** integrado ao sistema:
   - **Cirurgia Bucomaxilofacial (Hupp, Ellis & Tucker — Peterson):** Passo a passo da exodontia de posteriores e anteriores, sindesmotomia, alavancas, numeração de fórceps (150, 151, 17, 18R, 18L, 23, 65, 69), odontosecção, osteotomia, alveolite e comunicação bucossinusal.
   - **Anestesiologia Local (Stanley F. Malamed):** Cálculo de doses máximas por peso e teto absoluto, limites em cardiopatas e passo a passo dos bloqueios regionais maxilares e mandibulares.
   - **Farmacologia e Profilaxia (Eduardo Dias de Andrade & AHA/CFO):** Profilaxia da endocardite infecciosa, protocolos analgésicos, anti-inflamatórios e antibióticos, além de atendimento a gestantes.
   - **Endodontia (Cohen & Lopes e Siqueira):** Diagnóstico pulpar/periapical e passo a passo do tratamento endodôntico (acesso, odontometria, PQM, NaOCl, EDTA/PUI e obturação).
   - **Periodontia e Implantodontia (Jan Lindhe & AAP/EFP):** Classificação em Estágios e Graus, terapia periodontal e numeração específica das curetas de Gracey (1-2 a 13-14).
   - **Dentística Restauradora (Baratieri & Anusavice):** Condicionamento ácido seletivo, sistemas adesivos, inserção incremental (Fator-C) e proteção do complexo dentino-pulpar.
   - **Estomatologia e Patologia Oral (Neville):** Passo a passo da biópsia incisional vs excisional e diagnóstico diferencial de cistos e tumores odontogênicos.
4. **Tradução Clínica Ativa e Comprovação Textual Bilíngue:**
   - **Trechos Literais Entre Aspas (`"..."`):** Toda resposta transcreve os fragmentos originais exatos utilizados e sua localização (Livro/Página ou Autores/Ano/Revista/Seção/DOI).
   - **Tradução Técnica Imediata:** Quando o trecho citado vem de um artigo em inglês do PubMed ou Europe PMC, o sistema apresenta o trecho original entre aspas seguido de sua tradução técnica em português.

---

## 🚀 Como Iniciar a Aplicação

### Modo Rápido (1 Clique no Windows):
Dê dois cliques no arquivo **`run.bat`** na pasta do projeto.

### Modo Linha de Comando:
```powershell
.venv\Scripts\streamlit.exe run app.py
```


---

## 🔎 Como os artigos são escolhidos

1. Cada base devolve até 10 candidatos. Repetidos e retratados saem da lista.
2. A ordem considera as palavras da busca, o **sentido** do título e do resumo (modelo `all-MiniLM-L6-v2`, no próprio servidor), o tipo de estudo e o texto completo grátis.
3. Um artigo brasileiro que trate do tema tem lugar na lista, e as diretrizes e os manuais do acervo têm até 3 vagas entre os trechos enviados à IA.

O número de citações (OpenAlex) **só aparece na tela**: não muda a ordem nem o nível de certeza.

As referências em ABNT, Vancouver e `.ris` (Zotero, Mendeley) usam os dados das bases. O que falta é omitido, então confira antes de entregar.

---

## 🔒 Limites da chave padrão

Quem não usa a própria chave do Gemini tem **20 usos por dia**, e o site inteiro tem **200**. O administrador conta no total, mas não é bloqueado. Para mudar, defina `LIMITE_DIARIO_USUARIO` e `LIMITE_DIARIO_GERAL` no `.env` ou nos Secrets do Streamlit (entre aspas) e compare com a [cota da sua conta](https://aistudio.google.com/rate-limit).

Ao atualizar uma instalação com Supabase, rode `banco/schema.sql` **antes** de publicar o código. Sem a função `om_reserve_usage`, o site bloqueia a chave padrão por segurança.
