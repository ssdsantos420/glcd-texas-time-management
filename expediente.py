"""expediente.py — expediente de tienda y reporte automático del día (B7).

Arma el texto para WhatsApp del reporte del día a partir de lo que ya está
cargado en la app: ruta, visitas, POD (factura/monto/unidades), productos
por estado, acuerdos y programas, checklist, incidencias tipificadas y
créditos.

Reglas duras:
- SÓLO LEE: generar el reporte no modifica ningún dato.
- No inventa: si falta un dato dice "pendiente de confirmar".
- Lo que no se reconoció contra el catálogo se muestra marcado como
  "Producto no reconocido" (nunca se reemplaza por una corrección
  silenciosa).
- Las tiendas sin POD, las canceladas y las que no tienen visita aparecen
  explícitamente: no se omite nada por faltar datos.
"""
from __future__ import annotations

import database as db

DIAS_SEMANA = ("lunes", "martes", "miércoles", "jueves", "viernes",
               "sábado", "domingo")

PENDIENTE = "pendiente de confirmar"


# ------------------------------------------------------------ helpers
def _usuario(uid: int) -> dict:
    with db._conexion() as con:
        fila = con.execute("SELECT * FROM usuarios WHERE id=?",
                           (uid,)).fetchone()
    if fila is None:
        return {"id": uid, "nombre": "Desconocido", "usuario": "?"}
    return dict(fila)


def _num(valor) -> str:
    """'3' si es entero, '1.5' si no (para cantidades)."""
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return str(valor if valor is not None else "")
    if numero == int(numero):
        return str(int(numero))
    return f"{numero:g}"


def _pesos(valor) -> str:
    if valor is None:
        return "monto " + PENDIENTE
    return f"${float(valor):,.2f}"


def _mismo_nombre(a, b) -> bool:
    na, nb = db.normalizar_texto(a), db.normalizar_texto(b)
    if not na or not nb:
        return False
    return na == nb or na in nb or nb in na


def _etiqueta(numero: str, nombre: str) -> str:
    """'#8385 12381 W Bellfort Ave...' o sólo el nombre."""
    numero = (numero or "").strip()
    nombre = (nombre or "Tienda").strip()
    # Ojo: el número trae "#": comparar tal cual (si no, "100 First St"
    # parecería empezar por el número 100 y se perdería el "#100").
    if numero and not nombre.upper().startswith(numero.upper()):
        return f"{numero} {nombre}"
    return nombre


def _es_cancelada(visita: dict, incidencias: list[dict]) -> bool:
    """La visita es de una tienda cancelada (por tipo o por incidencia)."""
    if "cancelad" in (visita.get("tipo") or "").lower():
        return True
    return any((i.get("categoria") or "") == "tienda_cancelada"
               for i in incidencias)


def _pod_cargado(pod, recibos: int) -> bool:
    """Hay POD si hay foto del comprobante o algún dato de la factura."""
    if recibos and recibos > 0:
        return True
    if not pod:
        return False
    claves = ("numero_factura", "monto", "unidades", "fecha_factura",
              "fecha_recibida", "paginas", "paginas_factura")
    return any(pod.get(k) is not None for k in claves)


def _fecha_linda(fecha: str) -> str:
    """'2026-12-14' -> 'lunes 14/12/2026'."""
    try:
        anio, mes, dia = (int(p) for p in fecha.split("-"))
        import datetime as _dt

        nombre = DIAS_SEMANA[_dt.date(anio, mes, dia).weekday()]
        return f"{nombre} {dia:02d}/{mes:02d}/{anio}"
    except Exception:
        return fecha


