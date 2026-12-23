#!/usr/bin/env bash
# Atualização semanal de leis.cidadaosolar.com.br (roda na VPS via leis-acre-atualizar.timer).
#
# Etapas: (a) git pull do clone esparso ctresb/leis  (b) coleta incremental do LEGIS
#         (c) converter_legis.py  (d) montar.py em /var/www/leis-acre.novo  (e) novidades
#         (f) smoke do .novo  (g) troca atômica + smoke no nginx (rollback automático se falhar)
#         (h) promove estado, poda backups (mantém 2) e logs.
# Qualquer falha antes de (g) sai != 0 e NÃO toca no site publicado.
#
# Variáveis (todas com padrão; úteis para teste local):
#   LEIS_BASE=/opt/leis-acre  WEBROOT=/var/www/leis-acre  LOGDIR=/var/log/leis-acre
#   PY=(venv /opt/leis-venv se existir, senão python3)
#   SKIP_PULL=1  SKIP_COLETA=1          pula (a) / (b)
#   SMOKE_BASE=https://leis.cidadaosolar.com.br  SMOKE_RESOLVE=leis.cidadaosolar.com.br:443:127.0.0.1
#   SMOKE_BASE=""  -> smoke pós-troca é feito direto na pasta (sem nginx)
#   MANTER_BACKUPS=2  MANTER_LOGS=20  MARGEM=0.02
set -Eeuo pipefail

LEIS_BASE="${LEIS_BASE:-/opt/leis-acre}"
WEBROOT="${WEBROOT:-/var/www/leis-acre}"
LOGDIR="${LOGDIR:-/var/log/leis-acre}"
if [[ -z "${PY:-}" ]]; then
  if [[ -x /opt/leis-venv/bin/python ]]; then PY=/opt/leis-venv/bin/python; else PY=python3; fi
fi
APP="$LEIS_BASE/app"
CTRESB="$LEIS_BASE/ctresb"
LEGIS="$LEIS_BASE/legis-ac"
ESTADO="$LEIS_BASE/estado"
TRAB="$LEIS_BASE/trabalho"
NOVO="$WEBROOT.novo"
SMOKE_BASE="${SMOKE_BASE-https://leis.cidadaosolar.com.br}"
SMOKE_RESOLVE="${SMOKE_RESOLVE-leis.cidadaosolar.com.br:443:127.0.0.1}"
MANTER_BACKUPS="${MANTER_BACKUPS:-2}"
MANTER_LOGS="${MANTER_LOGS:-20}"
MARGEM="${MARGEM:-0.02}"
TS="$(date +%Y%m%d-%H%M%S)"

mkdir -p "$LOGDIR" "$ESTADO" "$TRAB"
LOG="$LOGDIR/atualizar-$TS.log"
exec > >(tee -a "$LOG") 2>&1

ETAPA="início"
TROCADO=0
falhou() {
  local rc=$?
  echo "[$(date '+%F %T')] FALHOU na etapa: $ETAPA (código $rc). Site publicado: $([[ $TROCADO == 1 ]] && echo 'ver rollback acima' || echo 'intocado')."
  exit "$rc"
}
trap falhou ERR
passo() { ETAPA="$1"; echo; echo "[$(date '+%F %T')] == $1"; }

# Uma execução por vez.
if command -v flock >/dev/null 2>&1; then
  exec 9>"$TRAB/.lock"
  flock -n 9 || { echo "outra atualização em andamento; saindo"; exit 75; }
fi

echo "leis-acre atualizar.sh $TS  base=$LEIS_BASE webroot=$WEBROOT py=$PY"
for d in "$APP" "$CTRESB" "$LEGIS"; do
  [[ -d "$d" ]] || { ETAPA="pré-requisitos"; echo "falta $d (rode instalar.sh)"; false; }
done
N_ANT=0
if [[ -f "$WEBROOT/dados/indice.json" ]]; then
  N_ANT="$("$PY" -c 'import json,sys; print(len(json.load(open(sys.argv[1],encoding="utf-8"))["itens"]))' "$WEBROOT/dados/indice.json")"
fi
echo "índice publicado: $N_ANT itens"

# (a) ctresb/leis -------------------------------------------------------------
passo "git pull ctresb/leis"
ANTES="$(git -C "$CTRESB" rev-parse HEAD)"
if [[ "${SKIP_PULL:-0}" != 1 ]]; then
  git -C "$CTRESB" pull --ff-only --quiet
fi
DEPOIS="$(git -C "$CTRESB" rev-parse HEAD)"
ULTIMO="$(cat "$ESTADO/ctresb-commit" 2>/dev/null || echo "$ANTES")"
git -C "$CTRESB" diff --name-status "$ULTIMO" "$DEPOIS" -- estaduais/AC municipais/AC > "$TRAB/git-diff.txt" || : > "$TRAB/git-diff.txt"
echo "commit ${ULTIMO:0:9} -> ${DEPOIS:0:9}; $(wc -l < "$TRAB/git-diff.txt") arquivos AC mudaram"

# (b) LEGIS -------------------------------------------------------------------
passo "coleta incremental LEGIS"
if [[ "${SKIP_COLETA:-0}" != 1 ]]; then
  "$PY" "$APP/ops/coletar_incremental.py" "$LEGIS" "$ESTADO"
