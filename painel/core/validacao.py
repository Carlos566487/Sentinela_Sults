"""Validações e normalizações de CPF, CNPJ, nomes e logins."""
import re
import unicodedata

PARTICULAS = {"de", "da", "do", "dos", "das", "e", "di", "du"}


def so_digitos(valor) -> str:
    if valor is None:
        return ""
    texto = str(valor).strip()
    if texto.lower() in ("nan", "none", "<na>"):
        return ""
    if re.fullmatch(r"\d+\.0", texto):  # número lido do Excel como float
        texto = texto[:-2]
    return re.sub(r"\D", "", texto)


def normalizar_cpf(valor) -> str:
    d = so_digitos(valor)
    return d.zfill(11) if 0 < len(d) < 11 else d


def normalizar_cnpj(valor) -> str:
    d = so_digitos(valor)
    return d.zfill(14) if 0 < len(d) < 14 else d


def cpf_valido(valor) -> bool:
    cpf = normalizar_cpf(valor)
    if len(cpf) != 11 or cpf == cpf[0] * 11:
        return False
    for tamanho in (9, 10):
        soma = sum(int(cpf[i]) * (tamanho + 1 - i) for i in range(tamanho))
        digito = (soma * 10) % 11 % 10
        if digito != int(cpf[tamanho]):
            return False
    return True


def cnpj_valido(valor) -> bool:
    cnpj = normalizar_cnpj(valor)
    if len(cnpj) != 14 or cnpj == cnpj[0] * 14:
        return False
    pesos1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    pesos2 = [6] + pesos1
    for pesos, pos in ((pesos1, 12), (pesos2, 13)):
        soma = sum(int(cnpj[i]) * pesos[i] for i in range(len(pesos)))
        resto = soma % 11
        digito = 0 if resto < 2 else 11 - resto
        if digito != int(cnpj[pos]):
            return False
    return True


def formatar_cpf(valor) -> str:
    c = normalizar_cpf(valor)
    return f"{c[:3]}.{c[3:6]}.{c[6:9]}-{c[9:]}" if len(c) == 11 else str(valor or "")


def mascarar_cpf(valor) -> str:
    c = normalizar_cpf(valor)
    return f"***.{c[3:6]}.{c[6:9]}-**" if len(c) == 11 else (str(valor) if valor else "")


def formatar_cnpj(valor) -> str:
    c = normalizar_cnpj(valor)
    if len(c) != 14:
        return str(valor or "")
    return f"{c[:2]}.{c[2:5]}.{c[5:8]}/{c[8:12]}-{c[12:]}"


def formatar_telefone(valor) -> str:
    d = so_digitos(valor)
    if d.startswith("55") and len(d) in (12, 13):
        d = d[2:]
    if len(d) == 11:
        return f"({d[:2]}) {d[2:7]}-{d[7:]}"
    if len(d) == 10:
        return f"({d[:2]}) {d[2:6]}-{d[6:]}"
    return str(valor or "")


def telefone_valido(valor) -> bool:
    d = so_digitos(valor)
    if d.startswith("55") and len(d) in (12, 13):
        d = d[2:]
    return len(d) in (10, 11)


def sem_acento(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()


def normalizar_nome(nome) -> str:
    partes = re.sub(r"\s+", " ", str(nome or "")).strip().split(" ")
    saida = []
    for i, p in enumerate(partes):
        baixo = p.lower()
        saida.append(baixo if (i > 0 and baixo in PARTICULAS) else baixo.capitalize())
    return " ".join(x for x in saida if x)


def tokens_nome(nome) -> list[str]:
    texto = sem_acento(str(nome or "")).lower()
    return [t for t in re.findall(r"[a-z]+", texto) if t not in PARTICULAS]


def candidatos_login(nome) -> list[str]:
    """Ordem observada na base SULTS: primeiro.ultimo → primeiro_penultimo.ultimo → primeiro.segundo.ultimo."""
    t = tokens_nome(nome)
    if not t:
        return []
    if len(t) == 1:
        return [t[0]]
    cands = [f"{t[0]}.{t[-1]}"]
    if len(t) >= 3:
        cands.append(f"{t[0]}_{t[-2]}.{t[-1]}")
        cands.append(f"{t[0]}.{t[1]}.{t[-1]}")
    # remove duplicados mantendo a ordem
    return list(dict.fromkeys(cands))


def sugerir_login(nome, logins_existentes: set[str]) -> tuple[str, list[str]]:
    """Devolve (login sugerido, candidatos já ocupados)."""
    ocupados = []
    cands = candidatos_login(nome)
    for c in cands:
        if c in logins_existentes:
            ocupados.append(c)
        else:
            return c, ocupados
    if not cands:
        return "", ocupados
    base = cands[0]
    n = 2
    while f"{base}{n}" in logins_existentes:
        n += 1
    return f"{base}{n}", ocupados
