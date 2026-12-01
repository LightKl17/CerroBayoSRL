/*
 * MODO SIN INTERNET
 * - Registra el service worker (pantallas guardadas en el celular).
 * - Envía los formularios con fetch. Si no hay señal, los guarda en una cola (IndexedDB)
 *   y los manda solos cuando vuelve la conexión. Cada envío tiene un código único, así el
 *   servidor no lo guarda dos veces.
 */
(function () {
  'use strict';
  var BD = 'cerrobayo-offline', TABLA = 'pendientes';
  var usuario = (document.body && document.body.dataset.usuario) || '';
  var enLogin = !!document.getElementById('paginaLogin');
  var sincronizando = false;

  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('/sw.js', {scope: '/'}).then(function () {
      if (enLogin) { enviarAlSW({tipo: 'borrar-paginas'}); return; }
      precargar();
    }).catch(function () {});
  }
  if (enLogin) return;

  function enviarAlSW(msg) {
    navigator.serviceWorker.ready.then(function (r) { if (r.active) r.active.postMessage(msg); });
  }

  // Guarda en el celular las pantallas del menú (una vez cada 6 horas, con señal)
  function precargar() {
    if (!navigator.onLine) return;
    var clave = 'precarga-' + usuario, ultima = 0;
    try { ultima = +localStorage.getItem(clave) || 0; } catch (e) {}
    if (Date.now() - ultima < 6 * 3600 * 1000) return;
    var urls = ['/dashboard'];
    document.querySelectorAll('#menuLateral a[href^="/"]').forEach(function (a) {
      var u = a.getAttribute('href');
      if (u && u !== '/logout' && urls.indexOf(u) < 0 && u.indexOf('exportar') < 0) urls.push(u);
    });
    setTimeout(function () { enviarAlSW({tipo: 'guardar-paginas', urls: urls}); }, 4000);
    try { localStorage.setItem(clave, String(Date.now())); } catch (e) {}
  }

  // ---------- IndexedDB ----------
  function abrir() {
    return new Promise(function (ok, mal) {
      var r = indexedDB.open(BD, 1);
      r.onupgradeneeded = function () { r.result.createObjectStore(TABLA, {keyPath: 'id'}); };
      r.onsuccess = function () { ok(r.result); };
      r.onerror = function () { mal(r.error); };
    });
  }
  function tx(modo, fn) {
    return abrir().then(function (db) {
      return new Promise(function (ok, mal) {
        var t = db.transaction(TABLA, modo), res = fn(t.objectStore(TABLA));
        t.oncomplete = function () { ok(res && res.result !== undefined ? res.result : res); };
        t.onerror = function () { mal(t.error); };
      });
    });
  }
  function guardar(item) { return tx('readwrite', function (s) { return s.put(item); }); }
  function borrar(id) { return tx('readwrite', function (s) { return s.delete(id); }); }
  function todos() {
    return tx('readonly', function (s) { return s.getAll(); }).then(function (l) {
      return (l || []).filter(function (x) { return x.usuario === usuario; })
                      .sort(function (a, b) { return a.creado - b.creado; });
    });
  }

  function nuevoId() {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
    return 'id-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 12);
  }

  function describir(form) {
    var modal = form.closest('.modal'), t = modal && modal.querySelector('.modal-title');
    var titulo = (t ? t.textContent : document.title.split('|')[0]).trim();
    var detalle = [];
    ['concepto', 'linea_descripcion', 'descripcion', 'cliente', 'proveedor', 'monto', 'fecha'].forEach(function (n) {
      var el = form.querySelector('[name="' + n + '"], [name="' + n + '[]"]');
      if (el && el.value && detalle.length < 3) detalle.push(el.value);
    });
    return {titulo: titulo || 'Registro', detalle: detalle.join(' · ')};
  }

  function entradas(form, boton) {
    var fd = new FormData(form), lista = [];
    if (boton && boton.name) fd.append(boton.name, boton.value);
    fd.forEach(function (v, k) {
      if (v instanceof Blob && !v.size && !v.name) return;    // campo de foto vacío: no se envía
      lista.push([k, v]);
    });
    return lista;
  }
  function aFormData(lista) {
    var fd = new FormData();
    lista.forEach(function (p) {
      if (p[1] instanceof Blob) fd.append(p[0], p[1], p[1].name || 'archivo'); else fd.append(p[0], p[1]);
    });
    return fd;
  }

  function enviar(item, modo) {
    var ctrl = window.AbortController ? new AbortController() : null;
    var reloj = setTimeout(function () { if (ctrl) ctrl.abort(); }, 45000);
    return fetch(item.url, {method: 'POST', body: aFormData(item.entradas), credentials: 'same-origin',
                            signal: ctrl ? ctrl.signal : undefined,
                            headers: {'X-Sincronizar': modo, 'X-Id-Envio': item.id}})
      .then(function (r) {
        clearTimeout(reloj);
        var tipo = r.headers.get('content-type') || '';
        if (tipo.indexOf('application/json') >= 0) return r.json();
        return r.text().then(function (html) {
          var res = r.headers.get('X-Resultado');
          return {html: html, ok: res === 'ok', resultado: res || (r.ok ? 'pagina' : 'error'),
                  mensaje: decodeURIComponent(r.headers.get('X-Mensaje') || '') || ('Respuesta ' + r.status), url: r.url};
        });
      }, function (e) { clearTimeout(reloj); throw e; });
  }

  // ---------- Envío de formularios ----------
  function excluido(form) {
    var accion = form.getAttribute('action') || location.pathname;
    return (form.method || '').toLowerCase() !== 'post' || form.dataset.soloOnline !== undefined ||
           /\/login|\/logout|\/eliminar|leer-foto|\/limpieza|exportar/.test(accion) || form.target === '_blank';
  }

  document.addEventListener('submit', function (e) {
    var form = e.target;
    if (e.defaultPrevented || !(form instanceof HTMLFormElement) || excluido(form) || !window.fetch || !window.indexedDB) return;
    if (!form.checkValidity()) return;
    e.preventDefault();
    var boton = e.submitter || form.querySelector('[type=submit]:focus');
    var info = describir(form);
    var item = {id: nuevoId(), url: form.action || location.href, entradas: entradas(form, boton), usuario: usuario,
                titulo: info.titulo, detalle: info.detalle, pagina: location.pathname + location.search,
                creado: Date.now(), estado: 'pendiente', mensaje: ''};
    var botones = form.querySelectorAll('[type=submit], button:not([type])');
    botones.forEach(function (b) { b.disabled = true; });

    function aCola(motivo) {
      return guardar(item).then(function () {
        botones.forEach(function (b) { b.disabled = false; });
        var m = form.closest('.modal');
        if (m && window.bootstrap) bootstrap.Modal.getOrCreateInstance(m).hide();
        form.reset();
        aviso('Sin señal: «' + item.titulo + '» quedó guardado en el celular. Se enviará solo cuando vuelva el internet.', 'warning');
        actualizarContador();
      }).catch(function () {
        botones.forEach(function (b) { b.disabled = false; });
        aviso('No hay señal y el celular no permitió guardar el registro. Anótalo y regístralo luego.', 'danger');
      });
    }

    if (!navigator.onLine) { aCola(); return; }
    enviar(item, 'vivo').then(function (r) {
      if (r.html !== undefined) {          // el servidor respondió con una pantalla
        document.open(); document.write(r.html); document.close();
        if (r.url) history.replaceState(null, '', r.url);
        return;
      }
      location.href = r.resultado === 'login' ? '/login' : (r.redirect || location.href);
    }).catch(function () { aCola(); });
  }, false);

  // ---------- Sincronizar la cola ----------
  function sincronizar() {
    if (sincronizando || !navigator.onLine || !window.indexedDB) return Promise.resolve();
    sincronizando = true;
    var enviados = 0;
    return todos().then(function (lista) {
      var pendientes = lista.filter(function (x) { return x.estado === 'pendiente'; });
      return pendientes.reduce(function (p, item) {
        return p.then(function (seguir) {
          if (seguir === false) return false;
          return enviar(item, 'cola').then(function (r) {
            if (r.resultado === 'login') {
              aviso('Hay registros guardados sin enviar. Inicia sesión otra vez para enviarlos.', 'warning');
              return false;
            }
            if (r.ok) { enviados++; return borrar(item.id).then(function () { return true; }); }
            item.estado = 'error'; item.mensaje = r.mensaje || 'No se pudo guardar.';
            return guardar(item).then(function () { return true; });
          }, function () { return false; });   // se cortó la señal: se intenta luego
        });
      }, Promise.resolve(true));
    }).then(function () {
      sincronizando = false;
      if (enviados) aviso('Se enviaron ' + enviados + ' registro(s) que estaban guardados en el celular. Actualiza la pantalla para verlos.', 'success');
      actualizarContador();
    }, function () { sincronizando = false; });
  }

  // ---------- Interfaz: aviso, contador y lista de pendientes ----------
  function aviso(texto, tipo) {
    var c = document.getElementById('avisosOffline');
    if (!c) {
      c = document.createElement('div'); c.id = 'avisosOffline';
      c.style.cssText = 'position:fixed;left:50%;transform:translateX(-50%);bottom:76px;z-index:2000;width:min(94vw,480px)';
      document.body.appendChild(c);
    }
    var d = document.createElement('div');
    d.className = 'alert alert-' + tipo + ' shadow alert-dismissible mb-2 small';
    d.textContent = texto;
    var x = document.createElement('button'); x.type = 'button'; x.className = 'btn-close'; x.onclick = function () { d.remove(); };
    d.appendChild(x); c.appendChild(d);
    setTimeout(function () { d.remove(); }, 9000);
  }

  function boton() {
    var b = document.getElementById('btnPendientes');
    if (b) return b;
    b = document.createElement('button');
    b.id = 'btnPendientes'; b.type = 'button';
    b.className = 'btn btn-warning fw-bold shadow d-none';
    b.style.cssText = 'position:fixed;right:14px;bottom:14px;z-index:1900;border-radius:24px';
    b.onclick = mostrarLista;
    document.body.appendChild(b);
    return b;
  }

  function actualizarContador() {
    if (!window.indexedDB) return;
    todos().then(function (l) {
      var b = boton(), err = l.filter(function (x) { return x.estado === 'error'; }).length;
      var sinSenal = !navigator.onLine;
      if (!l.length && !sinSenal) { b.classList.add('d-none'); return; }
      b.classList.remove('d-none');
      b.className = 'btn fw-bold shadow ' + (err ? 'btn-danger' : 'btn-warning');
      b.innerHTML = '';
      var i = document.createElement('i'); i.className = 'bi ' + (sinSenal ? 'bi-wifi-off' : 'bi-cloud-arrow-up') + ' me-1';
      b.appendChild(i);
      b.appendChild(document.createTextNode(sinSenal && !l.length ? 'Sin señal' :
        l.length + ' por enviar' + (err ? ' (' + err + ' con error)' : '')));
    }).catch(function () {});
  }

  function mostrarLista() {
    todos().then(function (l) {
      var m = document.getElementById('modalPendientes');
      if (!m) {
        m = document.createElement('div'); m.id = 'modalPendientes'; m.className = 'modal fade'; m.tabIndex = -1;
        m.innerHTML = '<div class="modal-dialog modal-dialog-scrollable"><div class="modal-content">' +
          '<div class="modal-header"><h5 class="modal-title">Registros guardados en el celular</h5>' +
          '<button type="button" class="btn-close" data-bs-dismiss="modal"></button></div>' +
          '<div class="modal-body" id="listaPendientes"></div><div class="modal-footer">' +
          '<button type="button" class="btn btn-crear fw-bold" id="btnEnviarYa">Enviar ahora</button></div></div></div>';
        document.body.appendChild(m);
        m.querySelector('#btnEnviarYa').onclick = function () {
          todos().then(function (l) {
            return Promise.all(l.filter(function (x) { return x.estado === 'error'; })
              .map(function (x) { x.estado = 'pendiente'; return guardar(x); }));
          }).then(sincronizar).then(mostrarLista);
        };
      }
      var cont = m.querySelector('#listaPendientes');
      cont.innerHTML = '';
      var info = document.createElement('p'); info.className = 'small text-muted';
      info.textContent = navigator.onLine ? 'Hay señal: se envían solos. Los que tengan error, corrígelos: descártalos y regístralos de nuevo.' :
        'Sin señal. Se enviarán solos cuando vuelva el internet (deja la app abierta un momento).';
      cont.appendChild(info);
      if (!l.length) { var v = document.createElement('p'); v.textContent = 'No hay registros pendientes.'; cont.appendChild(v); }
      l.forEach(function (x) {
        var d = document.createElement('div'); d.className = 'border rounded p-2 mb-2 ' + (x.estado === 'error' ? 'border-danger' : '');
        var t = document.createElement('div'); t.className = 'fw-bold'; t.textContent = x.titulo; d.appendChild(t);
        var s = document.createElement('div'); s.className = 'small text-muted';
        s.textContent = new Date(x.creado).toLocaleString('es-PE') + (x.detalle ? ' · ' + x.detalle : ''); d.appendChild(s);
        if (x.estado === 'error') { var e = document.createElement('div'); e.className = 'small text-danger'; e.textContent = 'No se guardó: ' + x.mensaje; d.appendChild(e); }
        var q = document.createElement('button'); q.type = 'button'; q.className = 'btn btn-sm btn-outline-danger mt-1';
        q.textContent = 'Descartar';
        q.onclick = function () { if (confirm('¿Descartar este registro? No se enviará.')) borrar(x.id).then(function () { actualizarContador(); mostrarLista(); }); };
        d.appendChild(q); cont.appendChild(d);
      });
      if (window.bootstrap) bootstrap.Modal.getOrCreateInstance(m).show();
    });
  }

  window.addEventListener('online', function () { actualizarContador(); sincronizar(); });
  window.addEventListener('offline', actualizarContador);
  document.addEventListener('visibilitychange', function () { if (!document.hidden) sincronizar(); });
  setInterval(sincronizar, 60000);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function () { actualizarContador(); sincronizar(); });
  else { actualizarContador(); sincronizar(); }

  window.ColaOffline = {sincronizar: sincronizar, todos: todos, mostrar: mostrarLista};
})();