# ----------------------------------------------------------- lectura
def _armar(merch_id: int, fecha: str) -> dict:
    """Todo lo del día, en sólo lectura, listo para armar el texto."""
    usuario = _usuario(merch_id)
    ruta = db.obtener_ruta_del_dia(merch_id, fecha)
    detalle = list((ruta or {}).get("tiendas_detalle") or [])
    visitas = db.listar_visitas(ruta["id"]) if ruta else []

    def numero_de(tienda: str) -> str:
        for item in detalle:
            if (_mismo_nombre(tienda, item.get("direccion"))
                    or _mismo_nombre(tienda, item.get("numero"))):
                return (item.get("numero") or "").strip()
        return ""

    datos = []
    for visita in visitas:
        incidencias = db.listar_incidencias_de_visita(visita["id"])
        pod = db.obtener_pod(visita["id"])
        recibos = db.contar_recibos(visita["id"])
        datos.append({
            "visita": visita,
            "numero": numero_de(visita.get("tienda")),
            "etiqueta": _etiqueta(numero_de(visita.get("tienda")),
                                  visita.get("tienda")),
            "incidencias": incidencias,
            "pod": pod,
            "recibos": recibos,
            "productos": db.listar_productos_visita(visita["id"]),
            "acuerdos": db.listar_acuerdos_visita(visita["id"]),
            "tareas": db.listar_tareas_visita(visita["id"]),
            "cancelada": _es_cancelada(visita, incidencias),
            "solo_venta": bool(visita.get("solo_venta")),
            "con_pod": _pod_cargado(pod, recibos),
        })

    # Tiendas de la ruta que no tienen ninguna visita registrada.
    sin_visita = []
    for item in detalle:
        direccion = (item.get("direccion") or "").strip()
        numero = (item.get("numero") or "").strip()
        if not (direccion or numero):
            continue
        tiene = any(
            _mismo_nombre(d.get("visita", {}).get("tienda"), direccion)
            or _mismo_nombre(d.get("visita", {}).get("tienda"), numero)
            for d in datos)
        if not tiene:
            sin_visita.append({"numero": numero,
                               "etiqueta": _etiqueta(numero, direccion or
                                                     "Tienda")})
    if not detalle:
        for tienda in (ruta or {}).get("tiendas") or []:
            tiene = any(_mismo_nombre(d["visita"]["tienda"], tienda)
                        for d in datos)
            if not tiene:
                sin_visita.append({"numero": "",
                                   "etiqueta": _etiqueta("", tienda)})

    marcajes = [m for m in db.listar_marcajes(fecha)
                if m["usuario_id"] == merch_id]
    creditos = db.listar_creditos(desde=fecha, hasta=fecha, uid=merch_id)
    totales_creditos = db.totales_creditos(desde=fecha, hasta=fecha,
                                           uid=merch_id)
    return {
        "fecha": fecha, "usuario": usuario, "ruta": ruta,
        "detalle": detalle, "visitas": datos, "sin_visita": sin_visita,
        "marcajes": marcajes, "creditos": creditos,
        "totales_creditos": totales_creditos,
    }