else
  echo "pulada (SKIP_COLETA=1)"; rm -f "$ESTADO/coleta-ultima.json"
fi

# (c) LEGIS -> Markdown (em pasta nova; só vira a oficial depois da troca do site) ---
passo "converter_legis.py"
rm -rf "$TRAB/legis-md.novo"
"$PY" "$APP/converter_legis.py" "$LEGIS" "$TRAB/legis-md.novo"
N_MD_NOVO="$(find "$TRAB/legis-md.novo" -name '*.md' | wc -l)"
N_MD_ANT="$( [[ -d "$LEIS_BASE/legis-md" ]] && find "$LEIS_BASE/legis-md" -name '*.md' | wc -l || echo 0)"
echo "markdown LEGIS: $N_MD_NOVO (antes $N_MD_ANT)"
if (( N_MD_NOVO * 100 < N_MD_ANT * 97 )); then
  echo "conversão encolheu mais de 3%"; false
fi

# (d) montar o site em .novo -------------------------------------------------
passo "montar.py -> $NOVO"
rm -rf "$NOVO"
LEIS_SAIDA="$NOVO" LEIS_LEGIS_MD="$TRAB/legis-md.novo" LEIS_NOVIDADES=1 "$PY" "$APP/montar.py" "$CTRESB"

# (e) novidades --------------------------------------------------------------
passo "novidades"
"$PY" "$APP/ops/gerar_novidades.py" --site "$NOVO" --indice-anterior "$WEBROOT/dados/indice.json" \
  --coleta "$ESTADO/coleta-ultima.json" --git-diff "$TRAB/git-diff.txt" --historico "$ESTADO/novidades-historico.json"

# (f) smoke antes da troca ---------------------------------------------------
passo "smoke do .novo"
"$PY" "$APP/ops/smoke.py" --dir "$NOVO" --anterior "$N_ANT" --margem "$MARGEM" --paginas 3 --novidades
chmod -R a+rX "$NOVO"
chown -R root:root "$NOVO" 2>/dev/null || true

# (g) troca atômica ----------------------------------------------------------
passo "troca do site"
BACKUP="$WEBROOT.anterior-$TS"
if [[ -d "$WEBROOT" ]]; then mv "$WEBROOT" "$BACKUP"; fi
mv "$NOVO" "$WEBROOT"
TROCADO=1
echo "publicado; anterior em $BACKUP"

passo "smoke pós-troca"
if [[ -n "$SMOKE_BASE" ]]; then
  SMOKE_ARGS=(--base "$SMOKE_BASE")
  [[ -n "$SMOKE_RESOLVE" ]] && SMOKE_ARGS+=(--resolve "$SMOKE_RESOLVE")
else
  SMOKE_ARGS=(--dir "$WEBROOT")
fi
if ! "$PY" "$APP/ops/smoke.py" "${SMOKE_ARGS[@]}" --anterior "$N_ANT" --margem "$MARGEM" --paginas 3 --novidades; then
  echo "ROLLBACK: smoke pós-troca falhou; restaurando $BACKUP"
  rm -rf "$WEBROOT.falhou"
  mv "$WEBROOT" "$WEBROOT.falhou"
  [[ -d "$BACKUP" ]] && mv "$BACKUP" "$WEBROOT"
  ETAPA="smoke pós-troca (revertido; build com problema em $WEBROOT.falhou)"
  false
fi

# (h) promover estado e podar -------------------------------------------------
passo "promover estado e podar"
rm -rf "$LEIS_BASE/legis-md.anterior"
[[ -d "$LEIS_BASE/legis-md" ]] && mv "$LEIS_BASE/legis-md" "$LEIS_BASE/legis-md.anterior"
mv "$TRAB/legis-md.novo" "$LEIS_BASE/legis-md"
[[ -f "$ESTADO/novidades-historico.json.novo" ]] && mv "$ESTADO/novidades-historico.json.novo" "$ESTADO/novidades-historico.json"
echo "$DEPOIS" > "$ESTADO/ctresb-commit"
rm -rf "$WEBROOT.falhou"
# Backups: ordena pelo NOME (timestamp no nome), nunca por mtime; nunca toca no publicado.
mapfile -t BKS < <(ls -1d "$WEBROOT".anterior-* 2>/dev/null | sort -r)
for ((i = MANTER_BACKUPS; i < ${#BKS[@]}; i++)); do echo "removendo backup ${BKS[$i]}"; rm -rf -- "${BKS[$i]}"; done
mapfile -t LOGS < <(ls -1 "$LOGDIR"/atualizar-*.log 2>/dev/null | sort -r)
for ((i = MANTER_LOGS; i < ${#LOGS[@]}; i++)); do rm -f -- "${LOGS[$i]}"; done
ln -sfn "$LOG" "$LOGDIR/ultimo.log" 2>/dev/null || cp "$LOG" "$LOGDIR/ultimo.log"

ETAPA="fim"
echo "[$(date '+%F %T')] OK: site atualizado ($N_ANT -> $("$PY" -c 'import json,sys; print(len(json.load(open(sys.argv[1],encoding="utf-8"))["itens"]))' "$WEBROOT/dados/indice.json") itens)"
