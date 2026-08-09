-- Corrige el ícono del módulo de Voladuras (antes vacío/roto con bi-explosion)
UPDATE modulos SET icono = 'bi-fire' WHERE nombre_modulo = 'voladuras';