# ------------------------------------------------------- pendientes
def _pendientes_de_datos(datos: dict) -> list[str]:
    """Pendientes generados por reglas simples a partir de ``_armar()``."""
    fecha = datos["fecha"]
    pendientes: list[str] = []
    vistos: set = set()

    def agregar(clave, texto):
        if clave in vistos:
            return
        vistos.add(clave)
        pendientes.append(texto)

    for d in datos["visitas"]:
        if d["cancelada"]:
            continue
        if not d["solo_venta"] and not d["con_pod"]:
            agregar(("sin_pod", d["etiqueta"]),
                    f"{d['etiqueta']}: sin POD - confirmar si hubo entrega.")
        pod = d["pod"] or {}
        paginas = pod.get("paginas")
        paginas_factura = pod.get("paginas_factura")
        if paginas_factura and (paginas or 0) < int(paginas_factura):
            agregar(("paginas", d["etiqueta"]),
                    f"{d['etiqueta']}: falta página del POD "
                    f"({int(paginas or 0)}/{int(paginas_factura)}) - reclamar "
                    "página faltante.")
        for inc in d["incidencias"]:
            categoria = (inc.get("categoria") or "otro")
            if categoria == "powerwing_ocupado":
                agregar(("powerwing", d["etiqueta"]),
                        f"{d['etiqueta']}: powerwing ocupado - reportar al "
                        "Sr. Luis.")
            elif categoria == "gerente_no_disponible":
                agregar(("gerente", d["etiqueta"]),
                        f"{d['etiqueta']}: gerente no disponible - revisita.")

    if datos["visitas"] and not any(m["tipo"] == "out"
                                    for m in datos["marcajes"]):
        agregar(("jornada", fecha),
                f"Jornada abierta ({fecha}): falta el check out.")

    for credito in datos["creditos"]:
        if credito.get("estado") != "en_casa":
            continue
        recibo = credito.get("numero_recibo")
        detalle_recibo = (f" (recibo {recibo})" if recibo
                          else " (recibo " + PENDIENTE + ")")
        agregar(("credito", credito["id"]),
                f"Crédito en casa: {credito['cajas']} cajas en "
                f"{credito['tienda']}{detalle_recibo} - llevar crédito en la "
                "próxima visita.")

    no_reconocidos: dict = {}
    for d in datos["visitas"]:
        for linea in d["productos"]:
            if linea.get("producto_id") is None:
                clave = db.normalizar_texto(linea["texto_original"])
                entrada = no_reconocidos.setdefault(
                    clave, {"texto": linea["texto_original"], "tiendas": []})
                if d["etiqueta"] not in entrada["tiendas"]:
                    entrada["tiendas"].append(d["etiqueta"])
    for clave in sorted(no_reconocidos):
        entrada = no_reconocidos[clave]
        agregar(("producto", clave),
                f"Producto no reconocido: \"{entrada['texto']}\" "
                f"({', '.join(entrada['tiendas'])}) - confirmar producto.")

    for item in datos["sin_visita"]:
        agregar(("sin_visita", item["etiqueta"]),
                f"{item['etiqueta']}: sin visita registrada - confirmar si "
                "se visitó.")

    return pendientes


def pendientes_del_dia(merch_id: int, fecha: str) -> list[str]:
    """Pendientes generados por reglas simples, sin duplicados.

    Reglas (en este orden):
    1. Tienda visitada sin POD y no marcada "solo venta" (ni cancelada).
    2. Jornada abierta: hay visitas y no hay clock out.
    3. Incidencia powerwing_ocupado -> reportar al Sr. Luis.
    4. Incidencia gerente_no_disponible -> revisita.
    5. Crédito en casa -> llevar crédito en la próxima visita.
    6. POD con páginas subidas < páginas de la factura (si se conoce).
    7. Producto no reconocido -> confirmar producto.
    8. Tienda de la ruta sin visita -> confirmar si se visitó.
    """
    return _pendientes_de_datos(_armar(merch_id, fecha))


# ------------------------------------------------------------ reporte
def _linea_pod(d: dict) -> str:
    """Una línea de la sección POD CARGADOS para la visita."""
    pod = d["pod"] or {}
    if d["cancelada"]:
        return f"· {d['etiqueta']} — CANCELADA (no se espera POD)"
    if not d["con_pod"]:
        sufijo = " (solo venta)" if d["solo_venta"] else ""
        return f"· {d['etiqueta']} — sin POD{sufijo}"
    partes = []
    factura = pod.get("numero_factura")
    partes.append(f"Factura {factura}" if factura
                  else "factura " + PENDIENTE)
    partes.append(_pesos(pod.get("monto")))
    unidades = pod.get("unidades")
    partes.append(f"{unidades} unidades" if unidades is not None
                  else "unidades " + PENDIENTE)
    if d["recibos"]:
        partes.append(f"{d['recibos']} página(s) de foto")
    if pod.get("paginas_factura") is not None:
        partes.append(f"páginas {int(pod.get('paginas') or 0)}/"
                      f"{int(pod['paginas_factura'])}")
    return f"· {d['etiqueta']} — " + " · ".join(partes)


