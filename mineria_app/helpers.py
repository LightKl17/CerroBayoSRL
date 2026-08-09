from config import get_db_connection

def obtener_menu_agrupado(id_rol, nombre_rol):
    """
    Agrupa los módulos del sistema según su categoría, ruta e ícono.
    """
    conn = get_db_connection()
    cur = conn.cursor()
    
    cur.execute("""
        SELECT m.nombre_modulo, m.nombre_display, m.categoria, m.icono, m.ruta
        FROM permisos_modulo p
        JOIN modulos m ON m.id_modulo = p.id_modulo
        WHERE p.id_rol = %s AND p.puede_ver = TRUE
        ORDER BY m.categoria, m.id_modulo
    """, (id_rol,))
    
    modulos = cur.fetchall()
    cur.close()
    conn.close()

    categorias = {}
    for mod in modulos:
        cat = mod['categoria'] or 'General'
        if cat not in categorias:
            categorias[cat] = {
                'categoria': cat,
                'modulos': []
            }
        
        nombre_limpio = mod['nombre_modulo'].strip()
        
        # Omitir el dashboard fijo
        if nombre_limpio.lower() != 'dashboard':
            ruta_final = mod['ruta'] if mod.get('ruta') else f"/{nombre_limpio.lower().replace(' ', '_')}"
            icono_final = mod['icono'] if mod.get('icono') else 'bi-circle'
            # Usa nombre_display (nombre "bonito" para el menú) si existe;
            # si no, cae al nombre_modulo (clave interna de permisos) capitalizado.
            nombre_visible = mod.get('nombre_display') or nombre_limpio.capitalize()
            
            categorias[cat]['modulos'].append({
                'nombre': nombre_visible,
                'ruta': ruta_final,
                'icono': icono_final
            })

    return list(categorias.values())