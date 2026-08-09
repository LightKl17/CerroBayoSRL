import os
import psycopg2
from psycopg2.extras import RealDictCursor

# Tu enlace directo de conexión a Neon Cloud:
DATABASE_URL = os.environ.get(
    'DATABASE_URL',
    'postgresql://neondb_owner:npg_PZUj43LwybiK@ep-odd-mode-axy5nhrg.c-4.us-east-2.aws.neon.tech/neondb?sslmode=require'
)

def get_db_connection():
    """
    Abre y retorna una conexión activa a Neon PostgreSQL.
    RealDictCursor permite acceder a los campos por su nombre de columna.
    """
    conn = psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)
    return conn