def _totales_pod(datos: dict) -> str:
    activas = [x for x in datos["visitas"] if not x["cancelada"]]
    con_monto = [x for x in activas
                 if x["con_pod"] and (x["pod"] or {}).get("monto") is not None]
    monto = sum(float((x["pod"] or {}).get("monto") or 0) for x in con_monto)
    con_unidades = [x for x in activas
                    if x["con_pod"]
                    and (x["pod"] or {}).get("unidades") is not None]
    unidades = sum(int((x["pod"] or {}).get("unidades") or 0)
                   for x in con_unidades)
    con_pod = sum(1 for x in activas if x["con_pod"])
    total = len(activas)
    sin_monto = sum(1 for x in activas
                    if x["con_pod"]
                    and (x["pod"] or {}).get("monto") is None)
    texto = (f"Total POD: ${monto:,.2f} · {unidades} unidades · "
             f"{con_pod} de {total} tiendas visitadas con POD")
    if sin_monto:
        texto += f" · {sin_monto} sin monto ({PENDIENTE})"
    return texto


def _detalle_tienda(d: dict) -> list[str]:
    """Bloque de una tienda en la sección de detalle."""
    visita = d["visita"]
    lineas = [f"── {d['etiqueta']} · {visita.get('hora_inicio', '')}-"
              f"{visita.get('hora_fin', '')} · {visita.get('tipo', '')} ──"]
    if d["cancelada"]:
        lineas.append("Tienda CANCELADA: no se realizó la visita.")
        for inc in d["incidencias"]:
            categoria = db.ETIQUETAS_CATEGORIA_INCIDENCIA.get(
                inc.get("categoria") or "otro", inc.get("categoria") or "otro")
            lineas.append(f"Incidencia: {categoria} — "
                          f"{inc.get('tipo', '')} x{inc.get('cantidad', 0)}"
                          + (f" — {inc['descripcion']}"
                             if inc.get("descripcion") else ""))
        return lineas

    if d["solo_venta"]:
        lineas.append("Marcada como SOLO VENTA (no se exige POD).")

    # Checklist
    tareas = d["tareas"]
    if tareas:
        hechas = sum(1 for t in tareas if t.get("hecha"))
        marcas = " · ".join(
            f"[{'x' if t.get('hecha') else ' '}] {t['nombre']}"
            for t in tareas)
        lineas.append(f"Checklist ({hechas}/{len(tareas)}): {marcas}")
    else:
        lineas.append("Checklist: sin cargar.")

    # Productos
    productos = d["productos"]
    if productos:
        lineas.append("Productos:")
        for linea in productos:
            estado = db.ETIQUETAS_ESTADO_PRODUCTO.get(
                linea["estado"], linea["estado"]).lower()
            cantidad = _num(linea["cantidad"])
            if linea.get("producto_id") is None:
                lineas.append(f"  · {estado} — ⚠ Producto no reconocido: "
                              f"\"{linea['texto_original']}\" ({cantidad}) "
                              "— confirmar")
            else:
                lineas.append(f"  · {estado} — {linea['nombre']} "
                              f"({cantidad})")
    else:
        lineas.append("Productos: sin cargar.")

    # Acuerdos
    for acuerdo in d["acuerdos"]:
        tipo = db.ETIQUETAS_TIPO_ACUERDO.get(acuerdo["tipo"],
                                             acuerdo["tipo"])
        extra = ""
        if acuerdo.get("nombre_producto"):
            extra = f" ({acuerdo['nombre_producto']}"
            if acuerdo.get("cantidad") is not None:
                extra += f" x{_num(acuerdo['cantidad'])}"
            extra += ")"
        elif acuerdo.get("cantidad") is not None:
            extra = f" (x{_num(acuerdo['cantidad'])})"
        lineas.append(f"{tipo}: {acuerdo['texto']}{extra}")

    # Incidencias (todas, con su tipificación)
    for inc in d["incidencias"]:
        categoria = db.ETIQUETAS_CATEGORIA_INCIDENCIA.get(
            inc.get("categoria") or "otro", inc.get("categoria") or "otro")
        estado = "resuelta" if inc.get("resuelta") else "pendiente"
        texto = (f"Incidencia ({categoria}): {inc.get('tipo', '')} · "
                 f"{inc.get('sku', '')} x{inc.get('cantidad', 0)} · {estado}")
        if inc.get("descripcion"):
            texto += f" — {inc['descripcion']}"
        lineas.append(texto)

    # POD (resumen en una línea; el detalle está en la sección POD)
    if d["con_pod"]:
        pod = d["pod"] or {}
        factura = pod.get("numero_factura") or "factura " + PENDIENTE
        lineas.append(f"POD: {factura} · {_pesos(pod.get('monto'))} · "
                      f"{pod.get('unidades') if pod.get('unidades') is not None else 'unidades ' + PENDIENTE} unidades")
    else:
        lineas.append("POD: sin POD.")
    return lineas


