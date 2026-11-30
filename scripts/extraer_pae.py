import os
import requests
import pandas as pd

print("Conectando con Datos Abiertos Colombia (SECOP II - Contratos Electronicos)...")

# 1. Consulta directa a la API oficial de SECOP II (jbjy-vk9h)
url = "https://www.datos.gov.co/resource/jbjy-vk9h.json"
parametros = {
    "$where": "upper(descripcion_del_proceso) like '%ALIMENTACION ESCOLAR%' OR upper(descripcion_del_proceso) like '%PAE%'",
    "$limit": 1000,
    "$order": "fecha_de_firma DESC"
}

respuesta = requests.get(url, params=parametros, timeout=60)

if respuesta.status_code != 200:
    raise RuntimeError(
        f"Error al conectar con datos.gov.co (Codigo {respuesta.status_code})."
    )

datos = respuesta.json()
df = pd.DataFrame(datos)
print(f"Se descargaron {len(df)} contratos recientes relacionados con el PAE.")

# 2. Seleccionamos y limpiamos las columnas clave (si existen en el registro)
columnas_deseadas = [
    "nombre_entidad", "departamento", "ciudad", "estado_contrato",
    "modalidad_de_contratacion", "descripcion_del_proceso",
    "proveedor_adjudicado", "documento_proveedor",
    "valor_del_contrato", "fecha_de_firma", "urlproceso"
]
columnas_disponibles = [c for c in columnas_deseadas if c in df.columns]
df_limpio = df[columnas_disponibles].copy()

# Convertimos el valor del contrato a numero para poder hacer calculos
if "valor_del_contrato" in df_limpio.columns:
    df_limpio["valor_del_contrato"] = (
        pd.to_numeric(df_limpio["valor_del_contrato"], errors="coerce").fillna(0)
    )

# Extraemos el enlace limpio si viene en formato diccionario
if "urlproceso" in df_limpio.columns:
    df_limpio["urlproceso"] = df_limpio["urlproceso"].apply(
        lambda x: x.get("url", "") if isinstance(x, dict) else str(x)
    )

# 3. MOTOR DE BANDERAS ROJAS (Auditoria Automatica)
if "modalidad_de_contratacion" in df_limpio.columns:
    df_limpio["FLAG_Sin_Licitacion"] = df_limpio["modalidad_de_contratacion"].str.contains(
        "Directa|Especial", case=False, na=False
    )
else:
    df_limpio["FLAG_Sin_Licitacion"] = False

df_limpio["FLAG_Alto_Monto"] = df_limpio["valor_del_contrato"] >= 500_000_000

if "documento_proveedor" in df_limpio.columns:
    conteo_proveedores = df_limpio["documento_proveedor"].value_counts()
    df_limpio["Contratos_Mismo_Proveedor"] = (
        df_limpio["documento_proveedor"].map(conteo_proveedores).fillna(0)
    )
    df_limpio["FLAG_Concentracion"] = df_limpio["Contratos_Mismo_Proveedor"] >= 3
else:
    df_limpio["FLAG_Concentracion"] = False

df_limpio["Total_Banderas_Rojas"] = (
    df_limpio["FLAG_Sin_Licitacion"].astype(int) +
    df_limpio["FLAG_Alto_Monto"].astype(int) +
    df_limpio["FLAG_Concentracion"].astype(int)
)

df_limpio = df_limpio.sort_values(
    by=["Total_Banderas_Rojas", "valor_del_contrato"],
    ascending=[False, False]
)

# 4. Resumen en consola (visible en los logs de GitHub Actions)
alertas_criticas = df_limpio[df_limpio["Total_Banderas_Rojas"] >= 2]
print(f"Contratos con 2 o mas banderas rojas detectadas: {len(alertas_criticas)}")
cols_resumen = [
    c for c in [
        "nombre_entidad", "departamento", "modalidad_de_contratacion",
        "valor_del_contrato", "Total_Banderas_Rojas"
    ] if c in df_limpio.columns
]
print("\nTop 5 contratos con mayor alerta:")
print(df_limpio[cols_resumen].head(5).to_string(index=False))

# 5. Exportacion automatica a CSV dentro de la carpeta datos/
os.makedirs("datos", exist_ok=True)
ruta_csv = "datos/auditoria_pae_secop.csv"
df_limpio.to_csv(ruta_csv, index=False, encoding="utf-8-sig")
print(f"\nArchivo guardado exitosamente en '{ruta_csv}'.")
