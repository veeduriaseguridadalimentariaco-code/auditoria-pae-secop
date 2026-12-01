import os
from datetime import datetime
import requests
import pandas as pd

print("Conectando con Datos Abiertos Colombia (SECOP II - Contratos Electronicos)...")

# 1. Consulta depurada a la API oficial de SECOP II (jbjy-vk9h)
# Ajuste 2: Evitamos falsos positivos de 'PAEZ' buscando 'ALIMENTACION ESCOLAR' o ' PAE '
url = "https://www.datos.gov.co/resource/jbjy-vk9h.json"
parametros = {
    "$where": (
        "(upper(descripcion_del_proceso) like '%ALIMENTACION ESCOLAR%' "
        "OR upper(descripcion_del_proceso) like '%ALIMENTACIÓN ESCOLAR%' "
        "OR upper(descripcion_del_proceso) like '% PAE %' "
        "OR upper(descripcion_del_proceso) like 'PAE %' "
        "OR upper(descripcion_del_proceso) like '% PAE') "
        "AND NOT upper(descripcion_del_proceso) like '%PAEZ%'"
    ),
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

# 2. Seleccion y limpieza de columnas clave
columnas_deseadas = [
    "nombre_entidad", "departamento", "ciudad", "estado_contrato",
    "modalidad_de_contratacion", "descripcion_del_proceso",
    "proveedor_adjudicado", "documento_proveedor",
    "valor_del_contrato", "fecha_de_firma", "urlproceso"
]
columnas_disponibles = [c for c in columnas_deseadas if c in df.columns]
df_limpio = df[columnas_disponibles].copy()

if "valor_del_contrato" in df_limpio.columns:
    df_limpio["valor_del_contrato"] = (
        pd.to_numeric(df_limpio["valor_del_contrato"], errors="coerce").fillna(0)
    )

if "urlproceso" in df_limpio.columns:
    df_limpio["urlproceso"] = df_limpio["urlproceso"].apply(
        lambda x: x.get("url", "") if isinstance(x, dict) else str(x)
    )

# 3. CLASIFICACIONES PREVIAS (Ajustes 1 y 3)
# Ajuste 1: Identificar prestacion de servicios personales / apoyo a la gestion
patron_ps = (
    r"PRESTACION DE SERVICIOS|PRESTACIÓN DE SERVICIOS|"
    r"APOYO A LA GESTION|APOYO A LA GESTIÓN|HONORARIOS|SERVICIOS PROFESIONALES"
)
df_limpio["Es_Prestacion_Servicios"] = (
    df_limpio["descripcion_del_proceso"]
    .astype(str)
    .str.contains(patron_ps, case=False, na=False)
    if "descripcion_del_proceso" in df_limpio.columns
    else False
)

# Ajuste 3: Identificar entidades publicas / convenios interadministrativos
patron_publico = (
    r"\bALCALDIA\b|\bALCALDÍA\b|\bMUNICIPIO\b|\bDEPARTAMENTO\b|"
    r"\bGOBERNACION\b|\bGOBERNACIÓN\b|\bSECRETARIA\b|\bSECRETARÍA\b|"
    r"\bMINISTERIO\b|\bCORPORACION AUTONOMA\b|\bCORPORACIÓN AUTÓNOMA\b|"
    r"\bSUBRED\b|\bHOSPITAL\b|\bRESGUARDO\b|\bDISTRITO\b|\bFONDO FINANCIERO\b"
)
es_prov_publico = (
    df_limpio["proveedor_adjudicado"]
    .astype(str)
    .str.contains(patron_publico, case=False, na=False)
    if "proveedor_adjudicado" in df_limpio.columns
    else pd.Series(False, index=df_limpio.index)
)
es_desc_interadm = (
    df_limpio["descripcion_del_proceso"]
    .astype(str)
    .str.contains(r"INTERADMINISTRATIVO", case=False, na=False)
    if "descripcion_del_proceso" in df_limpio.columns
    else pd.Series(False, index=df_limpio.index)
)
df_limpio["Es_Convenio_Interadministrativo"] = es_prov_publico | es_desc_interadm

# 4. MOTOR DE BANDERAS ROJAS (Calibrado)
# Bandera 1: Sin licitacion abierta SOLO para contratos operativos (>= $50M) y no prestacion de servicios
if "modalidad_de_contratacion" in df_limpio.columns:
    es_directa_o_especial = df_limpio["modalidad_de_contratacion"].str.contains(
        "Directa|Especial", case=False, na=False
    )
    df_limpio["FLAG_Sin_Licitacion"] = (
        es_directa_o_especial
        & (~df_limpio["Es_Prestacion_Servicios"])
        & (df_limpio["valor_del_contrato"] >= 50_000_000)
    )
else:
    df_limpio["FLAG_Sin_Licitacion"] = False

# Bandera 2: Contrato de alto monto (>= $500M)
df_limpio["FLAG_Alto_Monto"] = df_limpio["valor_del_contrato"] >= 500_000_000

# Bandera 3: Concentracion de proveedor SOLO para operadores privados (excluye convenios interadministrativos)
if "documento_proveedor" in df_limpio.columns:
    privados = df_limpio[~df_limpio["Es_Convenio_Interadministrativo"]]
    conteo_privados = privados["documento_proveedor"].value_counts()
    df_limpio["Contratos_Mismo_Proveedor"] = (
        df_limpio["documento_proveedor"].map(conteo_privados).fillna(0).astype(int)
    )
    df_limpio.loc[df_limpio["Es_Convenio_Interadministrativo"], "Contratos_Mismo_Proveedor"] = 0
    df_limpio["FLAG_Concentracion"] = (
        (~df_limpio["Es_Convenio_Interadministrativo"])
        & (df_limpio["Contratos_Mismo_Proveedor"] >= 3)
    )
else:
    df_limpio["Contratos_Mismo_Proveedor"] = 0
    df_limpio["FLAG_Concentracion"] = False

df_limpio["Total_Banderas_Rojas"] = (
    df_limpio["FLAG_Sin_Licitacion"].astype(int)
    + df_limpio["FLAG_Alto_Monto"].astype(int)
    + df_limpio["FLAG_Concentracion"].astype(int)
)

# 5. BANDERAS NEGRAS Y SEMAFORO POKA-YOKE
valor_no_positivo = df_limpio["valor_del_contrato"] <= 0
estado_activo = (
    df_limpio["estado_contrato"]
    .astype(str)
    .str.contains("Activo|Ejecucion|Ejecución|Celebrado", case=False, na=False)
    if "estado_contrato" in df_limpio.columns
    else pd.Series(False, index=df_limpio.index)
)

fecha_vacia = (
    df_limpio["fecha_de_firma"].isna()
    | df_limpio["fecha_de_firma"].astype(str).str.strip().isin(["", "None", "nan", "NaT"])
    if "fecha_de_firma" in df_limpio.columns
    else pd.Series(True, index=df_limpio.index)
)

ubicacion_indefinida = pd.Series(False, index=df_limpio.index)
for col_ubi in ["departamento", "ciudad"]:
    if col_ubi in df_limpio.columns:
        ubicacion_indefinida = (
            ubicacion_indefinida
            | df_limpio[col_ubi].isna()
            | df_limpio[col_ubi].astype(str).str.strip().isin(["", "None", "nan", "No Definido"])
        )

df_limpio["FLAG_Bandera_Negra"] = (
    (valor_no_positivo & estado_activo)
    | ((df_limpio["Total_Banderas_Rojas"] >= 2) & (fecha_vacia | ubicacion_indefinida))
)

dato_incompleto = fecha_vacia | ubicacion_indefinida

def clasificar_semaforo(row_idx):
    if bool(df_limpio.loc[row_idx, "FLAG_Bandera_Negra"]) or int(df_limpio.loc[row_idx, "Total_Banderas_Rojas"]) > 0:
        return "🔴 Rojo"
    if bool(dato_incompleto.loc[row_idx]):
        return "🟡 Amarillo"
    return "🟢 Verde"

df_limpio["Semaforo_PokaYoke"] = [clasificar_semaforo(i) for i in df_limpio.index]

df_limpio = df_limpio.sort_values(
    by=["FLAG_Bandera_Negra", "Total_Banderas_Rojas", "valor_del_contrato"],
    ascending=[False, False, False]
)

# 6. Exportacion a CSV
os.makedirs("datos", exist_ok=True)
ruta_csv = "datos/auditoria_pae_secop.csv"
df_limpio.to_csv(ruta_csv, index=False, encoding="utf-8-sig")
print(f"CSV guardado exitosamente en '{ruta_csv}'.")

# 7. GENERACION AUTOMATICA DEL REPORTE SEMANAL (Markdown)
os.makedirs("reportes", exist_ok=True)
fecha_corte = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
fechas_validas = pd.to_datetime(df_limpio["fecha_de_firma"], errors="coerce")
f_min = fechas_validas.min().strftime("%Y-%m-%d") if fechas_validas.notna().any() else "N/A"
f_max = fechas_validas.max().strftime("%Y-%m-%d") if fechas_validas.notna().any() else "N/A"

sem_counts = df_limpio["Semaforo_PokaYoke"].value_counts()
n_rojo = int(sem_counts.get("🔴 Rojo", 0))
n_amarillo = int(sem_counts.get("🟡 Amarillo", 0))
n_verde = int(sem_counts.get("🟢 Verde", 0))
n_criticos = int((df_limpio["Total_Banderas_Rojas"] >= 2).sum())
n_negras = int(df_limpio["FLAG_Bandera_Negra"].sum())
n_ps = int(df_limpio["Es_Prestacion_Servicios"].sum())
n_interadm = int(df_limpio["Es_Convenio_Interadministrativo"].sum())

top_dept = (
    df_limpio.groupby("departamento")
    .agg(
        contratos=("valor_del_contrato", "count"),
        monto=("valor_del_contrato", "sum"),
        negras=("FLAG_Bandera_Negra", "sum"),
    )
    .sort_values("monto", ascending=False)
    .head(5)
)

top_privados = (
    df_limpio[~df_limpio["Es_Convenio_Interadministrativo"]]
    .groupby("proveedor_adjudicado")
    .agg(
        contratos=("valor_del_contrato", "count"),
        entidades=("nombre_entidad", "nunique"),
        monto=("valor_del_contrato", "sum"),
    )
    .sort_values(["contratos", "monto"], ascending=[False, False])
    .head(5)
)

top_alertas = df_limpio.head(10)

lineas = [
    "# Reporte Semanal de Auditoría Ciudadana PAE — SECOP II",
    f"**Fecha de generación:** {fecha_corte}  ",
    f"**Rango de fechas de firma en el corte:** {f_min} a {f_max}\n",
    "## 1. Radiografía del corte",
    "| Indicador | Valor |",
    "| :--- | :--- |",
    f"| **Contratos analizados** | {len(df_limpio):,} |",
    f"| **Valor total acumulado** | ${df_limpio['valor_del_contrato'].sum():,.0f} COP |",
    f"| **Mediana / Promedio** | ${df_limpio['valor_del_contrato'].median():,.0f} / ${df_limpio['valor_del_contrato'].mean():,.0f} COP |",
    f"| **Semáforo Poka-Yoke** | 🔴 Rojo: {n_rojo} · 🟡 Amarillo: {n_amarillo} · 🟢 Verde: {n_verde} |",
    f"| **Alertas críticas (≥ 2 Banderas Rojas)** | {n_criticos} |",
    f"| **Banderas Negras** | {n_negras} |",
    f"| **Contratos de Prestación de Servicios (filtrados de alerta directa)** | {n_ps} |",
    f"| **Convenios Interadministrativos (excluidos de concentración privada)** | {n_interadm} |",
    f"| **Vacíos de trazabilidad** | {int(fecha_vacia.sum())} sin fecha · {int(ubicacion_indefinida.sum())} ubicación indefinida · {int(valor_no_positivo.sum())} con valor $0 |\n",
    "## 2. Top 5 Departamentos por monto",
    "| Departamento | Contratos | Monto total (COP) | Banderas Negras |",
    "| :--- | :---: | :---: | :---: |",
]

for dep, r in top_dept.iterrows():
    lineas.append(f"| {dep} | {int(r['contratos'])} | ${r['monto']:,.0f} | {int(r['negras'])} |")

lineas += [
    "\n## 3. Top 5 Operadores Privados por concentración de contratos",
    "| Proveedor adjudicado | Contratos | Entidades distintas | Monto acumulado (COP) |",
    "| :--- | :---: | :---: | :---: |",
]

for prov, r in top_privados.iterrows():
    lineas.append(f"| {prov} | {int(r['contratos'])} | {int(r['entidades'])} | ${r['monto']:,.0f} |")

lineas += [
    "\n## 4. Top 10 Contratos prioritarios para revisión de expediente (letra pequeña)",
    "| Semáforo | Negra | Rojas | Entidad | Departamento | Proveedor | Valor (COP) | Enlace |",
    "| :---: | :---: | :---: | :--- | :--- | :--- | :---: | :---: |",
]

for _, r in top_alertas.iterrows():
    negra_txt = "⬛" if r["FLAG_Bandera_Negra"] else "—"
    enlace = f"[SECOP]({r['urlproceso']})" if str(r.get("urlproceso", "")).startswith("http") else "N/A"
    lineas.append(
        f"| {r['Semaforo_PokaYoke']} | {negra_txt} | {int(r['Total_Banderas_Rojas'])} | "
        f"{r.get('nombre_entidad', '')} | {r.get('departamento', '')} | "
        f"{r.get('proveedor_adjudicado', '')} | ${r['valor_del_contrato']:,.0f} | {enlace} |"
    )

lineas += [
    "\n---",
    "*Nota metodológica: Este reporte es un radar de priorización basado en datos abiertos de `datos.gov.co` (SECOP II). "
    "No constituye dictamen legal ni atribuye intencionalidad. Toda alerta debe verificarse en el expediente original (estudios previos, anexos técnicos y adiciones).*"
]

ruta_reporte = "reportes/ultimo_reporte.md"
with open(ruta_reporte, "w", encoding="utf-8") as f:
    f.write("\n".join(lineas))

print(f"Reporte semanal generado exitosamente en '{ruta_reporte}'.")