def generar_reporte_dia(merch_id: int, fecha: str) -> str:
    """Texto para WhatsApp del reporte del día. SÓLO LEE datos."""
    datos = _armar(merch_id, fecha)
    usuario = datos["usuario"]
    rutas_txt = []
    detalle = datos["detalle"]
    if detalle:
        for item in detalle:
            rutas_txt.append(_etiqueta(item.get("numero") or "",
                                       item.get("direccion") or "Tienda"))
    else:
        for tienda in (datos["ruta"] or {}).get("tiendas") or []:
            rutas_txt.append(_etiqueta("", tienda))

    visitadas = [d for d in datos["visitas"] if not d["cancelada"]]
    canceladas = [d for d in datos["visitas"] if d["cancelada"]]
    total_ruta = len(rutas_txt) or (len(datos["visitas"])
                                    + len(datos["sin_visita"]))

    lineas: list[str] = []
    lineas.append("*GLCD TEXAS TIME MANAGEMENT*")
    lineas.append(f"*Reporte del día — {_fecha_linda(fecha)}*")
    lineas.append(f"Merchandiser: {usuario['nombre']} ({usuario['usuario']})")
    if rutas_txt:
        lineas.append(f"Ruta ({len(rutas_txt)} tiendas):")
        for i, nombre in enumerate(rutas_txt, start=1):
            lineas.append(f"  {i}. {nombre}")
    else:
        lineas.append("Ruta: sin ruta asignada ese día.")
    resumen = (f"Visitadas: {len(visitadas)} de {total_ruta} · "
               f"Canceladas: {len(canceladas)} · "
               f"Sin visita: {len(datos['sin_visita'])}")
    lineas.append(resumen)
    lineas.append("")

    # 2) POD cargados + total
    lineas.append("*POD CARGADOS*")
    if not datos["visitas"]:
        lineas.append("Sin visitas registradas: sin POD cargados.")
    else:
        for d in datos["visitas"]:
            lineas.append(_linea_pod(d))
        lineas.append(_totales_pod(datos))
    lineas.append("")

    # 3) Detalle por tienda en orden de visita
    lineas.append("*DETALLE POR TIENDA*")
    if not datos["visitas"]:
        lineas.append("Sin visitas registradas ese día.")
    for d in datos["visitas"]:
        lineas.extend(_detalle_tienda(d))
        lineas.append("")
    for item in datos["sin_visita"]:
        lineas.append(f"── {item['etiqueta']} ──")
        lineas.append("Sin visita registrada: " + PENDIENTE + ".")
        lineas.append("")
    if not datos["visitas"] and not datos["sin_visita"]:
        lineas.append("Sin tiendas en la ruta.")
        lineas.append("")

    # 4) Créditos
    lineas.append("*CRÉDITOS*")
    creditos = datos["creditos"]
    if creditos:
        for credito in creditos:
            estado = db.ETIQUETAS_ESTADO_CREDITO.get(
                credito["estado"], credito["estado"])
            partes = [f"{credito['cajas']} cajas",
                      "motivo " + str(credito.get("motivo") or PENDIENTE),
                      "recibo " + (credito.get("numero_recibo")
                                   or PENDIENTE),
                      estado]
            if credito.get("monto") is not None:
                partes.append(f"${float(credito['monto']):,.2f}")
            lineas.append(f"· {credito['tienda']} — " + " · ".join(partes))
        totales = datos["totales_creditos"]
        total_txt = (f"Total créditos del día: {totales['cajas_total']} cajas "
                     f"· en casa {totales['por_estado'].get('en_casa', 0)} · "
                     f"entregado "
                     f"{totales['por_estado'].get('entregado_glcd', 0)} · "
                     f"acreditado "
                     f"{totales['por_estado'].get('acreditado', 0)}")
        if totales["hay_montos"]:
            total_txt += f" · ${totales['monto_total']:,.2f}"
        lineas.append(total_txt)
    else:
        lineas.append("Sin créditos cargados para el día.")
    lineas.append("")

    # 5) Órdenes, acuerdos y programas
    lineas.append("*ÓRDENES, ACUERDOS Y PROGRAMAS*")
    pedidos: dict = {}
    for d in datos["visitas"]:
        if d["cancelada"]:
            continue
        for linea in d["productos"]:
            if linea["estado"] != "pedido":
                continue
            clave = (db.normalizar_texto(linea["nombre"])
                     if linea.get("producto_id") is not None
                     else "?" + db.normalizar_texto(linea["texto_original"]))
            entrada = pedidos.setdefault(
                clave, {"texto": (linea["nombre"]
                                  if linea.get("producto_id") is not None
                                  else linea["texto_original"]),
                        "reconocido": linea.get("producto_id") is not None,
                        "cantidad": 0.0, "tiendas": []})
            entrada["cantidad"] += float(linea["cantidad"])
            if d["etiqueta"] not in entrada["tiendas"]:
                entrada["tiendas"].append(d["etiqueta"])
    if pedidos:
        lineas.append("Pedidos (orden telefónica con el Sr. Luis):")
        for clave in sorted(pedidos):
            entrada = pedidos[clave]
            marca = "" if entrada["reconocido"] else " ⚠ (producto no reconocido)"
            lineas.append(f"  · {entrada['texto']} — "
                          f"{_num(entrada['cantidad'])} (de "
                          f"{', '.join(entrada['tiendas'])}){marca}")
    else:
        lineas.append("Pedidos: sin pedidos cargados.")
    acuerdos_agrupados: dict = {}
    for d in datos["visitas"]:
        for acuerdo in d["acuerdos"]:
            acuerdos_agrupados.setdefault(acuerdo["tipo"], []).append(
                (d["etiqueta"], acuerdo))
    if (datos["visitas"] and any(d["acuerdos"] for d in datos["visitas"])):
        for tipo in db.TIPOS_ACUERDO:
            items = acuerdos_agrupados.get(tipo) or []
            if not items:
                continue
            etiqueta = db.ETIQUETAS_TIPO_ACUERDO.get(tipo, tipo)
            lineas.append(f"{etiqueta}s:")
            for tienda, acuerdo in items:
                lineas.append(f"  · {tienda} — {acuerdo['texto']}")
    else:
        lineas.append("Acuerdos y programas: sin acuerdos cargados.")
    lineas.append("")

    # 6) Incidencias operativas
    lineas.append("*INCIDENCIAS OPERATIVAS*")
    hubo = False
    for d in datos["visitas"]:
        for inc in d["incidencias"]:
            hubo = True
            categoria = db.ETIQUETAS_CATEGORIA_INCIDENCIA.get(
                inc.get("categoria") or "otro", inc.get("categoria") or "otro")
            estado = "resuelta" if inc.get("resuelta") else "pendiente"
            texto = (f"· {d['etiqueta']} — {categoria}: {inc.get('tipo', '')} "
                     f"· {inc.get('sku', '')} x{inc.get('cantidad', 0)} · "
                     f"{estado}")
            if inc.get("descripcion"):
                texto += f" — {inc['descripcion']}"
            lineas.append(texto)
    if not hubo:
        lineas.append("Sin incidencias operativas.")
    lineas.append("")

    # 7) Pendientes
    lineas.append("*PENDIENTES*")
    pendientes = _pendientes_de_datos(datos)
    if pendientes:
        for i, pendiente in enumerate(pendientes, start=1):
            lineas.append(f"{i}. {pendiente}")
    else:
        lineas.append("Sin pendientes.")
    lineas.append("")
    lineas.append("_Generado automáticamente por GLCD Texas Time "
                  "Management._")
    return "\n".join(lineas)
