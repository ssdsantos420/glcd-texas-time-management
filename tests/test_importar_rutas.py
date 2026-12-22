"""test_importar_rutas.py — pruebas de importar_rutas (texto pegado).

importar_rutas es sólo texto -> filas: no toca la BD ni la carpeta
media, así que estas pruebas no necesitan el entorno temporal que fija
tests/__init__.py (y por eso no crean ni borran nada en data/).

Los tres textos de abajo son mensajes reales que manda el Sr. Luis.
Cada uno trae su resultado esperado exacto:

  MIERCOLES  el formato "fácil": número + negocio + calle, todo en una
             línea, con acción después de los dos puntos (4 tiendas).
  LUNES      tiendas partidas en dos líneas, con el nombre del negocio
             pegado al "#numero" y la calle en la línea siguiente
             (3 tiendas).
  MARTES     la dirección va DESPUÉS de los dos puntos y la acción es
             la oración que sigue al punto (4 tiendas).

Criterio: número con numeral, dirección con calle/ciudad/estado y sin
el nombre del negocio, acción sin el punto final del mensaje y ninguna
fila inventada.
"""
from __future__ import annotations

import unittest

from importar_rutas import COLUMNAS, parsear_ruta, parsear_ruta_completa

MIERCOLES = (
    "Ruta de Santiago (actualizada)\n"
    "1. \t#6742 CVS y Más, Channelview, 814 Sheldon Rd: temprano. "
    "Check-in y merchandising.\n"
    "2. \t#3176, 7102 Beechnut St: hacia las 11:30. Merchandising.\n"
    "3. \t🍽️ Almuerzo con Luis y Cristian, de 12:30 a 1:30, cerca de "
    "la #3693 (7950 S Gessner Rd).\n"
    "4. \t#8385, 12381 W Bellfort St, Meadows Place: revisión del té "
    "Tadín.\n"
    "5. \t#7291, 1616 S Mason Rd, Katy: merchandising de la orden de "
    "octubre.\n"
)

ESPERADO_MIERCOLES = [
    {"numero": "#6742", "direccion": "Channelview, 814 Sheldon Rd",
     "accion": "temprano. Check-in y merchandising", "contacto": ""},
    {"numero": "#3176", "direccion": "7102 Beechnut St",
     "accion": "hacia las 11:30. Merchandising", "contacto": ""},
    {"numero": "#8385", "direccion": "12381 W Bellfort St, Meadows Place",
     "accion": "revisión del té Tadín", "contacto": ""},
    {"numero": "#7291", "direccion": "1616 S Mason Rd, Katy",
     "accion": "merchandising de la orden de octubre", "contacto": ""},
]

# La tienda 2 y la 3 vienen partidas: el "#numero" y el negocio en una
# línea y la calle en la siguiente.
LUNES = (
    "1. \t#7231 CVS y Más, 4702 Irvington Blvd: revisita para buscar "
    "crédito\n"
    "2. \t#10638 Elemnt\n"
    "9410 Fuqua St: primera visita, check-in, merchandising y revisar "
    "los faltantes.\n"
    "3. \t#6319 Element\n"
    "2902 Palmer Hwy, Texas City: merchandising y reportar el espacio "
    "disponible.\n"
)

ESPERADO_LUNES = [
    {"numero": "#7231", "direccion": "4702 Irvington Blvd",
     "accion": "revisita para buscar crédito", "contacto": ""},
    {"numero": "#10638", "direccion": "9410 Fuqua St",
     "accion": "primera visita, check-in, merchandising y revisar los "
               "faltantes", "contacto": ""},
    {"numero": "#6319", "direccion": "2902 Palmer Hwy, Texas City",
     "accion": "merchandising y reportar el espacio disponible",
     "contacto": ""},
]

# El formato invertido: "NEGOCIO: DIRECCION. ACCION".
MARTES = (
    "1. \t#7106 CVS y Más: 3401 Tidwell Rd, Houston, TX 77093. Retirar "
    "el crédito y procesar la orden, si sale.\n"
    "2. \t#11326: 110 E. Richey Road, Houston, TX 77090.\n"
    "3. \t#10580: queda en 9884 Highway 242, Conroe, TX 77385, del lado "
    "de The Woodlands.\n"
    "4. \t#6741 CVS y Más: 910 W Davis St, Conroe, TX 77301\n"
)

