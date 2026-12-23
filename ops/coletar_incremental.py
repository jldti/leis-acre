"""Coleta incremental do LEGIS (legis.ac.gov.br) para a atualização semanal do site.

Roda na VPS (o portal só responde de lá; TLS sem verificação: o certificado é emitido para
legis.ac.gov.br e o servidor responde como www — dados públicos, só leitura).

O portal não informa data de atualização nem na listagem nem na página do ato. O que existe:
  * a listagem (POST /principal/1) com todos os atos, ementa e data de publicação;
  * na página de cada ato, o quadro "Alterações" ("Modificado pelos Decretos nº ...") e o texto
    compilado em div#body-law, que a Casa Civil reescreve quando um ato posterior altera o anterior.

Critério (barato, ~400–600 requisições/semana, ~8 min com pausa de 0,8 s):
  1. NOVOS: IDs da listagem sem arquivo em raw/.
  2. RECENTES: os N maiores IDs (padrão 150). Atos recém-publicados costumam ser compilados depois.
  3. REFERIDOS: atos citados na ementa de atos novos/recentes que alteram, revogam, acrescentam,
     regulamentam etc. ("Altera o Decreto nº 7.734, de 6 de junho de 2014 ...") — casados pela
     tupla (tipo, número, ano) com o título da listagem. É o caso típico de compilado que muda.
  4. RODÍZIO: os K atos verificados há mais tempo (padrão 300). Com ~6.900 atos, o acervo inteiro
     é revisto em ~23 semanas e pega alterações que a ementa não denuncia.
Mudança = hash do texto visível a partir de div#body-law (tags, scripts e espaços removidos).
Só grava raw/<chave>.html quando é novo ou o hash mudou; o resto fica intacto.

Uso:  python3 coletar_incremental.py PASTA_COLETA PASTA_ESTADO [--recentes N] [--rodizio K] [--pausa S]
      PASTA_COLETA: listagem.html + raw/  (mesmo formato de coletar_legis.py / converter_legis.py)
      PASTA_ESTADO: legis-hashes.json (estado) e coleta-ultima.json (resultado desta execução)
Saída != 0 se a listagem falhar/encolher ou se mais de 20% dos downloads falharem.
"""
import argparse
import hashlib
import html
import json
import os
import re
import ssl
import sys
import time
import unicodedata
import urllib.request
from datetime import datetime, timezone

BASE = 'https://legis.ac.gov.br/'
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE
HDR = {'User-Agent': 'Mozilla/5.0 (leis.cidadaosolar.com.br; atualizacao semanal de dados publicos)'}
VERBOS = re.compile(r'\b(alter|revog|acrescent|modific|nova reda|inclu|suprim|regulament|prorrog|suspend|consolid|disciplin)', re.I)
REF = re.compile(r'\b(Lei Complementar|Lei|Decreto)\s+n\S{0,2}\s*(\d[\d.]*)\s*,?\s*de\s+[^;)]{0,40}?(\d{4})', re.I)
TITULO = re.compile(r'^\s*(Lei Complementar|Lei|Decreto|Emenda Constitucional)\s+n\S{0,2}\s*(\d[\d.]*).*?(\d{4})\s*$', re.I)


def agora():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def log(*a):
    print(*a, flush=True)


def baixar(url, dados=None, tentativas=3):
    for n in range(tentativas):
        try:
            req = urllib.request.Request(url, data=dados, headers=HDR, method='POST' if dados is not None else 'GET')
            with urllib.request.urlopen(req, context=CTX, timeout=90) as r:
                return r.read()
        except Exception as e:
            espera = 5 * (n + 1) ** 2
            log(f'  erro {url}: {e}; nova tentativa em {espera}s')
            time.sleep(espera)
    return None


