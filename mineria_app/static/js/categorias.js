/* Categoría automática según las palabras y lista de subcategorías según la categoría.
   Lo usan Gastos, Compras y la lectura de fotos con IA. */
(function (global) {
    function normalizar(t) {
        return (t || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/\s+/g, ' ');
    }
    function crearReglas(lista) {
        return (lista || []).map(function (r) { return [new RegExp(r[0]), r[1], r[2]]; });
    }
    function sugerir(texto, reglas) {
        var t = normalizar(texto);
        for (var i = 0; i < reglas.length; i++) { if (reglas[i][0].test(t)) return { codigo: reglas[i][1], sub: reglas[i][2] }; }
        return null;
    }
    function categoriaPorCodigo(catalogo, codigo) {
        return catalogo.categorias.filter(function (c) { return c.codigo === codigo; })[0];
    }
    function categoriaPorId(catalogo, id) {
        return catalogo.categorias.filter(function (c) { return String(c.id) === String(id); })[0];
    }
    /* Llena el <datalist> de subcategorías de la categoría elegida (se puede elegir o escribir) */
    function llenarSubcategorias(datalist, catalogo, idCategoria) {
        if (!datalist) return;
        var cat = categoriaPorId(catalogo, idCategoria);
        datalist.innerHTML = '';
        (cat ? cat.subcategorias : []).forEach(function (n) {
            var o = document.createElement('option'); o.value = n; datalist.appendChild(o);
        });
    }
    /* Conecta: concepto → categoría y subcategoría sugeridas (si la persona no las cambió a mano) */
    function enlazar(opciones) {
        var catalogo = opciones.catalogo, reglas = crearReglas(catalogo.reglas);
        var concepto = opciones.concepto, selCat = opciones.categoria, inSub = opciones.subcategoria, lista = opciones.lista;
        var tocado = false;
        selCat.addEventListener('change', function () { tocado = true; llenarSubcategorias(lista, catalogo, selCat.value); });
        concepto.addEventListener('input', function () {
            var s = sugerir(concepto.value, reglas);
            if (!s) return;
            var cat = categoriaPorCodigo(catalogo, s.codigo);
            if (!cat) return;
            if (tocado && selCat.value) {
                // categoría elegida a mano: solo se sugiere la subcategoría si es de esa misma categoría
                if (String(cat.id) === String(selCat.value) && inSub && (!inSub.value || inSub.dataset.auto === '1')) {
                    inSub.value = s.sub; inSub.dataset.auto = '1';
                }
                return;
            }
            selCat.value = cat.id;
            llenarSubcategorias(lista, catalogo, cat.id);
            if (inSub && (!inSub.value || inSub.dataset.auto === '1')) { inSub.value = s.sub; inSub.dataset.auto = '1'; }
            if (opciones.aviso) opciones.aviso.textContent = 'Categoría sugerida: ' + cat.nombre + ' › ' + s.sub;
        });
        if (inSub) inSub.addEventListener('input', function () { inSub.dataset.auto = ''; });
        llenarSubcategorias(lista, catalogo, selCat.value);
    }
    global.Categorias = { normalizar: normalizar, crearReglas: crearReglas, sugerir: sugerir, enlazar: enlazar,
                          llenarSubcategorias: llenarSubcategorias, categoriaPorCodigo: categoriaPorCodigo };
})(window);