ESPERADO_MARTES = [
    {"numero": "#7106", "direccion": "3401 Tidwell Rd, Houston, TX 77093",
     "accion": "Retirar el crédito y procesar la orden, si sale",
     "contacto": ""},
    {"numero": "#11326", "direccion": "110 E. Richey Road, Houston, "
                                      "TX 77090", "accion": "",
     "contacto": ""},
    {"numero": "#10580", "direccion": "9884 Highway 242, Conroe, "
                                      "TX 77385",
     "accion": "del lado de The Woodlands", "contacto": ""},
    {"numero": "#6741", "direccion": "910 W Davis St, Conroe, TX 77301",
     "accion": "", "contacto": ""},
]


class RutaDelMiercolesTests(unittest.TestCase):
    """Formato de una sola línea: negocio y calle antes de los dos puntos."""

    def setUp(self):
        self.tiendas, self.olvidadas = parsear_ruta_completa(MIERCOLES)

    def test_cuatro_tiendas_exactas(self):
        self.assertEqual(self.tiendas, ESPERADO_MIERCOLES)

    def test_no_deja_lineas_sin_reconocer(self):
        self.assertEqual(self.olvidadas, [])

    def test_encabezado_no_es_una_tienda(self):
        self.assertNotIn("Santiago", str(self.tiendas))

    def test_linea_de_almuerzo_no_es_una_tienda(self):
        # La línea 3 menciona "#3693" a mitad de frase: no es una parada.
        self.assertNotIn("#3693", [t["numero"] for t in self.tiendas])
        self.assertNotIn("Almuerzo", str(self.tiendas))

    def test_direccion_sin_numero_de_tienda(self):
        self.assertNotIn("6742", self.tiendas[0]["direccion"])
        self.assertNotIn("#", self.tiendas[0]["direccion"])

    def test_direccion_sin_nombre_de_negocio(self):
        self.assertNotIn("CVS", self.tiendas[0]["direccion"])

    def test_parsear_ruta_es_la_primera_salida(self):
        self.assertEqual(parsear_ruta(MIERCOLES), self.tiendas)


class RutaDelLunesTests(unittest.TestCase):
    """Tienda partida en dos líneas: "#numero NEGOCIO" + "CALLE: tarea"."""

    def setUp(self):
        self.tiendas, self.olvidadas = parsear_ruta_completa(LUNES)

    def test_tres_tiendas_exactas(self):
        self.assertEqual(self.tiendas, ESPERADO_LUNES)

    def test_no_inventa_filas_de_mas(self):
        self.assertEqual(len(self.tiendas), 3)
        self.assertEqual(self.olvidadas, [])

    def test_el_nombre_del_negocio_nunca_es_direccion(self):
        direcciones = [t["direccion"] for t in self.tiendas]
        self.assertNotIn("Elemnt", direcciones)
        self.assertNotIn("Element", direcciones)
        for direccion in direcciones:
            self.assertNotIn("Elemnt", direccion)
            self.assertNotIn("Element", direccion)

    def test_la_calle_se_toma_de_la_linea_siguiente(self):
        self.assertEqual(self.tiendas[1]["direccion"], "9410 Fuqua St")
        self.assertEqual(self.tiendas[2]["direccion"],
                         "2902 Palmer Hwy, Texas City")

    def test_la_ciudad_sobrevive_al_pegado(self):
        self.assertIn("Texas City", self.tiendas[2]["direccion"])

    def test_la_accion_viene_despues_de_los_dos_puntos(self):
        self.assertEqual(self.tiendas[1]["accion"],
                         "primera visita, check-in, merchandising y "
                         "revisar los faltantes")


