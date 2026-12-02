# Cómo añadir una colección nueva (solo con Airtable)

No hace falta tocar código ni GitHub. La web se actualiza sola cada madrugada (3:00 am CDMX), o al momento si se lanza a mano (ver el último apartado).

## 1. Crear la tabla de la colección
1. En la base «ARKINO Revisión», duplica una tabla que ya tenga los campos de catálogo (por ejemplo «ULTRAcinema»): menú de la tabla → *Duplicate table*. Si te deja elegir, duplica **sin registros**.
2. Ponle de nombre **`Colección` + el nombre público**. Ejemplos: `Colección Bunt`, `Colección Donación Pérez`. (También vale empezar por `COL `.)
   - El nombre que escribas después de «Colección » es el que verá el público.
   - **Si el nombre de la tabla no empieza así, la web no la reconoce.**
3. (Opcional) En la descripción de la tabla puedes escribir un texto breve: saldrá como presentación de la colección.

## 2. Llenar las piezas
Cada fila es una pieza. Los campos importantes:
- `dc:identifier`: código único de la pieza (ej. BU-001). **No repetir** entre colecciones.
- `dc:title`, `dc:date`, `dc:description`, `dc:creator`, `dc:format`, `dc:subject`…
- `dc:relation_archive`: enlace del video en Internet Archive. Si se deja vacío, la web busca un video cuyo identificador coincida con `dc:identifier` en minúsculas (BU-001 → bu-001).
- **`publicado`: marcado.** Solo las piezas con `publicado` aparecen en la web. Una colección sin piezas publicadas no aparece.
- `destacado`: opcional, para que la pieza pueda salir en el inicio.

## 3. (Opcional) Orden, descripción y aviso
Crea una tabla llamada exactamente **`Colecciones`** con una fila por colección y estas columnas:

| Tabla | Nombre | Descripcion | Orden | Aviso |
|---|---|---|---|---|
| Colección Bunt | Bunt | Obra de Bunt… | 1 | sí |

- `Tabla`: el nombre exacto de la tabla de la colección.
- `Nombre`: nombre público (si se deja vacío, se usa el de la tabla).
- `Orden`: número; las colecciones nuevas salen de menor a mayor, después de las cuatro principales.
- `Aviso`: escribe `sí` para mostrar «colección en actualización» mientras se completa.

## 4. Ver el resultado
Al terminar la sincronización:
- Aparece una tarjeta nueva en **Colecciones** del inicio.
- La colección tiene su propia página (`col-nombre.html`) y sus fichas.
- El número total de piezas se actualiza solo.
- La tarjeta toma como imagen el fotograma de la primera pieza con video.

## Para publicar de inmediato
En GitHub: `arkino-aace/mexperimenta` → **Actions** → **Sync Airtable** → **Run workflow**. Tarda unos minutos.

## Si algo no sale
- **No aparece la colección:** revisa el nombre de la tabla (debe empezar por «Colección ») y que haya al menos una pieza con `publicado`.
- **Aparece sin imagen:** ninguna pieza tiene video todavía; es normal.
- **Una pieza no aparece:** revisa `publicado` y que `dc:identifier` no esté vacío ni repetido.
- **El flujo sale en rojo:** abre el paso que falló en Actions; si es un 403, falta dar acceso al token de Airtable a la base.
