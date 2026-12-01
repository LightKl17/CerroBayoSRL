# Configuración de Gunicorn (Render y el servidor la leen solos desde esta carpeta).
# La lectura de fotos con IA puede tardar hasta un minuto: por eso el tiempo de espera es mayor que el de fábrica (30 s).
timeout = 180
graceful_timeout = 30
workers = 2
