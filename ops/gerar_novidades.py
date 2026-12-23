"""Gera dados/novidades.json e novidades.html no site recém-montado (antes da troca atômica).

Novidade = ato NOVO (URL que não existia no índice publicado) ou ALTERADO desde a última execução:
  * LEGIS: atos cujo texto compilado mudou (coleta-ultima.json de coletar_incremental.py);
  * ctresb/leis: arquivos .md modificados/renomeados entre o commit anterior e o atual (git diff --name-status);
  * ficha: título/ementa/data/tipo do índice mudaram.

Uso:
  python3 gerar_novidades.py --site NOVO_SITE --indice-anterior /var/www/leis-acre/dados/indice.json \
      [--coleta ESTADO/coleta-ultima.json] [--git-diff ARQ] [--historico ESTADO/novidades-historico.json]
Se houver mais de 400 atos novos de uma vez (ex.: primeira carga do LEGIS), marca carga_inicial=true:
o JSON traz tudo, a página mostra só os de data recente (--dias-carga, padrão 120).
"""
import argparse
import html
import json
import os
import re
from datetime import date, datetime, timedelta, timezone

LIMITE_CARGA = 400
MAX_HIST = 12


def esc(s):
    return html.escape(str(s or ''), quote=True)


def data_br(iso):
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}', iso or ''):
        a, m, d = iso.split('-')
        return f'{d}/{m}/{a}'
    return iso or 's/d'


def ler_indice(caminho):
    if not caminho or not os.path.exists(caminho):
        return {'gerado': '', 'itens': []}
    return json.load(open(caminho, encoding='utf-8'))


def chave_legis(url):
    m = re.search(r'/legis/([^/]+)/[^/]+/[^/]*-legis(\d+)\.html$', url)
    if not m:
        return None
    return ('ec-' if m.group(1) == 'emendas-constitucionais' else '') + m.group(2)


def urls_git(caminho):
    """Lê a saída de `git diff --name-status A B` -> {url: 'A'|'M'}."""
    out = {}
    if not caminho or not os.path.exists(caminho):
        return out
    for linha in open(caminho, encoding='utf-8', errors='replace'):
        partes = linha.rstrip('\n').split('\t')
        if len(partes) < 2:
            continue
        st, cam = partes[0][:1], partes[-1]
        if cam.endswith('.md') and st in 'AMRC':
            out[cam[:-3] + '.html'] = 'A' if st in 'AC' else 'M'
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--site', required=True)
    ap.add_argument('--indice-anterior', required=True)
    ap.add_argument('--coleta')
    ap.add_argument('--git-diff')
    ap.add_argument('--historico')
    ap.add_argument('--dias-carga', type=int, default=120)
    a = ap.parse_args()

    novo = ler_indice(os.path.join(a.site, 'dados', 'indice.json'))
    velho = ler_indice(a.indice_anterior)
    campos = novo.get('campos') or ['url', 'titulo', 'tipo', 'esfera', 'data', 'ementa', 'ocr']
    linhas_novas = {i[0]: i for i in novo['itens']}
    linhas_velhas = {i[0]: i for i in velho['itens']}
    por_chave = {}
    for url in linhas_novas:
        k = chave_legis(url)
        if k:
            por_chave[k] = url

    motivos = {}
    for url in linhas_novas:
        if url not in linhas_velhas:
            motivos[url] = ('novo', 'índice')
        elif linhas_novas[url][1:6] != linhas_velhas[url][1:6]:
            motivos[url] = ('alterado', 'ficha')
    if a.coleta and os.path.exists(a.coleta):
        col = json.load(open(a.coleta, encoding='utf-8'))
        for alt in col.get('alterados', []):
            url = por_chave.get(alt['chave'] if isinstance(alt, dict) else alt)
            if url and url in linhas_velhas:
                motivos[url] = ('alterado', 'LEGIS: texto compilado mudou')
    for url, st in urls_git(a.git_diff).items():
        if url in linhas_novas and url in linhas_velhas and url not in motivos:
            motivos[url] = ('alterado', 'ctresb/leis: arquivo modificado')

    itens = []
    for url, (motivo, origem) in motivos.items():
        d = dict(zip(campos, linhas_novas[url]))
        itens.append({'url': url, 'titulo': d.get('titulo', ''), 'ementa': d.get('ementa', ''),
                      'data': d.get('data', ''), 'tipo': d.get('tipo', ''), 'esfera': d.get('esfera', ''),
                      'motivo': motivo, 'origem': origem})
    itens.sort(key=lambda x: x['data'], reverse=True)
    n_novos = sum(1 for i in itens if i['motivo'] == 'novo')
    carga = not velho['itens'] or n_novos > LIMITE_CARGA
    agora = datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=-5)))  # America/Rio_Branco
    registro = {'gerado': agora.strftime('%Y-%m-%d %H:%M'), 'desde': velho.get('gerado', ''),
                'acervo': novo.get('gerado', ''), 'carga_inicial': carga,
                'contagem': {'novos': n_novos, 'alterados': len(itens) - n_novos, 'total_indice': len(novo['itens']),
                             'total_indice_anterior': len(velho['itens'])},
                'itens': itens}

    hist = []
    if a.historico and os.path.exists(a.historico):
        try:
            hist = json.load(open(a.historico, encoding='utf-8'))
        except ValueError:
            hist = []
    resumo_hist = [{k: h[k] for k in ('gerado', 'contagem', 'carga_inicial')} for h in hist]
    registro['execucoes_anteriores'] = resumo_hist
    with open(os.path.join(a.site, 'dados', 'novidades.json'), 'w', encoding='utf-8') as f:
        json.dump(registro, f, ensure_ascii=False, separators=(',', ':'))

    # Histórico guarda no máximo 300 itens por execução (a página mostra as últimas execuções).
    leve = dict(registro, itens=itens[:300])
    leve.pop('execucoes_anteriores', None)
    if a.historico:
        tmp = a.historico + '.novo'  # o atualizar.sh só promove depois do smoke
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(([leve] + hist)[:MAX_HIST], f, ensure_ascii=False)

    open(os.path.join(a.site, 'novidades.html'), 'w', encoding='utf-8', newline='\n').write(
        pagina(a.site, registro, hist, a.dias_carga))
    print(f'novidades: {n_novos} novos, {len(itens) - n_novos} alterados'
          + (' (carga inicial)' if carga else ''))


