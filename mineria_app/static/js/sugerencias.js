/* Convierte cada campo con data-sugerir="..." en "elige de la lista o escribe".
   La lista sale de lo que ya está guardado en la base (y queda guardada para usarla sin internet). */
(function (global) {
    var pedidas = {};
    function lista(campo) {
        if (!pedidas[campo]) {
            pedidas[campo] = fetch('/api/sugerencias/' + encodeURIComponent(campo), { credentials: 'same-origin' })
                .then(function (r) { return r.ok ? r.json() : []; })
                .catch(function () { return []; })
                .then(function (valores) {
                    var dl = document.getElementById('sug-' + campo);
                    if (!dl) { dl = document.createElement('datalist'); dl.id = 'sug-' + campo; document.body.appendChild(dl); }
                    dl.innerHTML = '';
                    valores.forEach(function (v) { var o = document.createElement('option'); o.value = v; dl.appendChild(o); });
                    return dl.id;
                });
        }
        return pedidas[campo];
    }
    function activar(raiz) {
        (raiz || document).querySelectorAll('input[data-sugerir]').forEach(function (input) {
            if (input.getAttribute('list')) return;
            input.setAttribute('autocomplete', 'off');
            lista(input.dataset.sugerir).then(function (id) { input.setAttribute('list', id); });
        });
    }
    global.Sugerencias = { activar: activar };
    document.addEventListener('DOMContentLoaded', function () { activar(document); });
})(window);
