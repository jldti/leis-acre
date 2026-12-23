(function () {
  'use strict';
  var $ = function (id) { return document.getElementById(id); };
  var POR_PAGINA = 50;

  // Dobra acentos e caixa sem mudar o comprimento, para que as posições
  // encontradas no texto dobrado valham no texto original (trechos e realces).
  var MAPA = { 'á':'a','à':'a','â':'a','ã':'a','ä':'a','é':'e','è':'e','ê':'e','ë':'e','í':'i','ì':'i','î':'i','ï':'i',
    'ó':'o','ò':'o','ô':'o','õ':'o','ö':'o','ú':'u','ù':'u','û':'u','ü':'u','ç':'c','ñ':'n','º':'o','ª':'a','°':'o' };
  function dobrar(s) {
    s = String(s || '');
    var b = s.toLowerCase();
    if (b.length !== s.length) b = s.split('').map(function (c) { var l = c.toLowerCase(); return l.length === 1 ? l : c; }).join('');
    return b.replace(/[áàâãäéèêëíìîïóòôõöúùûüçñºª°]/g, function (c) { return MAPA[c]; });
  }
  function escHtml(s) {
    return String(s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; });
  }
  function escRe(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }
  // "2151" também acha "2.151"; números curtos exigem fronteira para não casar dentro de outros.
  function regexTermo(t) {
    var corpo = /^\d+$/.test(t) ? t.split('').join('\\.?') : escRe(t);
    var borda = /^\d+$/.test(t) ? '(?<![\\d.])' : '';
    var fim = /^\d+$/.test(t) ? '(?![\\d]|\\.\\d)' : '';
    try { return new RegExp(borda + corpo + fim, 'g'); } catch (e) { return new RegExp(corpo + fim, 'g'); }
  }

  var CAMPOS, itens = [], chaves = [], textos = null, textosDobrados = null, carregandoTextos = null;
  var resultado = [], mostrados = 0, termos = [], regexes = [];
  var estado = { q: '', esfera: '', tipo: '', de: '', ate: '', integral: false };

  function dataBR(iso) {
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || '');
    return m ? m[3] + '/' + m[2] + '/' + m[1] : 's/d';
  }

  function realcar(texto) {
    if (!regexes.length || !texto) return escHtml(texto || '');
    var d = dobrar(texto), marcas = [];
    regexes.forEach(function (re) {
      re.lastIndex = 0; var m;
      while ((m = re.exec(d))) { marcas.push([m.index, m.index + m[0].length]); if (!m[0].length) re.lastIndex++; }
    });
    if (!marcas.length) return escHtml(texto);
    marcas.sort(function (a, b) { return a[0] - b[0]; });
    var saida = '', pos = 0;
    marcas.forEach(function (mk) {
      if (mk[0] < pos) return;
      saida += escHtml(texto.slice(pos, mk[0])) + '<mark>' + escHtml(texto.slice(mk[0], mk[1])) + '</mark>';
      pos = mk[1];
    });
    return saida + escHtml(texto.slice(pos));
  }

  function trecho(i) {
    if (!textos || !regexes.length) return '';
    var d = textosDobrados[i], re = regexes[0];
    re.lastIndex = 0;
    var m = re.exec(d);
    if (!m) return '';
    var ini = Math.max(0, m.index - 110), fim = Math.min(d.length, m.index + 190);
    return (ini > 0 ? '…' : '') + textos[i].slice(ini, fim).trim() + (fim < d.length ? '…' : '');
  }

  function casa(re, s) { re.lastIndex = 0; return re.test(s); }

  function filtrar() {
    termos = dobrar(estado.q).split(/[\s,;]+/).filter(function (t) { return t.length > 0; })
      .map(function (t) { return /^[\d.]+$/.test(t) ? t.replace(/\./g, '') : t; }).filter(Boolean);
    regexes = termos.map(regexTermo);
    var de = parseInt(estado.de, 10), ate = parseInt(estado.ate, 10);
    var usarTexto = estado.integral && textosDobrados;
    resultado = [];
    for (var i = 0; i < itens.length; i++) {
      var it = itens[i];
      if (estado.esfera && it[3] !== estado.esfera) continue;
      if (estado.tipo && it[2] !== estado.tipo) continue;
      var ano = parseInt(it[4], 10);
      if (de && !(ano >= de)) continue;
      if (ate && !(ano <= ate)) continue;
      var pontos = 0, ok = true, peloTexto = false;
      for (var k = 0; k < regexes.length; k++) {
        var re = regexes[k];
        if (casa(re, chaves[i].t)) pontos += 5;
        else if (casa(re, chaves[i].e)) pontos += 3;
        else if (usarTexto && casa(re, textosDobrados[i])) { pontos += 1; peloTexto = true; }
        else { ok = false; break; }
      }
      if (ok) resultado.push({ i: i, p: pontos, x: peloTexto });
    }
    if (regexes.length) resultado.sort(function (a, b) { return b.p - a.p || (itens[b.i][4] > itens[a.i][4] ? 1 : -1); });
    mostrados = 0;
    $('lista').innerHTML = '';
    renderizar();
    gravarUrl();
  }

  function renderizar() {
    var n = resultado.length, frag = document.createDocumentFragment();
    var ate = Math.min(n, mostrados + POR_PAGINA);
    for (var r = mostrados; r < ate; r++) {
      var it = itens[resultado[r].i];
      var a = document.createElement('a');
      a.className = 'item';
      a.href = it[0];
      var mun = it[3] !== 'Estadual';
      var html = '<div class="meta"><span class="tag' + (mun ? ' mun' : '') + '">' + escHtml(mun ? it[3] : 'Estadual') + '</span>' +
        '<span>' + escHtml(it[2]) + '</span><span>· ' + dataBR(it[4]) + '</span>' + (it[6] ? '<span>· OCR</span>' : '') + '</div>' +
        '<h2>' + realcar(it[1]) + '</h2>' + (it[5] ? '<p>' + realcar(it[5]) + '</p>' : '');
      if (resultado[r].x) { var t = trecho(resultado[r].i); if (t) html += '<p class="trecho">' + realcar(t) + '</p>'; }
      a.innerHTML = html;
      frag.appendChild(a);
    }
    $('lista').appendChild(frag);
    mostrados = ate;
    $('mais').hidden = mostrados >= n;
    $('mais').textContent = 'Mostrar mais (' + (n - mostrados).toLocaleString('pt-BR') + ' restantes)';
    var aviso = estado.q && !estado.integral ? ' Não achou? Marque “buscar dentro do texto integral”.' : '';
    $('resumo').innerHTML = '<b>' + n.toLocaleString('pt-BR') + '</b> ' + (n === 1 ? 'norma encontrada' : 'normas encontradas') +
      ' de ' + itens.length.toLocaleString('pt-BR') + '.' + escHtml(aviso);
    if (!n) $('lista').innerHTML = '<p class="vazio">Nenhuma norma com esses critérios.</p>';
  }

  function carregarTextos() {
    if (carregandoTextos) return carregandoTextos;
    $('estado-integral').textContent = 'baixando textos…';
    carregandoTextos = fetch('dados/textos.json.gz').then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      if (typeof DecompressionStream === 'undefined') throw new Error('navegador sem DecompressionStream');
      return new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).json();
    }).then(function (lista) {
      textos = lista;
      textosDobrados = lista.map(dobrar);
      $('estado-integral').textContent = 'texto integral pronto';
    }).catch(function (e) {
      carregandoTextos = null;
      $('integral').checked = false; estado.integral = false;
      $('estado-integral').textContent = 'não foi possível baixar os textos (' + e.message + ')';
    });
    return carregandoTextos;
  }

  function gravarUrl() {
    var p = new URLSearchParams();
    if (estado.q) p.set('q', estado.q);
    if (estado.esfera) p.set('esfera', estado.esfera);
    if (estado.tipo) p.set('tipo', estado.tipo);
    if (estado.de) p.set('de', estado.de);
    if (estado.ate) p.set('ate', estado.ate);
    if (estado.integral) p.set('texto', '1');
    var s = p.toString();
    history.replaceState(null, '', s ? '?' + s : location.pathname);
  }

  function lerUrl() {
    var p = new URLSearchParams(location.search);
    estado.q = p.get('q') || ''; estado.esfera = p.get('esfera') || ''; estado.tipo = p.get('tipo') || '';
    estado.de = p.get('de') || ''; estado.ate = p.get('ate') || ''; estado.integral = p.get('texto') === '1';
    $('q').value = estado.q; $('tipo').value = estado.tipo; $('de').value = estado.de; $('ate').value = estado.ate;
    $('integral').checked = estado.integral;
    marcarEsfera();
  }

  function marcarEsfera() {
    Array.prototype.forEach.call(document.querySelectorAll('[data-esfera]'), function (b) {
      b.setAttribute('aria-pressed', b.getAttribute('data-esfera') === estado.esfera ? 'true' : 'false');
    });
  }

  var espera;
  function aoDigitar() { clearTimeout(espera); espera = setTimeout(function () { estado.q = $('q').value.trim(); filtrar(); }, 180); }

  fetch('dados/indice.json').then(function (r) { return r.json(); }).then(function (d) {
    CAMPOS = d.campos; itens = d.itens;
    chaves = itens.map(function (it) {
      return { t: dobrar(it[1] + ' ' + it[2]).replace(/(\d)\.(?=\d{3}\b)/g, '$1'), e: dobrar(it[5]) };
    });
    var tipos = {};
    itens.forEach(function (it) { tipos[it[2]] = (tipos[it[2]] || 0) + 1; });
    Object.keys(tipos).sort(function (a, b) { return tipos[b] - tipos[a]; }).forEach(function (t) {
      var o = document.createElement('option'); o.value = t; o.textContent = t + ' (' + tipos[t].toLocaleString('pt-BR') + ')';
      $('tipo').appendChild(o);
    });
    lerUrl();
    if (estado.integral) carregarTextos().then(filtrar);
    filtrar();
  }).catch(function () { $('resumo').textContent = 'Não foi possível carregar o acervo. Recarregue a página.'; });

  $('q').addEventListener('input', aoDigitar);
  $('tipo').addEventListener('change', function () { estado.tipo = this.value; filtrar(); });
  $('de').addEventListener('change', function () { estado.de = this.value; filtrar(); });
  $('ate').addEventListener('change', function () { estado.ate = this.value; filtrar(); });
  $('esferas').addEventListener('click', function (e) {
    var b = e.target.closest('[data-esfera]'); if (!b) return;
    estado.esfera = b.getAttribute('data-esfera'); marcarEsfera(); filtrar();
  });
  $('integral').addEventListener('change', function () {
    estado.integral = this.checked;
    if (estado.integral && !textos) carregarTextos().then(filtrar); else filtrar();
  });
  $('limpar').addEventListener('click', function () {
    estado = { q: '', esfera: '', tipo: '', de: '', ate: '', integral: estado.integral };
    $('q').value = ''; $('tipo').value = ''; $('de').value = ''; $('ate').value = ''; marcarEsfera(); filtrar();
  });
  $('mais').addEventListener('click', renderizar);
})();
