import pandas as pd
import streamlit as st

st.set_page_config(
    page_title="Auditoría PAE - SECOP II",
    page_icon="📊",
    layout="wide",
)

with st.expander("📘 Metodología, Semáforo Poka-Yoke y Límites del Modelo (Transparencia)"):
    st.markdown("""
    **1. Qué es este tablero (y qué no es):**
    Es un radar de priorización ciudadana basado en datos abiertos de SECOP II (`datos.gov.co`). **No emite veredictos legales ni afirma intencionalidad**; señala patrones o inconsistencias para revisar en el expediente (`urlproceso`).

    **2. Semáforo *Poka-Yoke*:**
    * **🟢 Verde:** Campos clave presentes y consistentes, sin banderas rojas ni negras activas en las reglas actuales (*no equivale a auditoría completa ni garantía de probidad*).
    * **🟡 Amarillo:** Faltan datos o hay valores ambiguos/indefinidos (ej. fecha de firma vacía o ubicación *"No Definido"*). Alerta de trazabilidad incompleta.
    * **🔴 Rojo:** Presenta una o más **Banderas Rojas** o una **Bandera Negra**; requiere revisión prioritaria.

    **3. Reglas de Banderas Rojas y Bandera Negra:**
    * **Sin licitación abierta (`FLAG_Sin_Licitacion`):** Modalidad de contratación directa o régimen especial según SECOP II.
    * **Alto monto (`FLAG_Alto_Monto`):** Valor del contrato `>= $500.000.000 COP`.
    * **Concentración (`FLAG_Concentracion`):** Mismo `documento_proveedor` con `>= 3` contratos en la muestra consultada.
    * **Bandera Negra (`FLAG_Bandera_Negra`):** Inconsistencia crítica objetiva (ej. valor `<= 0` en estado activo/ejecución, o alerta `>= 2` combinada con fecha o ubicación indefinida).

    **4. Sesgo de superficie y "letra pequeña":**
    Los datos tabulares no muestran anexos técnicos, estudios previos, adiciones, prórrogas ni posible fraccionamiento contractual. Verifica siempre los documentos del proceso en SECOP II.
    """)
    
CSV_URL = (
    "https://raw.githubusercontent.com/veeduriaseguridadalimentariaco-code/"
    "auditoria-pae-secop/main/datos/auditoria_pae_secop.csv"
)


@st.cache_data(ttl=3600)
def cargar_datos(url: str) -> pd.DataFrame:
    df = pd.read_csv(url)
    if "valor_del_contrato" in df.columns:
        df["valor_del_contrato"] = pd.to_numeric(
            df["valor_del_contrato"], errors="coerce"
        ).fillna(0)
    if "Total_Banderas_Rojas" in df.columns:
        df["Total_Banderas_Rojas"] = pd.to_numeric(
            df["Total_Banderas_Rojas"], errors="coerce"
        ).fillna(0).astype(int)
    return df


st.title("Auditoría Ciudadana PAE — SECOP II")
st.caption(
    "Consulta interactiva de contratos relacionados con Alimentación Escolar / PAE "
    "y motor de banderas rojas a partir de datos abiertos de datos.gov.co."
)

try:
    df = cargar_datos(CSV_URL)
except Exception as exc:
    st.error(f"No fue posible cargar el archivo CSV desde GitHub: {exc}")
    st.stop()

# Filtros en la barra lateral
st.sidebar.header("Filtros")

df_filtrado = df.copy()

if "departamento" in df_filtrado.columns:
    departamentos = sorted(
        df_filtrado["departamento"].dropna().astype(str).unique().tolist()
    )
    dept_sel = st.sidebar.multiselect("Departamento", departamentos)
    if dept_sel:
        df_filtrado = df_filtrado[
            df_filtrado["departamento"].astype(str).isin(dept_sel)
        ]

if "modalidad_de_contratacion" in df_filtrado.columns:
    modalidades = sorted(
        df_filtrado["modalidad_de_contratacion"]
        .dropna()
        .astype(str)
        .unique()
        .tolist()
    )
    mod_sel = st.sidebar.multiselect("Modalidad de contratación", modalidades)
    if mod_sel:
        df_filtrado = df_filtrado[
            df_filtrado["modalidad_de_contratacion"].astype(str).isin(mod_sel)
        ]

min_banderas = st.sidebar.slider(
    "Mínimo de banderas rojas", min_value=0, max_value=3, value=0
)
if "Total_Banderas_Rojas" in df_filtrado.columns:
    df_filtrado = df_filtrado[
        df_filtrado["Total_Banderas_Rojas"] >= min_banderas
    ]

# Métricas principales
col1, col2, col3, col4 = st.columns(4)
total_contratos = len(df_filtrado)
monto_total = (
    df_filtrado["valor_del_contrato"].sum()
    if "valor_del_contrato" in df_filtrado.columns
    else 0
)
criticos = (
    int((df_filtrado["Total_Banderas_Rojas"] >= 2).sum())
    if "Total_Banderas_Rojas" in df_filtrado.columns
    else 0
)
sin_licitacion = (
    int(df_filtrado["FLAG_Sin_Licitacion"].fillna(False).astype(bool).sum())
    if "FLAG_Sin_Licitacion" in df_filtrado.columns
    else 0
)

col1.metric("Contratos en vista", f"{total_contratos:,}")
col2.metric("Valor acumulado (COP)", f"${monto_total:,.0f}")
col3.metric("Alertas críticas (≥ 2)", f"{criticos:,}")
col4.metric("Sin licitación abierta", f"{sin_licitacion:,}")

st.divider()

# Tabla de resultados
columnas_visibles = [
    c
    for c in [
        "Total_Banderas_Rojas",
        "nombre_entidad",
        "departamento",
        "ciudad",
        "modalidad_de_contratacion",
        "proveedor_adjudicado",
        "valor_del_contrato",
        "fecha_de_firma",
        "urlproceso",
    ]
    if c in df_filtrado.columns
]

st.subheader("Detalle de contratos")
st.dataframe(
    df_filtrado[columnas_visibles],
    use_container_width=True,
    hide_index=True,
)
