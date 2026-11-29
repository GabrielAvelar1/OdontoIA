"""Reconhece questões de prova coladas na caixa de pergunta (alternativas, afirmativas, V ou F, asserção e razão)."""
import re

_COMMAND_RE = re.compile(
    r"\b(?:assinale|marque|indique|selecione|escolha)\b[^.?!\n]{0,80}\b(?:alternativa|op[çc][ãa]o|ite[mn]s?|(?:in)?corret|sequ[êe]ncia|verdadeir|fals)"
    r"|\b(?:julgue|avalie|analise|considere)\b[^.?!\n]{0,60}\b(?:afirma(?:tiva|[çc])|asser[çc]|proposi[çc]|ite[mn]s?\b|senten[çc]a)"
    r"|\bverdadeir[oa]s?\s*(?:\(v\))?\s*(?:ou|e)\s*fals|\bv\s*(?:ou|/)\s*f\b|\bcerto ou errado\b"
    r"|\b[ée] (?:in)?correto (?:afirmar|(?:apenas )?o que se afirma)",
    re.IGNORECASE,
)
# "A)" vale em qualquer lugar; "A." e "A -" só no começo da linha, para não confundir com o fim de uma frase
_LETTER_RE = re.compile(r"(?:(?:^|\s)[*(]*([a-e])\)|^[\s*(]*([a-e])\s?[.\-–])[\s*]", re.IGNORECASE | re.MULTILINE)
_ROMAN_RE = re.compile(r"^[\s*(•-]*(I{1,3}|IV|V)\s?[.)\-–:]", re.MULTILINE)
# Formato do ENADE: "A texto", sem pontuação. Exige de A a D, porque "A" e "E" também começam frases comuns
_BARE_LETTER_RE = re.compile(r"^\s*([A-E])\s+\S", re.MULTILINE)
_BLANK_RE = re.compile(r"\(\s*\)")


def is_exam_question(text: str) -> bool:
    text = text or ""
    letters = {(a or b).upper() for a, b in _LETTER_RE.findall(text)}
    romans = set(_ROMAN_RE.findall(text))
    return bool(
        {"A", "B", "C"} <= letters
        or {"A", "B", "C", "D"} <= set(_BARE_LETTER_RE.findall(text))
        or {"I", "II", "III"} <= romans
        or ({"I", "II"} <= romans and re.search(r"\bPORQUE\b", text))
        or len(_BLANK_RE.findall(text)) >= 2
        or _COMMAND_RE.search(text)
    )


_VERDICT_RE = re.compile(r"\b(verdadeir[ao]|corret[ao]|fals[ao]|incorret[ao])\b", re.IGNORECASE)
_ITEM_RE = re.compile(
    r"^(?:asser[çc][ãa]o|afirmativa|alternativa|item)?\s*\(?(I{1,3}|IV|V|[A-E])\)?\s*[.):\-–]*\s*(?=verdadeir|corret|fals|incorret)",
    re.IGNORECASE,
)


def has_conflict(direct: str, correction: str) -> bool:
    """
    O gabarito contradiz a correção dos itens? Só acusa quando dá para ter certeza; nos outros
    formatos, devolve False.
    """
    verdicts, by_label = [], {}
    for line in correction.replace("*", "").replace("_", "").splitlines():
        bullet = re.match(r"^\s*(?:[-•]|\d+[.)])\s+(.*)", line)
        verdict = _VERDICT_RE.search(bullet.group(1)) if bullet else None
        if not verdict:
            continue
        text = bullet.group(1)
        is_true = verdict.group(1).lower()[0] in "vc"
        stamp = re.match(r"\(\s*([VF])\s*\)", text)
        if stamp and (stamp.group(1) == "V") != is_true:
            return True  # "(F) ... Verdadeira"
        verdicts.append(is_true)
        label = _ITEM_RE.match(text)
        if label:
            by_label[label.group(1).upper()] = is_true

    if len(re.findall(r"gabarito\s*:", direct.replace("*", ""), re.IGNORECASE)) > 1:
        return False  # várias questões: não dá para saber quais itens são de cada uma
    key = re.search(r"gabarito\s*:?\s*(.*)", direct.replace("*", ""), re.IGNORECASE)
    key_text = key.group(1) if key else ""

    sequence = re.search(r"\b[VF]\b(?:\s*[-–—,;/]\s*[VF]\b)+", key_text)
    if sequence:
        expected = [v == "V" for v in re.findall(r"[VF]", sequence.group())]
        return len(expected) == len(verdicts) and expected != verdicts

    romans = {k: v for k, v in by_label.items() if k in ("I", "II", "III", "IV", "V")}
    mixed = re.search(r"verdadeir|(?<!in)corret", key_text, re.I) and re.search(r"fals|incorret", key_text, re.I)
    if len(romans) >= 3 and not mixed and not re.search(r"asser|justific|todas|nenhuma", key_text, re.I):
        chosen = set(re.findall(r"\b(I{1,3}|IV|V)\b", key_text))
        options = [{k for k, v in romans.items() if v == wanted} for wanted in (True, False)]
        return bool(chosen) and chosen not in options

    letters = {k: v for k, v in by_label.items() if k in "ABCDE"}
    letter = re.match(r"\(?([A-E])\b", key_text)
    if len(letters) >= 3 and letter:
        # A resposta é o item diferente dos outros (a única correta ou a única incorreta)
        odd = [k for k, v in letters.items() if list(letters.values()).count(v) == 1]
        return len(odd) == 1 and letter.group(1) != odd[0]
    return False


