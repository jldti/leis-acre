"""Gera o site leis.cidadaosolar.com.br a partir do clone de github.com/ctresb/leis.

Uso:  python -I montar.py [caminho-do-clone]   (padrão: ../leis)
Saída: site/  (index.html, sobre.html, dados/*.json(.gz), uma página por norma)
"""
import gzip
import html
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date

import markdown
import yaml

AQUI = os.path.dirname(os.path.abspath(__file__))
CLONE = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(AQUI, '..', 'leis'))
# Caminhos podem vir do ambiente (usado por ops/atualizar.sh na VPS); sem as variáveis, o comportamento é o de sempre.
SAIDA = os.path.abspath(os.environ.get('LEIS_SAIDA') or os.path.join(AQUI, 'site'))
PASTAS = ['estaduais/AC', 'municipais/AC']
# saída de converter_legis.py (legis.ac.gov.br, texto compilado)
LEGIS_MD = os.path.abspath(os.environ.get('LEIS_LEGIS_MD') or os.path.join(AQUI, 'legis-md'))
MODELO = os.path.abspath(os.environ.get('LEIS_MODELO') or os.path.join(AQUI, 'modelo'))
REPO = 'https://github.com/ctresb/leis'

MUNICIPIOS = {'rio-branco': 'Rio Branco', 'acrelandia': 'Acrelândia'}
TIPO_CANON = {
    'lei ordinária': 'Lei Ordinária', 'lei complementar': 'Lei Complementar',
    'resolução': 'Resolução', 'emenda constitucional': 'Emenda Constitucional',
    'constituição estadual': 'Constituição Estadual', 'regimento interno': 'Regimento Interno',
    'lei orgânica': 'Lei Orgânica',
}

MD = markdown.Markdown(extensions=['tables', 'sane_lists'])


def ler(caminho):
    t = open(caminho, encoding='utf-8').read().replace('\r\n', '\n')
    if not t.startswith('---\n'):
        return {}, t
    fim = t.index('\n---\n', 4)
    meta = yaml.safe_load(t[4:fim]) or {}
    return meta, t[fim + 5:]


def sanear(h):
    # Os textos vêm de fontes oficiais, mas o HTML embutido passa pelo markdown cru.
    h = re.sub(r'<(script|style|iframe|object|embed)\b.*?</\1\s*>', '', h, flags=re.S | re.I)
    h = re.sub(r'<(script|style|iframe|object|embed|link|meta)\b[^>]*>', '', h, flags=re.I)
    h = re.sub(r'\son\w+\s*=\s*("[^"]*"|\'[^\']*\'|[^\s>]+)', '', h, flags=re.I)
    h = re.sub(r'(href|src)\s*=\s*(["\']?)\s*javascript:', r'\1=\2#', h, flags=re.I)
    return h


def texto_plano(corpo):
    s = re.sub(r'<[^>]+>', ' ', corpo)
    s = re.sub(r'[*_`#>|]+', ' ', s)
    s = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', s)
    return re.sub(r'\s+', ' ', s).strip()


def ementa_de(meta, corpo):
    e = str(meta.get('ementa') or '').strip()
    if not e:
        # Municipais trazem a ementa como primeiro parágrafo entre aspas, logo após o título.
        m = re.search(r'^\s*#[^\n]*\n+\s*"([^\n]+)"\s*$', corpo, re.M)
        if m:
            e = m.group(1)
    e = e.strip().strip('"').strip()
    return re.sub(r'\s+', ' ', e)


def data_iso(v):
    if isinstance(v, date):
        return v.isoformat()
    return str(v or '')[:10]


def data_br(iso):
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}', iso):
        a, m, d = iso.split('-')
        return f'{d}/{m}/{a}'
    return iso or 's/d'


def esc(s):
    return html.escape(str(s or ''), quote=True)