class RutaDelMartesTests(unittest.TestCase):
    """Formato invertido: la dirección va después de los dos puntos."""

    def setUp(self):
        self.tiendas, self.olvidadas = parsear_ruta_completa(MARTES)

    def test_cuatro_tiendas_exactas(self):
        self.assertEqual(self.tiendas, ESPERADO_MARTES)

    def test_no_deja_lineas_sin_reconocer(self):
        self.assertEqual(self.olvidadas, [])

    def test_la_direccion_no_queda_en_la_accion(self):
        for tienda in self.tiendas:
            self.assertNotIn("Tidwell", tienda["accion"])
            self.assertNotIn("Richey", tienda["accion"])
            self.assertNotIn("Highway 242", tienda["accion"])
            self.assertNotIn("Davis", tienda["accion"])

    def test_la_accion_es_la_oracion_que_sigue_al_punto(self):
        self.assertEqual(self.tiendas[0]["accion"],
                         "Retirar el crédito y procesar la orden, si sale")

    def test_abreviatura_con_punto_no_corta_la_calle(self):
        # "110 E. Richey Road": el punto de "E." no es fin de oración.
        self.assertEqual(self.tiendas[1]["direccion"],
                         "110 E. Richey Road, Houston, TX 77090")

    def test_relleno_queda_en_se_descarta(self):
        self.assertNotIn("queda en", self.tiendas[2]["direccion"])
        self.assertEqual(self.tiendas[2]["direccion"],
                         "9884 Highway 242, Conroe, TX 77385")

    def test_la_nota_final_va_a_la_accion(self):
        self.assertEqual(self.tiendas[2]["accion"],
                         "del lado de The Woodlands")

    def test_tienda_sin_tarea_queda_con_accion_vacia(self):
        self.assertEqual(self.tiendas[1]["accion"], "")
        self.assertEqual(self.tiendas[3]["accion"], "")


class FormatoTests(unittest.TestCase):
    def test_vinetas_y_numeraciones_distintas(self):
        texto = ("- #102 CVS, 1200 Main St: check-in.\n"
                 "• #103, 55 Katy Fwy: merch.\n"
                 "1) #104, 9 Elm St.\n"
                 "2 - #105, 77 Oak Ln: revisar.\n"
                 "3\t#106, 12 Pine Rd: surtir.")
        tiendas, olvidadas = parsear_ruta_completa(texto)
        self.assertEqual([t["numero"] for t in tiendas],
                         ["#102", "#103", "#104", "#105", "#106"])
        self.assertEqual(olvidadas, [])

    def test_emojis_iniciales_se_ignoran(self):
        tiendas, _ = parsear_ruta_completa("📍 #200, 5 Elm St: ir temprano.")
        self.assertEqual(tiendas[0]["numero"], "#200")
        self.assertEqual(tiendas[0]["direccion"], "5 Elm St")
        self.assertEqual(tiendas[0]["accion"], "ir temprano")

    def test_una_sola_tienda(self):
        tiendas, olvidadas = parsear_ruta_completa(
            "#3176, 7102 Beechnut St: hacia las 11:30. Merchandising.")
        self.assertEqual(tiendas, [{
            "numero": "#3176", "direccion": "7102 Beechnut St",
            "accion": "hacia las 11:30. Merchandising", "contacto": ""}])
        self.assertEqual(olvidadas, [])

    def test_texto_vacio(self):
        for texto in ("", "   ", "\n\n\t\n", None):
            with self.subTest(texto=texto):
                self.assertEqual(parsear_ruta_completa(texto), ([], []))
                self.assertEqual(parsear_ruta(texto), [])

    def test_linea_de_almuerzo_ignorada(self):
        texto = ("🍽️ Almuerzo con Luis y Cristian, de 12:30 a 1:30, "
                 "cerca de la #3693 (7950 S Gessner Rd).\n"
                 "Comida: 12:30 en el Whataburger de Gessner.")
        tiendas, olvidadas = parsear_ruta_completa(texto)
        self.assertEqual(tiendas, [])
        # El almuerzo es una línea conocida: se ignora sin avisar.
        self.assertEqual(olvidadas, [])

    def test_basura_no_reconocida_no_se_inventa(self):
        texto = ("Compra más agua para la oficina\n"
                 "Llamar a Luis: confirmar la orden de octubre")
        tiendas, olvidadas = parsear_ruta_completa(texto)
        self.assertEqual(tiendas, [])
        self.assertEqual(olvidadas, [
            "Compra más agua para la oficina",
            "Llamar a Luis: confirmar la orden de octubre"])

    def test_basura_junto_a_tiendas_validas(self):
        texto = ("#1234, 88 Main St: surtir.\n"
                 "Revisar el inventario del cuarto trasero.\n"
                 "#5678, 99 Oak Rd: check-in.")
        tiendas, olvidadas = parsear_ruta_completa(texto)
        self.assertEqual([t["numero"] for t in tiendas], ["#1234", "#5678"])
        self.assertEqual(len(olvidadas), 1)
        self.assertIn("cuarto trasero", olvidadas[0])

    def test_sin_dos_puntos_la_accion_queda_vacia(self):
        tiendas, _ = parsear_ruta_completa("#104, 9 Elm St")
        self.assertEqual(tiendas[0]["accion"], "")
        self.assertEqual(tiendas[0]["direccion"], "9 Elm St")

    def test_dos_puntos_de_la_hora_no_cortan_mal(self):
        tiendas, _ = parsear_ruta_completa(
            "#3176, 7102 Beechnut St: de 9:00 a 10:30")
        self.assertEqual(tiendas[0]["direccion"], "7102 Beechnut St")
        self.assertEqual(tiendas[0]["accion"], "de 9:00 a 10:30")

    def test_direccion_rescatada_junto_al_negocio(self):
        tiendas, _ = parsear_ruta_completa(
            "1. #6742 CVS y Más 814 Sheldon Rd: temprano")
        self.assertEqual(tiendas[0]["numero"], "#6742")
        self.assertEqual(tiendas[0]["direccion"], "814 Sheldon Rd")

    def test_tienda_sin_numero_pero_con_direccion(self):
        tiendas, olvidadas = parsear_ruta_completa(
            "HEB, 1234 Main St: revisar el té")
        self.assertEqual(tiendas[0]["numero"], "")
        self.assertEqual(tiendas[0]["direccion"], "1234 Main St")
        self.assertEqual(olvidadas, [])

    def test_continuacion_con_vineta_se_pega_igual(self):
        texto = ("#10638 Elemnt\n"
                 "- 9410 Fuqua St: primera visita, merchandising.")
        tiendas, olvidadas = parsear_ruta_completa(texto)
        self.assertEqual(len(tiendas), 1)
        self.assertEqual(tiendas[0]["direccion"], "9410 Fuqua St")
        self.assertEqual(olvidadas, [])

    def test_tienda_sin_direccion_no_inventa_direccion(self):
        tiendas, olvidadas = parsear_ruta_completa("#10638 Elemnt")
        self.assertEqual(tiendas, [{"numero": "#10638", "direccion": "",
                                    "accion": "", "contacto": ""}])
        self.assertEqual(olvidadas, [])

    def test_accion_que_parece_direccion_no_es_direccion(self):
        # "2 cajas de té" tiene número y palabras, pero no es una calle.
        tiendas, _ = parsear_ruta_completa("#7777 CVS: 2 cajas de té")
        self.assertEqual(tiendas[0]["direccion"], "")
        self.assertEqual(tiendas[0]["accion"], "2 cajas de té")

    def test_relleno_inicial_está_en_se_descarta(self):
        tiendas, _ = parsear_ruta_completa(
            "#1234 CVS: está en 814 Sheldon Rd, Houston, TX 77093")
        self.assertEqual(tiendas[0]["direccion"],
                         "814 Sheldon Rd, Houston, TX 77093")
        self.assertEqual(tiendas[0]["accion"], "")

    def test_se_respeta_el_orden_de_la_ruta(self):
        tiendas, _ = parsear_ruta_completa(
            "5. #500, 5 Elm St: x\n1. #100, 1 Oak Rd: y")
        self.assertEqual([t["numero"] for t in tiendas], ["#500", "#100"])