def ler_listagem(bruto):
    """{chave: (titulo, ementa)}; chave = '<id>' ou 'ec-<id>' (mesma regra de converter_legis.py)."""
    h = bruto.decode('utf-8', errors='replace')
    padrao = re.compile(r'detalhar(_emendas)?/(\d+)">\s*([^<]+?)\s*</a>\s*(?:<small>([^<]*)</small>)?\s*</td>\s*'
                        r'(?:<td>[^<]*</td>\s*)?<td>(.*?)</td>', re.S)
    itens = {}
    for ec, i, titulo, _pub, ementa in padrao.findall(h):
        chave = ('ec-' if ec else '') + i
        if chave in itens:
            continue
        ementa = html.unescape(re.sub(r'<[^>]+>', ' ', ementa))
        ementa = re.sub(r'\s+', ' ', re.sub(r'^\s*Ementa\s*', '', ementa.strip())).strip()
        itens[chave] = (re.sub(r'\s+', ' ', html.unescape(titulo)).strip(), ementa)
    # IDs que aparecem só como link (sem a linha completa) também contam.
    for ec, i in re.findall(r'detalhar(_emendas)?/(\d+)"', h):
        itens.setdefault(('ec-' if ec else '') + i, ('', ''))
    return itens


def sem_acento(s):
    return ''.join(c for c in unicodedata.normalize('NFKD', s) if not unicodedata.combining(c)).lower()


def chave_norma(tipo, numero, ano):
    return (sem_acento(tipo).strip(), numero.replace('.', '').lstrip('0'), ano)


def indice_por_numero(itens):
    idx = {}
    for chave, (titulo, _) in itens.items():
        m = TITULO.match(titulo)
        if m:
            idx.setdefault(chave_norma(*m.groups()), []).append(chave)
    return idx


def referidos(chaves, itens, idx):
    """Atos citados nas ementas de 'chaves' que as alteram/revogam/regulamentam."""
    alvo = set()
    for c in chaves:
        ementa = itens.get(c, ('', ''))[1]
        if not VERBOS.search(ementa):
            continue
        for tipo, num, ano in REF.findall(ementa):
            for ref in idx.get(chave_norma(tipo, num, ano), []):
                if ref != c:
                    alvo.add(ref)
    return alvo


def impressao(bruto):
    """Hash do texto visível a partir de div#body-law (ignora cabeçalho, scripts e espaços)."""
    h = bruto.decode('utf-8', errors='replace')
    i = h.find('id="body-law"')
    if i < 0:
        i = h.find("id='body-law'")
    trecho = h[i:] if i >= 0 else h
    trecho = re.sub(r'<(script|style)\b.*?</\1\s*>', ' ', trecho, flags=re.S | re.I)
    trecho = re.sub(r'<!--.*?-->', ' ', trecho, flags=re.S)
    trecho = re.sub(r'<[^>]+>', ' ', trecho)
    trecho = re.sub(r'\b20\d\d Governo do Estado do Acre', ' ', html.unescape(trecho))  # ano do rodapé
    trecho = re.sub(r'\s+', '', trecho)
    return hashlib.sha256(trecho.encode('utf-8')).hexdigest()[:24]


def url_de(chave):
    return f'{BASE}detalhar_emendas/{chave[3:]}' if chave.startswith('ec-') else f'{BASE}detalhar/{chave}-0'


def valido(chave, bruto):
    return bool(bruto) and (b'body-law' in bruto or chave.startswith('ec-')) and len(bruto) > 2000


