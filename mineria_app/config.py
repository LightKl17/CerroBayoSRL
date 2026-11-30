import os
import psycopg2
from psycopg2.extras import RealDictCursor


def _cargar_env(ruta=None):
    """
    Lee un archivo .env (CLAVE=valor por línea) y lo pasa a variables de entorno.
    Así las contraseñas no quedan escritas en el código. Las variables que ya
    existen en el sistema (por ejemplo, las del servicio de Linux) tienen prioridad.
    """
    ruta = ruta or os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')
    if not os.path.exists(ruta):
        return
    with open(ruta, encoding='utf-8') as f:
        for linea in f:
            linea = linea.strip()
            if not linea or linea.startswith('#') or '=' not in linea:
                continue
            clave, valor = linea.split('=', 1)
            os.environ.setdefault(clave.strip(), valor.strip().strip('"').strip("'"))


_cargar_env()

# Cadena de conexión a PostgreSQL (Neon). Se define en el archivo .env o en el
# servicio de Linux (mineria_app.service). Nunca la escribas aquí.
DATABASE_URL = os.environ.get('DATABASE_URL')


def get_db_connection():
    """
    Abre y retorna una conexión activa a PostgreSQL.
    RealDictCursor permite acceder a los campos por su nombre de columna.
    """
    if not DATABASE_URL:
        raise RuntimeError(
            'Falta la variable DATABASE_URL. Copia .env.example como .env y coloca '
            'ahí la cadena de conexión de Neon.'
        )
    return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)
