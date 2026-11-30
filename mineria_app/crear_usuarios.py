"""
Crea (o actualiza) los usuarios reales de COMPAÑÍA MINERA CERRO BAYO S.R.L.
Ejecutar UNA VEZ, después de haber corrido schema.sql contra la base de datos:

    python crear_usuarios.py

Usuarios creados:
    - cquinones   -> César Quiñones S.   (Gerente General)
    - ccaceres    -> Carolina Cáceres D. (Subgerente)

Contraseña temporal: la que pongas en PASSWORD_TEMPORAL dentro de .env;
si no la pones, el script genera una al azar y la muestra al final.
IMPORTANTE: pídeles que la cambien en su primer ingreso al sistema.
Los DNI usados abajo son de ejemplo (00000001 / 00000002); reemplázalos
por los reales antes de usar el sistema en producción.
"""
from config import get_db_connection
from werkzeug.security import generate_password_hash

import os
import secrets

PASSWORD_TEMPORAL = os.environ.get('PASSWORD_TEMPORAL') or secrets.token_urlsafe(9)

USUARIOS = [
    {
        'dni': '00000001',
        'nombres': 'César',
        'apellidos': 'Quiñones S.',
        'cargo': 'Gerente General',
        'salario_base': 15000.00,
        'sistema_pension': 'afp',
        'afp_nombre': None,
        'nombre_rol': 'gerente_general',
        'username': 'cquinones',
    },
    {
        'dni': '00000002',
        'nombres': 'Carolina',
        'apellidos': 'Cáceres D.',
        'cargo': 'Subgerente',
        'salario_base': 11000.00,
        'sistema_pension': 'afp',
        'afp_nombre': None,
        'nombre_rol': 'subgerente',
        'username': 'ccaceres',
    },
    {
        'dni': '00000003',
        'nombres': 'Jeremy',
        'apellidos': 'Tarazona',
        'cargo': 'Contador',
        'salario_base': 4500.00,
        'sistema_pension': 'afp',
        'afp_nombre': None,
        'nombre_rol': 'contador',
        'username': 'jtarazona',
    },
    {
        # Nombre completo pendiente de confirmar; reemplaza cuando lo tengas.
        'dni': '00000004',
        'nombres': 'Encargado',
        'apellidos': 'de Mina',
        'cargo': 'Encargado de Campo',
        'salario_base': 2200.00,
        'sistema_pension': 'onp',
        'afp_nombre': None,
        'nombre_rol': 'encargado_campo',
        'username': 'encargado01',
    },
]


def crear_usuarios_iniciales():
    conn = get_db_connection()
    cur = conn.cursor()
    hash_password = generate_password_hash(PASSWORD_TEMPORAL)

    print('Creando/actualizando usuarios reales de la compañía...')

    for u in USUARIOS:
        cur.execute("""
            INSERT INTO empleados (dni, nombres, apellidos, cargo, salario_base,
                                    sistema_pension, afp_nombre, id_rol, estado)
            VALUES (%s, %s, %s, %s, %s, %s, %s,
                    (SELECT id_rol FROM roles WHERE nombre_rol = %s), 'activo')
            ON CONFLICT (dni) DO UPDATE
            SET nombres = EXCLUDED.nombres,
                apellidos = EXCLUDED.apellidos,
                cargo = EXCLUDED.cargo,
                id_rol = EXCLUDED.id_rol,
                estado = 'activo'
            RETURNING id_empleado;
        """, (u['dni'], u['nombres'], u['apellidos'], u['cargo'], u['salario_base'],
              u['sistema_pension'], u['afp_nombre'], u['nombre_rol']))
        id_empleado = cur.fetchone()['id_empleado']

        cur.execute("""
            INSERT INTO usuarios (id_empleado, username, password_hash, activo)
            VALUES (%s, %s, %s, TRUE)
            ON CONFLICT (username) DO UPDATE
            SET password_hash = EXCLUDED.password_hash, activo = TRUE;
        """, (id_empleado, u['username'], hash_password))

        print(f"  - {u['nombres']} {u['apellidos']}  (usuario: {u['username']})")

    conn.commit()
    cur.close()
    conn.close()
    print(f"\nListo. Contraseña temporal para ambos: {PASSWORD_TEMPORAL}")
    print('Recomienda que la cambien apenas ingresen.')


if __name__ == '__main__':
    crear_usuarios_iniciales()
