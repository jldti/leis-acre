"""Converte a coleta do LEGIS (legis.ac.gov.br) em Markdown com cabeçalho YAML,
no mesmo formato do acervo ctresb/leis, para o montar.py publicar.

Uso:  python -I converter_legis.py PASTA_COLETA PASTA_SAIDA
      PASTA_COLETA tem listagem.html e raw/<id>.html (ver coletar_legis.py)
Saída: PASTA_SAIDA/<tipo>/<ano>/<slug>.md
"""
import html
import json
import os
import re
import sys
from datetime import date
from html.parser import HTMLParser

COLETA = sys.argv[1] if len(sys.argv) > 1 else 'legis-raw'
SAIDA = sys.argv[2] if len(sys.argv) > 2 else 'legis-md'
BASE = 'https://legis.ac.gov.br/'

TIPOS = {  # prefixo do título na listagem -> (tipo, pasta, slug)
    'Lei Complementar': ('Lei Complementar', 'leis-complementares', 'lei-complementar'),
    'Lei': ('Lei Ordinária', 'leis-ordinarias', 'lei-ordinaria'),
    'Decreto': ('Decreto', 'decretos', 'decreto'),
    'Emenda Constitucional': ('Emenda Constitucional', 'emendas-constitucionais', 'emenda-constitucional'),
}
BLOCOS = {'p', 'div', 'blockquote', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'li', 'tr'}
VAZIOS = {'br', 'img', 'hr', 'input', 'meta', 'link', 'col'}


def limpar(s):
    return re.sub(r'[ \t ]+', ' ', s)