def gravar_json(caminho, obj):
    tmp = caminho + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, caminho)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('coleta')
    ap.add_argument('estado')
    ap.add_argument('--recentes', type=int, default=int(os.environ.get('LEGIS_RECENTES', 150)))
    ap.add_argument('--rodizio', type=int, default=int(os.environ.get('LEGIS_RODIZIO', 300)))
    ap.add_argument('--pausa', type=float, default=float(os.environ.get('LEGIS_PAUSA', 0.8)))
    ap.add_argument('--listagem-local', help='usa este arquivo como listagem nova (teste, sem rede)')
    ap.add_argument('--sem-rede', action='store_true', help='não baixa atos; só mostra o plano (teste)')
    a = ap.parse_args()

    raw_dir = os.path.join(a.coleta, 'raw')
    os.makedirs(raw_dir, exist_ok=True)
    os.makedirs(a.estado, exist_ok=True)
    est_arq = os.path.join(a.estado, 'legis-hashes.json')
    estado = json.load(open(est_arq, encoding='utf-8')) if os.path.exists(est_arq) else {}

    # 1) Listagem nova: só substitui a antiga se não encolheu (portal fora do ar devolve página curta).
    lst = os.path.join(a.coleta, 'listagem.html')
    antigos = ler_listagem(open(lst, 'rb').read()) if os.path.exists(lst) else {}
    if a.listagem_local:
        bruto = open(a.listagem_local, 'rb').read()
    else:
        bruto = baixar(BASE + 'principal/1', dados=b'')
    if not bruto:
        sys.exit('ERRO: não consegui baixar a listagem do LEGIS')
    itens = ler_listagem(bruto)
    if len(itens) < 0.97 * len(antigos):
        sys.exit(f'ERRO: listagem nova tem {len(itens)} atos, a anterior tinha {len(antigos)}; mantida a anterior')
    if not a.listagem_local or os.path.abspath(a.listagem_local) != os.path.abspath(lst):
        open(lst + '.tmp', 'wb').write(bruto)
        os.replace(lst + '.tmp', lst)
    log(f'listagem: {len(itens)} atos (antes {len(antigos)})')

    # Estado inicial: arquivos já baixados (coleta completa de coletar_legis.py) entram como linha de base,
    # sem contar como alterados.
    base = 0
    for nome in os.listdir(raw_dir):
        ch = nome[:-5]
        if nome.endswith('.html') and ch not in estado:
            estado[ch] = {'h': impressao(open(os.path.join(raw_dir, nome), 'rb').read()), 'v': '1970-01-01T00:00:00Z'}
            base += 1
    if base:
        log(f'linha de base: {base} atos já baixados registrados no estado')

    idx = indice_por_numero(itens)
    novos = sorted((c for c in itens if not os.path.exists(os.path.join(raw_dir, c + '.html'))),
                   key=lambda c: int(c.replace('ec-', '')), reverse=True)
    numericos = sorted((c for c in itens if not c.startswith('ec-')), key=int, reverse=True)
    recentes = [c for c in numericos[:a.recentes] if c not in novos]
    refs = sorted(referidos(set(novos) | set(recentes), itens, idx) - set(novos) - set(recentes))
    ja = set(novos) | set(recentes) | set(refs)
    rodizio = sorted((c for c in itens if c not in ja and c in estado), key=lambda c: estado[c].get('v', ''))[:a.rodizio]
    plano = [(c, 'novo') for c in novos] + [(c, 'recente') for c in recentes] + \
            [(c, 'referido') for c in refs] + [(c, 'rodizio') for c in rodizio]
    log(f'plano: {len(novos)} novos, {len(recentes)} recentes, {len(refs)} referidos por ementa, {len(rodizio)} em rodízio')

    res = {'inicio': agora(), 'novos': [], 'alterados': [], 'iguais': 0, 'falhas': [],
           'plano': {'novos': len(novos), 'recentes': len(recentes), 'referidos': refs, 'rodizio': len(rodizio)}}
    if a.sem_rede:
        res['fim'] = agora()
        gravar_json(os.path.join(a.estado, 'coleta-ultima.json'), res)
        gravar_json(est_arq, estado)
        log('sem rede: plano gravado, nada baixado')
        return

    for k, (c, motivo) in enumerate(plano, 1):
        bruto = baixar(url_de(c))
        if not valido(c, bruto):
            res['falhas'].append(c)
        else:
            h = impressao(bruto)
            ant = estado.get(c, {}).get('h')
            caminho = os.path.join(raw_dir, c + '.html')
            if ant is None or not os.path.exists(caminho):
                res['novos'].append(c)
            elif ant != h:
                res['alterados'].append({'chave': c, 'motivo': motivo})
            else:
                res['iguais'] += 1
            if ant != h or not os.path.exists(caminho):
                open(caminho + '.tmp', 'wb').write(bruto)
                os.replace(caminho + '.tmp', caminho)
            estado[c] = {'h': h, 'v': agora()}
        if k % 50 == 0:
            log(f'{k}/{len(plano)} novos={len(res["novos"])} alterados={len(res["alterados"])} falhas={len(res["falhas"])}')
            gravar_json(est_arq, estado)
        time.sleep(a.pausa)

    res['fim'] = agora()
    gravar_json(est_arq, estado)
    gravar_json(os.path.join(a.estado, 'coleta-ultima.json'), res)
    log(f'FIM: {len(plano)} verificados, {len(res["novos"])} novos, {len(res["alterados"])} alterados, '
        f'{res["iguais"]} iguais, {len(res["falhas"])} falhas')
    if plano and len(res['falhas']) > 0.2 * len(plano):
        sys.exit(f'ERRO: {len(res["falhas"])} de {len(plano)} downloads falharam (>20%)')


if __name__ == '__main__':
    main()
