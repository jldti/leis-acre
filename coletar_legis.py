"""Baixa o texto compilado de todos os atos do LEGIS (legis.ac.gov.br, Casa Civil do Acre).

Rode num servidor no Brasil: o portal costuma não responder a conexões de fora.
O certificado do portal é emitido só para legis.ac.gov.br e o servidor responde como www,
por isso a verificação TLS fica desligada (dados públicos, só leitura).

Uso: python3 coletar_legis.py DESTINO        (retomável: pula o que já foi baixado)
Saída: DESTINO/listagem.html, DESTINO/raw/<id>.html (compilado), DESTINO/raw/ec-<id>.html
"""
import os
import re
import ssl
import sys
import time
import urllib.request

BASE = 'https://legis.ac.gov.br/'
DESTINO = sys.argv[1] if len(sys.argv) > 1 else 'legis-raw'
PAUSA = 0.8
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE
HDR = {'User-Agent': 'Mozilla/5.0 (leis.cidadaosolar.com.br; coleta lenta de dados publicos)'}


def baixar(url, dados=None, tentativas=4):
    for n in range(tentativas):
        try:
            req = urllib.request.Request(url, data=dados, headers=HDR, method='POST' if dados is not None else 'GET')
            with urllib.request.urlopen(req, context=CTX, timeout=90) as r:
                return r.read()
        except Exception as e:
            espera = 5 * (n + 1) ** 2
            print(f'  erro {url}: {e}; nova tentativa em {espera}s', flush=True)
            time.sleep(espera)
    return None


def main():
    os.makedirs(os.path.join(DESTINO, 'raw'), exist_ok=True)
    lst = os.path.join(DESTINO, 'listagem.html')
    if not os.path.exists(lst) or time.time() - os.path.getmtime(lst) > 86400:
        corpo = baixar(BASE + 'principal/1', dados=b'')
        if not corpo:
            sys.exit('não consegui baixar a listagem')
        open(lst, 'wb').write(corpo)
    h = open(lst, encoding='utf-8', errors='replace').read()
    atos = sorted(set(int(i) for i in re.findall(r'detalhar/(\d+)"', h)), reverse=True)
    emendas = sorted(set(int(i) for i in re.findall(r'detalhar_emendas/(\d+)"', h)), reverse=True)
    alvos = [(f'{i}.html', f'{BASE}detalhar/{i}-0') for i in atos] + \
            [(f'ec-{i}.html', f'{BASE}detalhar_emendas/{i}') for i in emendas]
    feitos = falhas = 0
    for k, (nome, url) in enumerate(alvos, 1):
        caminho = os.path.join(DESTINO, 'raw', nome)
        if os.path.exists(caminho) and os.path.getsize(caminho) > 2000:
            continue
        corpo = baixar(url)
        if corpo and b'body-law' in corpo or (corpo and nome.startswith('ec-')):
            open(caminho, 'wb').write(corpo)
            feitos += 1
        else:
            falhas += 1
            with open(os.path.join(DESTINO, 'falhas.txt'), 'a') as f:
                f.write(f'{nome}\t{url}\n')
        if k % 100 == 0:
            print(f'{k}/{len(alvos)} baixados={feitos} falhas={falhas}', flush=True)
        time.sleep(PAUSA)
    print(f'FIM {len(alvos)} alvos, {feitos} novos, {falhas} falhas', flush=True)


if __name__ == '__main__':
    main()
