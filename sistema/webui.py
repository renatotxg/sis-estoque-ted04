"""Componentes de apresentação. Todo texto vindo da loja é escapado ao renderizar."""

from html import escape
import re
from urllib.parse import quote


def esc(valor):
    return escape(str(valor), quote=True)


def titulo(texto):
    return f"<h2>{esc(texto)}</h2>"


def texto(texto):
    return f"<p>{esc(texto)}</p>"


def link(rotulo, tela):
    return f'<a class="link" href="/?tela={esc(tela)}">{esc(rotulo)}</a>'


def formulario(acao, conteudo, botao):
    return (f'<form method="post" action="/acao/{quote(acao, safe="")}">'
            f'{conteudo}<button type="submit">{esc(botao)}</button></form>')


def campo(nome, rotulo, valor="", tipo="text", obrigatorio=False):
    req = " required" if obrigatorio else ""
    step = ' step="any"' if tipo == "number" else ""
    return (f'<label>{esc(rotulo)}<input name="{esc(nome)}" type="{esc(tipo)}"'
            f' value="{esc(valor)}"{step}{req}></label>')


def escolha(nome, rotulo, opcoes, atual=""):
    partes = []
    for valor, legenda in opcoes.items():
        selecionado = " selected" if str(valor) == str(atual) else ""
        partes.append(f'<option value="{esc(valor)}"{selecionado}>{esc(legenda)}</option>')
    return f'<label>{esc(rotulo)}<select name="{esc(nome)}">{"".join(partes)}</select></label>'


def tabela(cabecalhos, linhas):
    th = "".join(f'<th scope="col">{esc(c)}</th>' for c in cabecalhos)
    corpo = "".join("<tr>" + "".join(f"<td>{esc(c)}</td>" for c in linha) + "</tr>"
                    for linha in linhas)
    if not corpo:
        return texto("Nenhum registro encontrado.")
    return f'<div class="tabela"><table><thead><tr>{th}</tr></thead><tbody>{corpo}</tbody></table></div>'


def alerta(texto, nivel="normal"):
    simbolo, rotulo = {
        "atencao": ("⚠", "Atenção"), "critico": ("!", "Crítico"),
        "erro": ("!", "Erro"), "normal": ("✓", "Normal"),
    }.get(nivel, ("•", "Informação"))
    return f'<p class="aviso {esc(nivel)}" role="status"><b>{simbolo} {rotulo}</b> · {esc(texto)}</p>'


def grupo(conteudo):
    return f'<section>{conteudo}</section>'


ESTILO = """
*{box-sizing:border-box} body{margin:0;background:#f3f5f1;color:#172e29;
font:1rem/1.5 system-ui,sans-serif} header{background:#153e36;color:white;
padding:1rem max(5%,calc((100% - 68rem)/2));display:flex;align-items:center;gap:1rem}
header h1{font-size:1.3rem;margin:0 auto 0 0} main{max-width:70rem;margin:auto;padding:1rem}
h2{line-height:1.2;margin:1.5rem 0 .8rem} section,form,.tabela{background:white;
border:1px solid #c9d5ce;border-radius:.5rem;padding:1rem;margin:.7rem 0}
header form{background:transparent;border:0;padding:0;margin:0}
label{display:inline-flex;flex-direction:column;vertical-align:top;font-weight:550;
margin:.3rem .8rem .6rem 0;max-width:100%} input,select,textarea,button{font:inherit;
padding:.45rem .65rem;border-radius:.3rem;border:1px solid #74857c;max-width:100%}
button,.link{cursor:pointer} button{background:#185044;color:white;border-color:#185044}
.link{display:inline-block;color:#114e43;font-weight:600;margin:.25rem .9rem .25rem 0}
.aviso{padding:.6rem .8rem;border-left:.35rem solid #498258;background:#e1f1e6}
.critico,.erro{border-color:#a82c31;background:#ffebeb}.atencao{border-color:#ae7714;background:#fff3ce}
.tabela{overflow:auto;padding:0} table{border-collapse:collapse;width:100%}td,th{
text-align:left;padding:.55rem .75rem;border-bottom:1px solid #dbe3dd}th{background:#e6efea}
:focus-visible{outline:3px solid #156fc3;outline-offset:2px}
@media(max-width:650px){main{padding:.75rem}header{padding:.8rem;flex-wrap:wrap}
label{width:100%;margin-right:0}button{min-height:44px}table{font-size:.94rem}}
"""


def documento(conteudo, usuario, token):
    sessao = ""
    if usuario:
        sessao = esc(usuario.nome) + formulario("sair", "", "Sair")
    pagina = (f'<!doctype html><html lang="pt-BR"><meta charset="utf-8">'
              f'<meta name="viewport" content="width=device-width,initial-scale=1">'
              f'<title>SIS Estoque · RM Store</title><style>{ESTILO}</style>'
              f'<header><h1>RM Store · SIS Estoque</h1>{sessao}</header>'
              f'<main>{conteudo}</main></html>')
    oculto = f'<input type="hidden" name="_csrf" value="{esc(token)}">'
    return re.sub(r'<form method="post"[^>]*>', lambda m: m.group() + oculto, pagina)