class ContratoTests(unittest.TestCase):
    def test_claves_exactas_que_espera_la_app(self):
        for texto in (MIERCOLES, LUNES, MARTES):
            tiendas, _ = parsear_ruta_completa(texto)
            for fila in tiendas:
                with self.subTest(numero=fila["numero"]):
                    self.assertEqual(set(fila), set(COLUMNAS))

    def test_contacto_vacio_porque_el_texto_no_lo_trae(self):
        tiendas, _ = parsear_ruta_completa(MIERCOLES)
        self.assertTrue(all(t["contacto"] == "" for t in tiendas))

    def test_numero_tal_como_viene_con_numeral(self):
        tiendas, _ = parsear_ruta_completa("#6742, 814 Sheldon Rd: check-in")
        self.assertEqual(tiendas[0]["numero"], "#6742")

    def test_las_filas_sirven_para_asignar_ruta_estructurada(self):
        # Sólo forma: database.py acepta estos dicts sin claves nuevas.
        for texto in (MIERCOLES, LUNES, MARTES):
            tiendas, _ = parsear_ruta_completa(texto)
            for fila in tiendas:
                self.assertIsInstance(fila["numero"], str)
                self.assertIsInstance(fila["direccion"], str)
                self.assertIsInstance(fila["accion"], str)
                self.assertIsInstance(fila["contacto"], str)


if __name__ == "__main__":
    unittest.main()
