-- Agrega la columna de nombre "bonito" para el menú (si no existe todavía)
ALTER TABLE modulos ADD COLUMN IF NOT EXISTS nombre_display VARCHAR(50);

-- Muestra "Comedor" en el menú, aunque la clave interna siga siendo "alimentacion"
UPDATE modulos SET nombre_display = 'Comedor' WHERE nombre_modulo = 'alimentacion';

-- De paso, ya que estamos: corrige también el ícono de voladuras si aún no lo hiciste
UPDATE modulos SET icono = 'bi-fire' WHERE nombre_modulo = 'voladuras';