CABECA = '''<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{titulo}</title>
<meta name="description" content="{descricao}">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='7' fill='%231f5f4a'/%3E%3Ctext x='16' y='22' text-anchor='middle' font-family='Georgia,serif' font-size='17' font-weight='700' fill='%23f4c95d'%3E%C2%A7%3C/text%3E%3C/svg%3E">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Source+Serif+4:opsz,wght@8..60,400;8..60,600;8..60,700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{raiz}estilo.css">
</head>
<body>
<header class="topo">
  <div class="topo-in">
    <a class="marca" href="{raiz}index.html"><span class="selo">§</span><span><b>Leis do Acre</b><small>Cidadão Solar</small></span></a>
    <nav><a href="{raiz}index.html">Buscar</a><a href="{raiz}sobre.html">Sobre</a></nav>
  </div>
</header>
'''

if os.environ.get('LEIS_NOVIDADES') == '1':
    # ops/atualizar.sh publica novidades.html; só então o menu ganha o link.
    CABECA = CABECA.replace('<a href="{raiz}sobre.html">Sobre</a>',
                            '<a href="{raiz}novidades.html">Novidades</a><a href="{raiz}sobre.html">Sobre</a>')

RODAPE = '''<footer class="rodape">
  <div class="rodape-in">
    <p>Textos convertidos automaticamente de fontes oficiais (Assembleia Legislativa do Acre, Casa Civil, Câmaras Municipais) pelo projeto
    <a href="{repo}">ctresb/leis</a>, licença MIT. Caráter informativo: <b>não substitui o Diário Oficial</b>. Confira sempre a fonte oficial antes de citar.</p>
    <p class="mudo">Acervo de {gerado}.</p>
  </div>
</footer>
</body>
</html>
'''


def pagina_norma(meta, corpo, rel_md, info, raiz, fonte, original):
    corpo_sem_h1 = re.sub(r'^\s*#[^\n]*\n', '', corpo, count=1)
    if info['esfera'] != 'Estadual' and info['ementa']:
        corpo_sem_h1 = re.sub(r'^\s*"[^\n]+"\s*\n', '', corpo_sem_h1, count=1)
    MD.reset()
    conteudo = sanear(MD.convert(corpo_sem_h1))

    linhas = [('Tipo', esc(info['tipo'])),
              ('Esfera', esc(info['esfera'] if info['esfera'] == 'Estadual' else f"Municipal · {info['esfera']}")),
              ('Data', esc(data_br(info['data'])))]
    if meta.get('numero'):
        linhas.append(('Número', esc(meta['numero'])))
    if meta.get('versao_texto'):
        linhas.append(('Versão do texto', esc(meta['versao_texto'])))
    if meta.get('revogada'):
        linhas.append(('Revogada', esc(meta['revogada'])))
    fichas = ''.join(f'<div{" class=\"largo\"" if len(v) > 60 else ""}><dt>{k}</dt><dd>{v}</dd></div>' for k, v in linhas)

    links = []
    if meta.get('fonte'):
        links.append(f'<a class="btn" href="{esc(meta["fonte"])}" rel="noopener" target="_blank">Fonte oficial ↗</a>')
    if meta.get('arquivo'):
        links.append(f'<a class="btn" href="{esc(meta["arquivo"])}" rel="noopener" target="_blank">PDF original ↗</a>')
    if original:
        pagina_ocr, pdf = original
        if pdf:
            links.append(f'<a class="btn" href="{esc(pdf)}" rel="noopener" target="_blank">PDF da publicação original ↗</a>')
        links.append(f'<a class="btn sec" href="{esc(pagina_ocr)}">Texto original (OCR, Assembleia)</a>')
    if fonte != 'legis':
        links.append(f'<a class="btn sec" href="{REPO}/blob/main/{esc(rel_md)}" rel="noopener" target="_blank">Markdown no GitHub ↗</a>')

    aviso = ''
    if info['ocr']:
        aviso = ('<p class="aviso"><b>Texto obtido por OCR</b> a partir de PDF escaneado: pode conter erros de leitura '
                 '(números, acentos, palavras coladas). Para citar, use o PDF original.</p>')

    ementa = f'<p class="ementa">{esc(info["ementa"])}</p>' if info['ementa'] else ''
    return (CABECA.format(titulo=esc(info['titulo']) + ' · Leis do Acre', descricao=esc(info['ementa'][:300]), raiz=raiz)
            + f'''<main class="norma">
  <a class="voltar" href="{raiz}index.html">← Voltar à busca</a>
  <h1>{esc(info['titulo'])}</h1>
  {ementa}
  <dl class="fichas">{fichas}</dl>
  <div class="acoes">{''.join(links)}</div>
  {aviso}
  <article class="texto">{conteudo}</article>
</main>
''' + RODAPE.format(repo=REPO, gerado=GERADO))


