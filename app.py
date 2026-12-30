import re
import unicodedata
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from io import BytesIO

import pandas as pd
import streamlit as st

COLUMNAS = [
    "SKU", "Descripción", "Precio", "Unidad", "Familia",
    "Estado", "Clave original", "Unidad por revisar"
]
EXCLUIR = {"DES", "R-ANDAM", "S-ANT1", "S-ANT2", "SERV-PAGO", "COR"}


def texto(valor):
    if valor is None or pd.isna(valor):
        return ""
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor).strip()


def normalizar(valor):
    valor = unicodedata.normalize("NFKD", texto(valor).upper())
    valor = "".join(c for c in valor if not unicodedata.combining(c))
    valor = re.sub(r"[^A-Z0-9]+", " ", valor)
    return re.sub(r"\s+", " ", valor).strip()


def numero(valor):
    try:
        if valor is None or pd.isna(valor) or isinstance(valor, bool):
            return None
        if isinstance(valor, (int, float, Decimal)):
            return Decimal(str(valor))
        limpio = texto(valor).replace("$", "").replace(",", "")
        if not re.fullmatch(r"-?\d+(\.\d+)?", limpio):
            return None
        return Decimal(limpio)
    except (InvalidOperation, ValueError):
        return None


def valor_excel(valor):
    return int(valor) if valor == valor.to_integral_value() else float(valor)


def leer_aspel(archivo):
    hoja = pd.read_excel(archivo, header=None, dtype=object)
    encabezado = None
    productos = []
    ignoradas = 0

    for _, fila in hoja.iterrows():
        valores = {i: normalizar(v) for i, v in enumerate(fila)}

        if "PRODUCTO" in valores.values() and "PRECIO PUBLICO" in valores.values():
            inverso = {v: i for i, v in valores.items()}
            if "DESCRIPCION" in inverso:
                encabezado = {
                    "codigo": inverso["PRODUCTO"],
                    "descripcion": inverso["DESCRIPCION"],
                    "precio": inverso["PRECIO PUBLICO"],
                    "unidad": inverso.get("U S"),
                }
            continue

        if not encabezado:
            ignoradas += 1
            continue

        codigo = texto(fila.get(encabezado["codigo"]))
        descripcion = texto(fila.get(encabezado["descripcion"]))
        precio = numero(fila.get(encabezado["precio"]))
        indice_unidad = encabezado["unidad"]
        unidad = texto(fila.get(indice_unidad)).upper() if indice_unidad is not None else ""

        if not codigo or not descripcion or precio is None:
            ignoradas += 1
        elif codigo.upper() in EXCLUIR or unidad == "NO":
            ignoradas += 1
        else:
            productos.append({
                "codigo": codigo,
                "descripcion": descripcion,
                "precio": precio,
                "unidad": unidad,
            })

    if not productos:
        raise ValueError("No se encontraron productos válidos en Aspel.")
    return productos, ignoradas


