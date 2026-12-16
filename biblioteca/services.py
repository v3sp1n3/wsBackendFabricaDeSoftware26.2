import re
import unicodedata
from datetime import date
from urllib.parse import urlparse

import requests


GUTENDEX_URL = "https://gutendex.com/books/"
GUTENDEX_TIMEOUT = 10
MIME_TYPES_PRIORITARIOS = (
    "application/epub+zip",
    "text/plain; charset=utf-8",
    "text/plain",
)


def _normalizar(valor):
    valor = unicodedata.normalize("NFKD", valor or "")
    valor = "".join(
        caractere
        for caractere in valor
        if not unicodedata.combining(caractere)
    )
    return " ".join(re.findall(r"[a-z0-9]+", valor.casefold()))


def _normalizar_nome_autor(nome):
    # Catálogos bibliográficos frequentemente usam "Sobrenome, Nome".
    if "," in (nome or ""):
        sobrenome, nome_proprio = nome.split(",", 1)
        nome = f"{nome_proprio} {sobrenome}"
    return set(_normalizar(nome).split())


def _autor_corresponde(autor_local, autores_externos):
    if not autor_local or not autores_externos:
        return False

    palavras_locais = _normalizar_nome_autor(autor_local)
    return any(
        palavras_locais == _normalizar_nome_autor(autor.get("name", ""))
        for autor in autores_externos
    )


def _esta_em_dominio_publico_no_brasil(livro_externo):
    # A Gutendex informa o status de copyright nos Estados Unidos.
    # No Brasil, a regra geral é 70 anos contados de 1º de janeiro
    # seguinte à morte do autor. Por segurança, também verificamos
    # autores e tradutores informados no registro.
    if livro_externo.get("copyright") is not False:
        return False

    pessoas = livro_externo.get("authors") or []
    pessoas += livro_externo.get("translators") or []
    if not pessoas:
        return False

    ano_limite = date.today().year - 71
    return all(
        pessoa.get("death_year") is not None
        and pessoa["death_year"] <= ano_limite
        for pessoa in pessoas
    )


def _url_de_download_segura(url):
    if not url:
        return False

    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return (
        parsed.scheme == "https"
        and (host == "gutenberg.org" or host.endswith(".gutenberg.org"))
    )


def _escolher_formato(formats):
    for mime_type in MIME_TYPES_PRIORITARIOS:
        url = formats.get(mime_type)
        if _url_de_download_segura(url):
            return url

    # Algumas edições informam o charset no tipo MIME.
    for mime_type, url in formats.items():
        if mime_type.startswith("application/epub+zip") and _url_de_download_segura(url):
            return url

    return None


def obter_urls_edicao(livro):
    """Retorna URLs seguras de leitura HTML e download para uma edição elegível."""
    resposta = requests.get(
        GUTENDEX_URL,
        params={"search": f"{livro.titulo} {livro.autor.nome}"},
        timeout=GUTENDEX_TIMEOUT,
    )
    resposta.raise_for_status()
    resultados = resposta.json().get("results", [])

    titulo_local = _normalizar(livro.titulo)
    for resultado in resultados:
        if _normalizar(resultado.get("title", "")) != titulo_local:
            continue
        if not _autor_corresponde(livro.autor.nome, resultado.get("authors", [])):
            continue
        if not _esta_em_dominio_publico_no_brasil(resultado):
            continue

        formatos = resultado.get("formats", {})
        url_download = _escolher_formato(formatos)
        url_visualizacao = next(
            (
                url
                for mime_type, url in formatos.items()
                if mime_type.lower().startswith("text/html")
                and _url_de_download_segura(url)
            ),
            None,
        )
        if url_download or url_visualizacao:
            return {
                "download": url_download,
                "visualizacao": url_visualizacao,
            }

    return None


def obter_url_download(livro):
    """Mantém compatibilidade com chamadas que precisam apenas do download."""
    edicao = obter_urls_edicao(livro)
    return edicao.get("download") if edicao else None