EXAM_FORMAT = """ESTA É UMA QUESTÃO DE PROVA. As seções abaixo SUBSTITUEM as do formato padrão. As regras de evidência continuam valendo.

Antes de escrever, faça isto sem mostrar:
1. Veja o que o comando pede: a CORRETA, a INCORRETA ("exceto"), as verdadeiras, a sequência V/F ou a relação entre as asserções.
2. Julgue cada item SOZINHO, antes de olhar as letras. Cuidado com "sempre", "nunca", "apenas", "pode" e com trocas de causa, nome ou número.
3. Só então compare os julgamentos com cada alternativa. Gabarito, texto da alternativa e correção dos itens precisam combinar.

A PRIMEIRA linha continua sendo "CONFIANÇA: <Alta|Moderada|Baixa> — <motivo>". Só é Alta se os fragmentos comprovam TODOS os itens que decidem o gabarito.

### ✅ Resposta direta
**Gabarito: <letra e texto da alternativa>**
Sem alternativas, escreva no lugar da letra as afirmativas verdadeiras, a sequência V/F ou a resposta pedida. NUNCA invente letras.
Depois, 1 ou 2 frases com o motivo principal, cada uma com [Fn] ou a marca de conhecimento consolidado.
Só se houver um problema, acrescente "⚠️ **Atenção à questão:** <explicação>". Exemplos:
- faltam as alternativas, dados do caso, uma imagem, um gráfico ou uma tabela. Se isso impedir a resposta, escreva "**Gabarito: não é possível definir**" e diga o que falta;
- nenhuma alternativa serve, mais de uma serve, um item é ambíguo ou o conceito mudou. Explique, e não force uma letra.

### 📖 Correção item por item
Um item de lista para cada afirmativa ou alternativa, na ordem da prova: "- **I. Verdadeira.** <motivo>" ou "- **A) Incorreta.** <motivo>". Em V ou F, use "- **1. Verdadeira.** <motivo>" e não repita o texto do item nem "(V)"/"(F)".
Use 1 ou 2 frases curtas por item. Se for falso, diga qual é o certo. Cada frase termina com [Fn] OU com a marca, nunca com as duas.
Em asserção e razão, julgue I, julgue II e depois diga se a II justifica a I.

### 📝 Comprovação textual
Um trecho curto e EXATO para CADA fonte citada acima, no formato padrão. O trecho precisa comprovar o que você escreveu, e não só tratar do mesmo tema.
Se o fragmento não tem esse trecho, não cite a fonte: use a marca. Se nenhum item tem fonte, escreva: "Nenhum trecho encontrado comprova os itens."

Se houver mais de uma questão, responda todas e separe-as por "**Questão 1**", "**Questão 2**"... dentro das mesmas seções, com um gabarito para cada uma.
Seja direto: até 300 palavras por questão, sem contar a Comprovação textual. Escreva só em português, menos nos trechos copiados. Não escreva introdução, passo a passo clínico, conclusão nem a seção Nível de evidência."""