def ler_arvore(raiz_fs, prefixo_rel, fonte):
    for dirpath, _, arquivos in os.walk(raiz_fs):
        for nome in sorted(arquivos):
            if not nome.endswith('.md'):
                continue
            cam = os.path.join(dirpath, nome)
            rel_md = (prefixo_rel + os.path.relpath(cam, raiz_fs if prefixo_rel else CLONE)).replace('\\', '/')
            meta, corpo = ler(cam)
            partes = rel_md.split('/')
            esfera = 'Estadual' if partes[0] == 'estaduais' else MUNICIPIOS.get(partes[2], partes[2].title())
            tipo = str(meta.get('tipo') or '').strip()
            tipo = TIPO_CANON.get(tipo.lower(), tipo or 'Outro')
            yield {
                'meta': meta, 'corpo': corpo, 'rel_md': rel_md, 'fonte': fonte, 'original': None, 'oculto': False,
                'info': {
                    'titulo': str(meta.get('titulo') or nome[:-3]),
                    'tipo': tipo,
                    'esfera': esfera,
                    'data': data_iso(meta.get('data')),
                    'ementa': ementa_de(meta, corpo),
                    'ocr': 'OCR' in corpo[:600],
                },
            }


def numeros_sapl(r):
    """Números candidatos de uma norma do SAPL: o do cadastro e o impresso no texto (divergem em 2007–2009)."""
    nums = {str(r['meta'].get('numero') or '').replace('.', '')}
    corpo = re.sub(r'^\s*#[^\n]*\n', '', r['corpo'].split('\n---\n', 1)[-1])[:3000]
    m = re.search(r'\b(?:LEI|EMENDA)\s+(?:COMPLEMENTAR\s+|CONSTITUCIONAL\s+|ORDIN.RIA\s+)?N\S{0,2}\s*(\d[\d.]*)', corpo, re.I)
    if m:
        nums.add(m.group(1).rstrip('.').replace('.', ''))
    return nums - {''}


def casar_duplicatas(regs):
    """Quando a mesma norma estadual vem do SAPL (OCR) e do LEGIS (compilado), o LEGIS fica no índice
    e a página do SAPL continua publicada como versão original, linkada a partir da do LEGIS."""
    legis = {}
    for r in regs:
        if r['fonte'] == 'legis':
            legis.setdefault((r['info']['tipo'], r['info']['data']), []).append(r)
    casadas = 0
    for r in regs:
        if r['fonte'] != 'sapl' or r['info']['esfera'] != 'Estadual':
            continue
        cands = legis.get((r['info']['tipo'], r['info']['data']), [])
        nums = numeros_sapl(r)
        alvo = [c for c in cands if str(c['meta'].get('numero') or '') in nums]
        if not alvo and len(cands) == 1:
            alvo = cands
        if len(alvo) == 1 and alvo[0]['original'] is None:
            alvo[0]['original'] = r
            r['oculto'] = True
            casadas += 1
    return casadas