class Corpo(HTMLParser):
    """Extrai div#body-law: parágrafos em Markdown, tabelas em HTML limpo,
    descartando o que o portal esconde (display:none = texto revogado no compilado)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.prof = 0          # profundidade dentro de body-law (0 = fora)
        self.oculto = []       # pilha de profundidades onde começou um display:none
        self.linhas = []
        self.atual = []
        self.tabela = None     # lista de linhas; cada linha lista de (tag, texto)
        self.celula = None
        self.link = None
        self.fim = False

    def _visivel(self):
        return not self.oculto

    def _fecha_par(self):
        t = limpar(''.join(self.atual)).strip()
        t = re.sub(r'\*\*\s*\*\*', '', t)
        # Markdown não aceita espaço colado por dentro do marcador: "**FAÇO SABER **que" → "**FAÇO SABER** que".
        t = re.sub(r'\*\*(\s*)([^*]+?)(\s*)\*\*', lambda m: f'{m.group(1)}**{m.group(2)}**{m.group(3)}', t)
        t = re.sub(r'(?<![*\s])\*(\s*)([^*]+?)(\s*)\*(?!\*)', lambda m: f'{m.group(1)}*{m.group(2)}*{m.group(3)}', t)
        t = limpar(t).strip()
        if t and t not in ('**', '*'):
            self.linhas.append(t)
        self.atual = []

    def _alvo(self):
        return self.celula if self.celula is not None else self.atual

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if self.fim:
            return
        if self.prof == 0:
            if tag == 'div' and a.get('id') == 'body-law':
                self.prof = 1
            return
        if tag not in VAZIOS:
            self.prof += 1
        if 'display: none' in (a.get('style') or '').replace('display:none', 'display: none') and tag not in VAZIOS:
            self.oculto.append(self.prof)
        if not self._visivel():
            return
        if tag == 'table':
            self._fecha_par()
            self.tabela = []
        elif tag == 'tr' and self.tabela is not None:
            self.tabela.append([])
        elif tag in ('td', 'th') and self.tabela is not None:
            self.celula = []
            if not self.tabela:
                self.tabela.append([])
            self.tabela[-1].append([tag, self.celula, a.get('colspan'), a.get('rowspan')])
        elif tag == 'br':
            self._alvo().append('\n' if self.celula is None else ' ')
        elif tag in ('strong', 'b'):
            self._alvo().append('**')
        elif tag in ('em', 'i'):
            self._alvo().append('*')
        elif tag == 'a' and a.get('href', '').startswith('http'):
            self.link = a['href']
            self._alvo().append('[')
        elif tag in BLOCOS and self.tabela is None:
            self._fecha_par()

    def handle_endtag(self, tag):
        if self.prof == 0 or self.fim:
            return
        if tag not in VAZIOS:
            if self.oculto and self.oculto[-1] == self.prof:
                self.oculto.pop()
                self.prof -= 1
                return
            self.prof -= 1
            if self.prof == 0:
                self._fecha_par()
                self.fim = True
                return
        if not self._visivel():
            return
        if tag in ('strong', 'b'):
            self._alvo().append('**')
        elif tag in ('em', 'i'):
            self._alvo().append('*')
        elif tag == 'a' and self.link:
            self._alvo().append(f']({self.link})')
            self.link = None
        elif tag in ('td', 'th'):
            self.celula = None
        elif tag == 'table' and self.tabela is not None:
            self.linhas.append(self._tabela_html(self.tabela))
            self.tabela = None
        elif tag in BLOCOS and self.tabela is None:
            self._fecha_par()

    def handle_data(self, data):
        if self.prof == 0 or self.fim or not self._visivel():
            return
        self._alvo().append(data.replace('\r', '').replace('\n', ' '))

    @staticmethod
    def _tabela_html(linhas):
        def cel(c):
            tag, partes, cs, rs = c
            txt = limpar(''.join(partes)).strip()
            txt = html.escape(txt.replace('**', '').replace('*', ''))
            extra = (f' colspan="{int(cs)}"' if cs and str(cs).isdigit() else '') + \
                    (f' rowspan="{int(rs)}"' if rs and str(rs).isdigit() else '')
            return f'<{tag}{extra}>{txt}</{tag}>'
        linhas = [l for l in linhas if any(limpar(''.join(c[1])).strip() for c in l)]
        if not linhas:
            return ''
        cheias = [limpar(''.join(c[1])).strip() for l in linhas for c in l if limpar(''.join(c[1])).strip()]
        if len(linhas) == 1 and len(cheias) == 1:
            # Tabela de layout (ementa recuada à direita): vira parágrafo citado.
            return '> ' + cheias[0]
        corpo = ''.join('<tr>' + ''.join(cel(c) for c in l) + '</tr>' for l in linhas)
        return f'<table><tbody>{corpo}</tbody></table>'


def listagem():
    h = open(os.path.join(COLETA, 'listagem.html'), encoding='utf-8', errors='replace').read()
    itens = {}
    # A listagem repete cada ato numa segunda tabela com uma coluna de tipo antes da ementa;
    # a coluna opcional cobre as duas formas e a primeira ocorrência prevalece.
    padrao = re.compile(r'detalhar(_emendas)?/(\d+)">\s*([^<]+?)\s*</a>\s*(?:<small>([^<]*)</small>)?\s*</td>\s*'
                        r'(?:<td>[^<]*</td>\s*)?<td>(.*?)</td>', re.S)
    for ec, i, titulo, pub, ementa in padrao.findall(h):
        chave = ('ec-' if ec else '') + i
        if chave in itens:
            continue
        ementa = html.unescape(re.sub(r'<[^>]+>', ' ', ementa))
        ementa = limpar(re.sub(r'^\s*Ementa\s*', '', ementa.strip())).strip()
        itens[chave] = (html.unescape(titulo).strip(), html.unescape(pub or '').strip(), ementa)
    return itens


def data_iso(br):
    m = re.search(r'(\d{2})/(\d{2})/(\d{4})', br or '')
    return f'{m.group(3)}-{m.group(2)}-{m.group(1)}' if m else ''


def yaml_str(s):
    return json.dumps(str(s or ''), ensure_ascii=False)


def main():
    itens = listagem()
    hoje = date.today().isoformat()
    feitos, vazios, sem_raw = 0, [], 0
    for chave, (titulo, pub, ementa) in itens.items():
        raw = os.path.join(COLETA, 'raw', f'{chave}.html')
        if not os.path.exists(raw):
            sem_raw += 1
            continue
        prefixo = re.sub(r'\s*n[º°o]\.?\s*.*$', '', titulo).strip()
        tipo, pasta, slug = TIPOS.get(prefixo, (prefixo, re.sub(r'\W+', '-', prefixo.lower()), re.sub(r'\W+', '-', prefixo.lower())))
        num = re.search(r'n[º°o]\.?\s*([\d.\-A-Za-z/]+?)\s*,', titulo)
        numero = num.group(1).replace('.', '') if num else ''
        data = data_iso(titulo)
        ano = data[:4] or 'sem-data'
        p = Corpo()
        p.feed(open(raw, encoding='utf-8', errors='replace').read())
        corpo = '\n\n'.join(p.linhas).strip()
        if len(corpo) < 40:
            vazios.append(chave)
        id_num = chave.replace('ec-', '')
        fonte = f'{BASE}detalhar_emendas/{id_num}' if chave.startswith('ec-') else f'{BASE}detalhar/{id_num}-0'
        meta = [
            '---',
            f'titulo: {yaml_str(titulo)}',
            'uf: "AC"',
            f'tipo: {yaml_str(tipo)}',
            f'numero: {yaml_str(numero)}',
            f'data: {yaml_str(data)}',
            f'ementa: {yaml_str(ementa)}',
            f'versao_texto: {yaml_str("compilado da Casa Civil (LEGIS); texto revogado oculto pelo portal foi omitido")}',
            f'publicacao: {yaml_str(pub)}',
            f'fonte: {yaml_str(fonte)}',
            f'baixado_em: {yaml_str(hoje)}',
            '---',
            f'# {titulo}',
            '',
        ]
        destino = os.path.join(SAIDA, pasta, ano)
        os.makedirs(destino, exist_ok=True)
        nome = f'{slug}-{numero or id_num}-{ano}-legis{id_num}.md'
        with open(os.path.join(destino, nome), 'w', encoding='utf-8', newline='\n') as f:
            f.write('\n'.join(meta) + '\n' + corpo + '\n')
        feitos += 1
    print(f'{feitos} convertidos, {sem_raw} ainda sem download, {len(vazios)} com corpo vazio: {vazios[:15]}')


if __name__ == '__main__':
    main()