def sincronizar(archivo_aspel, archivo_catalogo):
    aspel, ignoradas = leer_aspel(archivo_aspel)
    catalogo_df = pd.read_excel(
        archivo_catalogo, sheet_name="Productos", dtype=object
    )

    faltantes = [c for c in COLUMNAS if c not in catalogo_df.columns]
    if faltantes:
        raise ValueError("Faltan columnas: " + ", ".join(faltantes))

    catalogo = catalogo_df[COLUMNAS].to_dict("records")
    total_original = len(catalogo)

    existentes = defaultdict(list)
    for indice, producto in enumerate(catalogo):
        clave = normalizar(producto["Descripción"])
        if clave:
            existentes[clave].append(indice)

    grupos_aspel = defaultdict(list)
    for producto in aspel:
        clave = normalizar(producto["descripcion"])
        if clave:
            grupos_aspel[clave].append(producto)

    consecutivo = max(
        int(m.group(1))
        for p in catalogo
        if (m := re.fullmatch(r"ACEROS(\d+)", texto(p["SKU"]).upper()))
    )

    cambios = []
    actualizados = sin_cambio = nuevos = ceros = ambiguos = 0
    encontrados = set()

    for descripcion, articulos in grupos_aspel.items():
        coincidencias = existentes.get(descripcion, [])
        precios = {a["precio"] for a in articulos}

        if coincidencias:
            if len(precios) > 1:
                ambiguos += 1
                cambios.append({
                    "Tipo": "Revisar duplicados en Aspel",
                    "SKU": ", ".join(texto(catalogo[i]["SKU"]) for i in coincidencias),
                    "Descripción": articulos[0]["descripcion"],
                    "Clave Aspel": ", ".join(a["codigo"] for a in articulos),
                    "Precio anterior": "",
                    "Precio Aspel": ", ".join(map(str, sorted(precios))),
                    "Detalle": "No se modificó: existen precios distintos.",
                })
                continue

            precio_nuevo = articulos[0]["precio"]
            for indice in coincidencias:
                producto = catalogo[indice]
                encontrados.add(indice)
                anterior = numero(producto["Precio"])

                if precio_nuevo == 0:
                    ceros += 1
                    cambios.append({
                        "Tipo": "Precio cero omitido",
                        "SKU": producto["SKU"],
                        "Descripción": producto["Descripción"],
                        "Clave Aspel": articulos[0]["codigo"],
                        "Precio anterior": producto["Precio"],
                        "Precio Aspel": 0,
                        "Detalle": "Se conservó el precio del catálogo.",
                    })
                elif anterior != precio_nuevo:
                    cambios.append({
                        "Tipo": "Precio actualizado",
                        "SKU": producto["SKU"],
                        "Descripción": producto["Descripción"],
                        "Clave Aspel": articulos[0]["codigo"],
                        "Precio anterior": producto["Precio"],
                        "Precio Aspel": valor_excel(precio_nuevo),
                        "Detalle": "",
                    })
                    producto["Precio"] = valor_excel(precio_nuevo)
                    actualizados += 1
                else:
                    sin_cambio += 1
            continue

        if len(articulos) > 1:
            ambiguos += 1
            cambios.append({
                "Tipo": "Revisar posible nuevo duplicado",
                "SKU": "",
                "Descripción": articulos[0]["descripcion"],
                "Clave Aspel": ", ".join(a["codigo"] for a in articulos),
                "Precio anterior": "",
                "Precio Aspel": ", ".join(str(a["precio"]) for a in articulos),
                "Detalle": "No se agregó automáticamente.",
            })
            continue

        articulo = articulos[0]
        consecutivo += 1
        sku = f"ACEROS{consecutivo:05d}"
        unidad = articulo["unidad"] or "PZ"
        nuevo = {
            "SKU": sku,
            "Descripción": articulo["descripcion"],
            "Precio": valor_excel(articulo["precio"]),
            "Unidad": unidad,
            "Familia": articulo["descripcion"].split()[0].upper(),
            "Estado": "ACTIVO",
            "Clave original": articulo["codigo"],
            "Unidad por revisar": "NO" if unidad == "PZ" else "SI",
        }
        catalogo.append(nuevo)
        nuevos += 1
        cambios.append({
            "Tipo": "Producto nuevo",
            "SKU": sku,
            "Descripción": nuevo["Descripción"],
            "Clave Aspel": nuevo["Clave original"],
            "Precio anterior": "",
            "Precio Aspel": nuevo["Precio"],
            "Detalle": "Revisar precio cero." if articulo["precio"] == 0 else "",
        })

    for indice, producto in enumerate(catalogo[:total_original]):
        if indice not in encontrados:
            cambios.append({
                "Tipo": "Solo en tu catálogo",
                "SKU": producto["SKU"],
                "Descripción": producto["Descripción"],
                "Clave Aspel": producto["Clave original"],
                "Precio anterior": producto["Precio"],
                "Precio Aspel": "",
                "Detalle": "Conservado sin cambios.",
            })

    resumen = {
        "Productos válidos de Aspel": len(aspel),
        "Filas ignoradas": ignoradas,
        "Precios actualizados": actualizados,
        "Precios sin cambio": sin_cambio,
        "Productos nuevos": nuevos,
        "Precios cero omitidos": ceros,
        "Casos ambiguos": ambiguos,
        "Productos propios conservados": total_original - len(encontrados),
        "Último SKU": f"ACEROS{consecutivo:05d}",
    }
    return catalogo, cambios, resumen


def excel_bytes(hojas):
    salida = BytesIO()
    with pd.ExcelWriter(salida, engine="openpyxl") as writer:
        for nombre, datos in hojas.items():
            datos.to_excel(writer, sheet_name=nombre, index=False)
    return salida.getvalue()


st.set_page_config(page_title="Sincronizador ACEROS", layout="wide")
st.title("Sincronizador de catálogo con Aspel")
st.write("Actualiza precios por descripción y agrega productos nuevos con SKU consecutivo.")

aspel = st.file_uploader("Lista de Aspel", type=["xls", "xlsx"])
catalogo = st.file_uploader("Catalogo_ACEROS.xlsx", type=["xlsx"])

if st.button("Procesar archivos", type="primary", disabled=not (aspel and catalogo)):
    try:
        productos, cambios, resumen = sincronizar(aspel, catalogo)
        resultado = pd.DataFrame(productos, columns=COLUMNAS)
        detalle = pd.DataFrame(cambios)

        st.success("Proceso terminado. Los archivos originales no fueron modificados.")
        st.json(resumen)
        st.dataframe(detalle, use_container_width=True)

        st.download_button(
            "Descargar catálogo actualizado",
            excel_bytes({"Productos": resultado}),
            "Catalogo_ACEROS_actualizado.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        st.download_button(
            "Descargar reporte",
            excel_bytes({
                "Resumen": pd.DataFrame(resumen.items(), columns=["Concepto", "Resultado"]),
                "Detalle": detalle,
            }),
            "Reporte_sincronizacion.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    except Exception as error:
        st.error(str(error))
