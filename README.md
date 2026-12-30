# Sincronizador ACEROS

Aplicación web hecha con Streamlit para actualizar el catálogo de productos desde una lista de precios de Aspel.

## Funcionamiento

- Ignora encabezados, pies de página, fechas, usuarios y otras filas que no sean productos.
- Excluye registros administrativos y servicios definidos en `EXCLUIR`.
- Compara productos por descripción normalizada, no por SKU.
- Actualiza solamente los precios de productos coincidentes.
- No reemplaza precios existentes cuando Aspel tiene precio cero.
- Agrega productos nuevos con SKU consecutivo (`ACEROS00001`, etc.).
- Conserva los productos propios que no aparecen en Aspel.
- Reporta descripciones duplicadas o ambiguas sin modificarlas automáticamente.
- No modifica los archivos originales.

## Ejecutar localmente

```bash
pip install -r requirements.txt
streamlit run app.py
```

Abrir `http://localhost:8501`.

## Publicar en Streamlit Community Cloud

1. Entrar en https://share.streamlit.io/ con la cuenta de GitHub.
2. Seleccionar **Create app** y autorizar el acceso solicitado.
3. Elegir este repositorio, la rama `main` y el archivo `app.py`.
4. Pulsar **Deploy**.

Streamlit mostrará la URL pública al terminar. Los archivos Excel no están incluidos en este repositorio.

## Uso

1. Cargar la lista de Aspel (`.xls` o `.xlsx`).
2. Cargar el catálogo propio (`.xlsx`), con la hoja `Productos`.
3. Pulsar **Procesar archivos**.
4. Revisar el resumen y los casos ambiguos.
5. Descargar el catálogo actualizado y el reporte.

Antes de importar el resultado en el sistema de destino, revisar el reporte y hacer una copia de seguridad del catálogo actual.