def lista_html(itens):
    if not itens:
        return '<p class="vazio">Nada novo nesta atualização.</p>'
    out = []
    for i in itens:
        selo = 'Novo' if i['motivo'] == 'novo' else 'Alterado'
        esfera = i['esfera'] if i['esfera'] == 'Estadual' else f"Municipal · {i['esfera']}"
        out.append(f'<li class="item"><a href="{esc(i["url"])}"><b>{esc(i["titulo"])}</b></a>'
                   f'<div class="meta"><span class="tag">{selo}</span> {esc(i["tipo"])} · {esc(esfera)} · {esc(data_br(i["data"]))}'
                   f'{" · " + esc(i["origem"]) if i["motivo"] != "novo" else ""}</div>'
                   f'<p class="ementa">{esc(i["ementa"])}</p></li>')
    return '<ul class="lista">' + ''.join(out) + '</ul>'


def pagina(site, reg, hist, dias_carga):
    # Cabeçalho e rodapé idênticos aos das demais páginas: recortados de sobre.html já gerado.
    sobre = open(os.path.join(site, 'sobre.html'), encoding='utf-8').read()
    cabeca = sobre[:sobre.index('<main')]
    cabeca = re.sub(r'<title>.*?</title>', '<title>Novidades · Leis do Acre</title>', cabeca, count=1, flags=re.S)
    cabeca = re.sub(r'(<meta name="description" content=")[^"]*', r'\1Atos novos e alterados na última atualização do acervo.',
                    cabeca, count=1)
    rodape = sobre[sobre.index('<footer'):]
    itens = reg['itens']
    nota = ''
    if reg['carga_inicial']:
        corte = (date.today() - timedelta(days=dias_carga)).isoformat()
        total = len(itens)
        itens = [i for i in itens if i['data'] >= corte]
        nota = (f'<p class="aviso">Esta atualização incorporou {total:,} atos de uma vez (carga inicial de uma fonte). '
                f'Abaixo, só os de data a partir de {data_br(corte)}; todos estão na busca.</p>').replace(',', '.')
    c = reg['contagem']
    anteriores = ''
    for h in hist[:6]:
        if h.get('carga_inicial'):
            continue
        anteriores += (f'<details><summary>Atualização de {esc(h["gerado"])}: {h["contagem"]["novos"]} novos, '
                       f'{h["contagem"]["alterados"]} alterados</summary>{lista_html(h.get("itens", []))}</details>')
    if anteriores:
        anteriores = '<h2>Atualizações anteriores</h2>' + anteriores
    return (cabeca + f'''<main class="sobre">
  <h1>Novidades</h1>
  <p>Atualização de <b>{esc(reg["gerado"])}</b> (horário do Acre): <b>{c["novos"]}</b> atos novos e <b>{c["alterados"]}</b> alterados
  desde a atualização anterior. O acervo é atualizado toda semana a partir do LEGIS (Casa Civil) e do projeto ctresb/leis.</p>
  <p class="mudo">“Alterado” quer dizer que o texto compilado ou a ficha mudou na fonte, em geral porque um ato posterior o modificou.
  Confira sempre o Diário Oficial.</p>
  {nota}
  {lista_html(itens)}
  {anteriores}
</main>
''' + rodape)


if __name__ == '__main__':
    main()
