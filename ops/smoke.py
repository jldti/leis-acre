"""Smoke do site leis-acre. Sai != 0 na primeira falha.

Dois modos:
  --dir PASTA            serve PASTA num http.server em 127.0.0.1 (antes da troca: testa o que vai ao ar)
  --base URL [--resolve HOST:443:127.0.0.1]
                         usa curl contra o nginx (depois da troca). Sem -k: certificado inválido = falha.
Verifica: index.html 200 com "Leis do Acre"; dados/indice.json válido com itens >= anterior*(1-margem);
dados/textos.json.gz é gzip JSON com o mesmo número de itens (só em --dir); novidades.html 200 (se --novidades);
N páginas de norma sorteadas 200 com <article class="texto">.
"""
import argparse
import functools
import gzip
import http.server
import json
import os
import random
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request


def falha(msg):
    print(f'SMOKE FALHOU: {msg}', flush=True)
    sys.exit(1)


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument('--dir')
    g.add_argument('--base')
    ap.add_argument('--resolve')
    ap.add_argument('--anterior', type=int, default=0, help='nº de itens do índice publicado')
    ap.add_argument('--margem', type=float, default=0.02)
    ap.add_argument('--paginas', type=int, default=3)
    ap.add_argument('--novidades', action='store_true')
    a = ap.parse_args()

    if a.dir:
        h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=a.dir)
        h.log_message = lambda *x: None
        srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), h)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f'http://127.0.0.1:{srv.server_address[1]}/'

        def pegar(caminho):
            try:
                with urllib.request.urlopen(base + urllib.request.quote(caminho), timeout=30) as r:
                    return r.status, r.read()
            except urllib.error.HTTPError as e:
                return e.code, b''
    else:
        base = a.base.rstrip('/') + '/'

        def pegar(caminho):
            with tempfile.NamedTemporaryFile(delete=False) as t:
                destino = t.name
            cmd = ['curl', '-sS', '--max-time', '60', '-o', destino, '-w', '%{http_code}']
            if a.resolve:
                cmd += ['--resolve', a.resolve]
            p = subprocess.run(cmd + [base + urllib.request.quote(caminho)], capture_output=True, text=True)
            corpo = open(destino, 'rb').read()
            os.unlink(destino)
            if p.returncode:
                falha(f'curl {caminho}: {p.stderr.strip()}')
            return int(p.stdout or 0), corpo

    st, corpo = pegar('index.html')
    if st != 200 or 'Leis do Acre'.encode() not in corpo:
        falha(f'index.html -> {st}')
    st, corpo = pegar('dados/indice.json')
    if st != 200:
        falha(f'dados/indice.json -> {st}')
    try:
        itens = json.loads(corpo)['itens']
    except Exception as e:
        falha(f'indice.json inválido: {e}')
    minimo = int(a.anterior * (1 - a.margem))
    if len(itens) < max(minimo, 1):
        falha(f'indice.json tem {len(itens)} itens; mínimo {minimo} (anterior {a.anterior}, margem {a.margem:.0%})')
    if a.dir:
        try:
            textos = json.load(gzip.open(os.path.join(a.dir, 'dados', 'textos.json.gz'), 'rt', encoding='utf-8'))
        except Exception as e:
            falha(f'textos.json.gz inválido: {e}')
        if len(textos) != len(itens):
            falha(f'textos.json.gz tem {len(textos)} textos para {len(itens)} itens')
    if a.novidades:
        st, _ = pegar('novidades.html')
        if st != 200:
            falha(f'novidades.html -> {st}')
        st, corpo = pegar('dados/novidades.json')
        if st != 200:
            falha(f'dados/novidades.json -> {st}')
        json.loads(corpo)
    for item in random.sample(itens, min(a.paginas, len(itens))):
        st, corpo = pegar(item[0])
        if st != 200 or b'class="texto"' not in corpo:
            falha(f'{item[0]} -> {st}')
    print(f'smoke ok ({base}): {len(itens)} itens (anterior {a.anterior}), {a.paginas} páginas sorteadas', flush=True)


if __name__ == '__main__':
    main()