def coletar():
    regs = []
    for base in PASTAS:
        regs += list(ler_arvore(os.path.join(CLONE, base), '', 'sapl' if base.startswith('estaduais') else 'municipal'))
    if os.path.isdir(LEGIS_MD):
        regs += list(ler_arvore(LEGIS_MD, 'estaduais/AC/legis/', 'legis'))
    casadas = casar_duplicatas(regs)

    itens, textos = [], []
    for r in regs:
        rel_html = r['rel_md'][:-3] + '.html'
        raiz = '../' * (rel_html.count('/'))
        destino = os.path.join(SAIDA, rel_html)
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        original = None
        if r['original']:
            o = r['original']
            original = (raiz + o['rel_md'][:-3] + '.html', o['meta'].get('arquivo'))
        with open(destino, 'w', encoding='utf-8', newline='\n') as f:
            f.write(pagina_norma(r['meta'], r['corpo'], r['rel_md'], r['info'], raiz, r['fonte'], original))
        if r['oculto']:
            continue
        info = r['info']
        itens.append([rel_html, info['titulo'], info['tipo'], info['esfera'], info['data'],
                      info['ementa'], 1 if info['ocr'] else 0])
        textos.append(texto_plano(re.sub(r'^\s*#[^\n]*\n', '', r['corpo'], count=1)))
    print(f'{len(regs)} páginas; {casadas} normas do SAPL casadas com o LEGIS (ficam como versão original)')
    # Mais recentes primeiro; o índice e os textos mantêm a mesma ordem.
    ordem = sorted(range(len(itens)), key=lambda i: itens[i][4], reverse=True)
    return [itens[i] for i in ordem], [textos[i] for i in ordem]


def commit_do_clone():
    try:
        return subprocess.check_output(['git', '-C', CLONE, 'log', '-1', '--format=%h|%cs'], text=True).strip().split('|')
    except Exception:
        return ['?', date.today().isoformat()]


def main():
    global GERADO
    h, d = commit_do_clone()
    GERADO = f'{data_br(d)} (commit {h} de ctresb/leis)'
    if os.path.isdir(SAIDA):
        shutil.rmtree(SAIDA)
    os.makedirs(os.path.join(SAIDA, 'dados'))
    itens, textos = coletar()

    with open(os.path.join(SAIDA, 'dados', 'indice.json'), 'w', encoding='utf-8') as f:
        json.dump({'gerado': GERADO, 'campos': ['url', 'titulo', 'tipo', 'esfera', 'data', 'ementa', 'ocr'],
                   'itens': itens}, f, ensure_ascii=False, separators=(',', ':'))
    with gzip.open(os.path.join(SAIDA, 'dados', 'textos.json.gz'), 'wt', encoding='utf-8', compresslevel=9) as f:
        json.dump(textos, f, ensure_ascii=False, separators=(',', ':'))

    for nome in ('index.html', 'sobre.html', 'estilo.css', 'busca.js'):
        conteudo = open(os.path.join(MODELO, nome), encoding='utf-8').read()
        if nome.endswith('.html'):
            conteudo = (conteudo.replace('{{CABECA}}', CABECA.format(
                titulo='Leis do Acre · Cidadão Solar',
                descricao='Constituição, leis e resoluções do Estado do Acre e leis municipais de Rio Branco, com busca no texto integral.',
                raiz=''))
                .replace('{{RODAPE}}', RODAPE.format(repo=REPO, gerado=GERADO)))
            conteudo = conteudo.replace('{{ESTATS}}', estatisticas(itens))
        with open(os.path.join(SAIDA, nome), 'w', encoding='utf-8', newline='\n') as f:
            f.write(conteudo)

    tam = sum(os.path.getsize(os.path.join(p, a)) for p, _, fs in os.walk(SAIDA) for a in fs)
    print(f'{len(itens)} normas · {tam / 1e6:.1f} MB em {SAIDA} · {GERADO}')


def estatisticas(itens):
    from collections import Counter
    por = Counter((i[3], i[2]) for i in itens)
    linhas = ''.join(f'<tr><td>{esc(e)}</td><td>{esc(t)}</td><td class="num">{n:,}</td></tr>'.replace(',', '.')
                     for (e, t), n in sorted(por.items(), key=lambda x: (x[0][0] != 'Estadual', -x[1])))
    ocr = sum(i[6] for i in itens)
    return (f'<table class="estat"><thead><tr><th>Esfera</th><th>Tipo</th><th class="num">Normas</th></tr></thead>'
            f'<tbody>{linhas}</tbody><tfoot><tr><td colspan="2">Total</td><td class="num">{len(itens):,}</td></tr></tfoot></table>'
            .replace(f'{len(itens):,}', f'{len(itens):,}'.replace(',', '.'))
            + f'<p>{ocr:,} textos (≈{round(100 * ocr / len(itens))}%) vieram de OCR de PDF escaneado.</p>'.replace(',', '.'))


if __name__ == '__main__':
    main()
