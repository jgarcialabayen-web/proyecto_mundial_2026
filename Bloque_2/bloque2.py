import pandas as pd
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt
import seaborn as sns
import plotly.express as px
import streamlit as st
import plotly.graph_objects as go


eventos = pd.read_excel("eventosWC26_sol.xlsx")
partidos = pd.read_excel("partidosWC26_sol.xlsx")
partidos["ronda"] = partidos["ronda"].str.strip() # porque sino no se muestran los cuartos de final en el segundo grafico del analisis 1, puesto que en el xcell, hay un espacio
jugadores = pd.read_excel("jugadoresWC26_sol.xlsx")

st.set_page_config(
    page_title="ANALISIS SOBRE PARTIDOS, JUGADORES Y EVENTOS",
    layout="wide"
)
#Análisis 1, ventanas de partidos
st.header("Análisis 1: Ventanas de Partidos")
options = range(1,105)
index_partido = st.selectbox("Introduce el id del partido: (1-104)",options) #partido escogido para el primer gráfico
eventos_partido = eventos[eventos['index_partido'] == index_partido]
eventos_partido["conteo"] = 1
# Pimer gráfico: grafico de barras
fig = px.bar(eventos_partido,
            x = "minuto_evento",
            y = "conteo",
            color = "tipo_evento",
            hover_data = ["nombre_jugador", "minuto_evento"],
            labels = {"nombre_jugador":"Jugador", "minuto_evento":"Minuto"},
            title= f"Gráfico de Barras de los eventos")

fig.update_traces(marker_line_width=0)
st.plotly_chart(fig, use_container_width=True)

# Segundo gráfico: mapa de calor
fases = ["Group Stage", "Round of 32", "Round of 16", "Quarter-finals", "Semi-finals", "Third-place match", "Final" ]
eventos_options = ["Goal", "Assist", "Yellow Card", "Red Card", "VAR Review", "Penalty Shootout Goal", "Penalty Shootout Miss"]

col1, col2 = st.columns(2)
with col1:
    fases_elegidas = st.multiselect("Seleccione la ronda(s):", options=fases, default=fases)
with col2:
    eventos_elegidos = st.multiselect("Seleccione el tipo de evento(s):", options=eventos_options, default=eventos_options)


condicion = partidos["ronda"].isin(fases_elegidas)
partidos_filtrados = partidos.loc[condicion]
indices_validos = partidos_filtrados["index_partido"]
cond_index = eventos["index_partido"].isin(indices_validos)
cond_evento = eventos["tipo_evento"].isin(eventos_elegidos)

eventos_fase = eventos[(cond_index) & (cond_evento)]

if not eventos_fase.empty:
    fig2 = px.density_heatmap(eventos_fase, 
            x="minuto_evento", 
            y="tipo_evento", 
            labels={"minuto_evento": "Minuto", "tipo_evento": "Evento"},
            title="Mapa de calor de eventos")

    st.plotly_chart(fig2, use_container_width=True)
else:
    st.warning("No hay datos para la combinación elegida")

st.info("A partir del mapa de calor creado con streamlit, que permite seleccionar las diferentes opciones de tipos de evento, se puede observar fácilmente que \
    en general, en el intervalo de tiempo de 40-60 minutos se produce el mayor número de goles y las segundas partes suelen ser más entretenidas porque se puede\
    ver que a partir del minuto 45 los colores son más oscuros(ya que hay mayor concentración de eventos de casi todos los tipos). ). Además, se puede observar que las prorrogas aunque parezca que no son entretenidas \
porque no hay gran densidad de eventos, estas si que lo son ya que la baja densidad se debe a que no hubo muchos encuentros en los que se llegó a la prórroga. Sin embargo, si que son entretenidas ya que en cuanto a eventos por minuto son bastante densas.")

# Tercer gráfico: Gráfico circular

selecciones = []
for sele in eventos["seleccion_evento"].unique():
    selecciones.append(sele)
equipo = st.selectbox("Introduce el nombre de la selección de fútbol:", selecciones)
partidos_seleccion_elegida = (partidos["seleccion_local"] == equipo) | (partidos["seleccion_visitante"] == equipo)
partidos_sacados = partidos.loc[partidos_seleccion_elegida]
lista_indices = partidos_sacados["index_partido"]
condicion_eventos = eventos["index_partido"].isin(lista_indices)
eventos_totales = eventos[condicion_eventos]

#Separar entre a favor y en contra para poder etiquetarlos bien 
cond_favor = eventos_totales["seleccion_evento"] == equipo
eventos_favor = eventos_totales[cond_favor].copy()
eventos_favor["Categoria"] = eventos_favor["tipo_evento"] + " a favor"

cond_contra = eventos_totales["seleccion_evento"] != equipo
eventos_contra = eventos_totales[cond_contra].copy()
eventos_contra["Categoria"] = eventos_contra["tipo_evento"] + " en contra"

eventos_clasificados = pd.concat([eventos_favor, eventos_contra])

conteo_eventos = eventos_clasificados["Categoria"].value_counts().reset_index()

#renombramos las columnas para que plotly las entienda bien
conteo_eventos.columns = ["Categoria_Evento", "Cantidad"]


if not conteo_eventos.empty:
    fig3 = px.pie(conteo_eventos,
                names="Categoria_Evento", 
                values = "Cantidad",
                hole=0.4, #para que sea del estilo del gráfico de la diapositiva 8
                title=f"Balance de eventos realizados por {equipo}")

    st.plotly_chart(fig3,  use_container_width=True)
else:
    st.warning("No se han encontrado eventos para esta selección")


#Análisis 2: Rendimiento de Jugadores Clave
#Primer gráfico: scatterplot
st.header("Análisis 2. Rendimiento de Jugadores")
jugadores_180 = jugadores[jugadores["minutos_jugados"] >= 180].copy()

tipo_filtro = st.radio(
    "Elige por qué criterio quieres filtrar:",
    ["Todos", "Selección Nacional", "Partidos Jugados", "Posición"]
)

if tipo_filtro == "Todos":
    jugadores_filtrado = jugadores_180
    seleccionado = "Todos (>= 180 min)"
elif tipo_filtro == "Selección Nacional":
    opciones = sorted(jugadores_180["seleccion_nacional"].unique())
    seleccionado = st.selectbox("Elige la Selección:", opciones)
    jugadores_filtrado = jugadores_180[jugadores_180["seleccion_nacional"] == seleccionado]
elif tipo_filtro == "Partidos Jugados":
    opciones = sorted(jugadores_180["partidos_jugados"].unique())
    # Convertimos a int por si acaso y ordenamos
    seleccionado = st.selectbox("Elige el número de partidos jugados en el torneo:", opciones)
    jugadores_filtrado = jugadores_180[jugadores_180["partidos_jugados"] == seleccionado]
elif tipo_filtro == "Posición":
    opciones = sorted(jugadores_180["posicion"].unique())
    seleccionado = st.selectbox("Elige la Posición:", opciones)
    jugadores_filtrado = jugadores_180[jugadores_180["posicion"] == seleccionado]

# 1. Calculamos y mostramos la correlación en pantalla para responder a la pregunta del enunciado
if len(jugadores_filtrado) > 1:
    corr_val = jugadores_filtrado["valor_mercado"].corr(jugadores_filtrado["calificacion_media"])
    st.metric(label="Correlación de Pearson (r)", value=f"{corr_val:.4f}")
else:
    st.warning("No hay suficientes jugadores en este filtro para calcular la correlación.")

# 2. Generamos el gráfico de dispersión
fig4 = px.scatter(
    jugadores_filtrado,
    x="valor_mercado",
    y="calificacion_media",
    hover_data=["nombre_jugador", "posicion", "seleccion_nacional"],
    labels={
        "valor_mercado": "Valor de Mercado (Millones €)", 
        "calificacion_media": "Calificación Media (sobre 10)"
    },
    title=f"Valor vs Calificación (Filtro: {seleccionado})"
)
st.plotly_chart(fig4, use_container_width=True)

st.info(" A partir del gráfico de dispersion y aplicando todos los filtros diferentes, se puede concluir que las dos variables si que están ligeramente relacionadas. Sin embargo,\
 se puede observar que en ocasiones, jugadores con una valoración media muy baja tienen un gran valor de mercado, mientras que otros jugadores con menor valor de mercado\
 tienen una mejor valoración media. Por lo tanto, en conclusion, aunque el valor del mercado si está moderadamente relacionado con la valoración media, se puede afirmar\
que existen muchos valores atípicos también.")

# Segundo gráfico: metricas + gráfico de barras
min_minutos = st.slider("Minutos mínimos jugados para el Top 15:", min_value=1, max_value=700, value=180, step=10)

# 2. Calculamos el ranking de mercado sobre TODOS los jugadores antes de filtrar
jugadores_ranking = jugadores.sort_values(by="valor_mercado", ascending=False).copy()
jugadores_ranking["ranking_mercado"] = range(1, len(jugadores_ranking) + 1)
# Evitamos duplicados en el eje X (hay varios jugadores que se llaman igual, como "Mc")
jugadores_ranking["jugador_unico"] = jugadores_ranking["nombre_jugador"] + " (" + jugadores_ranking["seleccion_nacional"] + ")"

# Filtramos por los minutos seleccionados en el slider
jug_validos = jugadores_ranking[jugadores_ranking["minutos_jugados"] >= min_minutos].copy()

opciones_metrica = [
    "goles/minuto", 
    "goles+asistencias/minuto",
    "asistencias/minuto",
    "goles_concedidos/minuto",
    "tarjetas_amarillas/minuto",
    "tarjetas_rojas/minuto",
    "métrica agregada ponderada"
]
metrica = st.selectbox("Seleccione el tipo de métrica:", opciones_metrica)

if metrica == "goles/minuto":
    jug_validos["metrica"] = jug_validos["goles"] / jug_validos["minutos_jugados"]
elif metrica == "goles+asistencias/minuto":
    jug_validos["metrica"] = (jug_validos["asistencias"] + jug_validos["goles"]) / jug_validos["minutos_jugados"]
elif metrica == "asistencias/minuto":
    jug_validos["metrica"] = jug_validos["asistencias"] / jug_validos["minutos_jugados"]
elif metrica == "goles_concedidos/minuto":
    jug_validos["metrica"] = jug_validos["goles_concedidos"] / jug_validos["minutos_jugados"]
elif metrica == "tarjetas_amarillas/minuto":
    jug_validos["metrica"] = jug_validos["tarjetas_amarillas"] / jug_validos["minutos_jugados"]
elif metrica == "tarjetas_rojas/minuto":
    jug_validos["metrica"] = jug_validos["tarjetas_rojas"] / jug_validos["minutos_jugados"]
elif metrica == "métrica agregada ponderada":
    # 3. Corrección de la métrica agregada: se SUMA el impacto ofensivo y se RESTA el negativo
    jug_validos["metrica"] = (
        3.0 * jug_validos["goles"] 
        + 2.0 * jug_validos["asistencias"] 
        - 0.5 * jug_validos["goles_concedidos"] 
        - 1.0 * jug_validos["tarjetas_amarillas"] 
        - 3.0 * jug_validos["tarjetas_rojas"]
    ) / jug_validos["minutos_jugados"]

top15 = jug_validos.sort_values(by="metrica", ascending=False).head(15).copy()
# Creamos la etiqueta visible del ranking para que aparezca junto a la barra (requisito del enunciado)
top15["etiqueta_ranking"] = top15["ranking_mercado"].astype(str) + "º VM"

fig5 = px.bar(
    top15,
    x="jugador_unico",
    y="metrica",
    text="etiqueta_ranking",  # Imprime el texto directamente en el gráfico
    hover_data=["ranking_mercado", "valor_mercado", "minutos_jugados", "goles", "asistencias"],
    labels={"jugador_unico": "Jugador", "metrica": metrica, "ranking_mercado": "Ranking de Mercado"},
    title=f"Top 15 jugadores por {metrica} (Mín. {min_minutos} min)"
)
fig5.update_traces(textposition="outside") # Coloca el texto de ranking justo encima de la barra
# Damos algo de margen arriba para que el texto no se corte
fig5.update_layout(margin=dict(t=50))
st.plotly_chart(fig5, use_container_width=True)

st.info("A partir del gráfico de barras para cada una de las metricas establecidas, se puede observar que los jugadores más valiosos no coinciden necesariamente con\
        los jugadores que tienen mejor rendimiento.")

# Tercer gráfico: gráfico de burbujas
opciones_burbuja = ["Selección", "Posición"]
op = st.selectbox("Seleccione:",opciones_burbuja)
if op == "Selección":
    opciones = jugadores["seleccion_nacional"].unique()
    sele = st.selectbox("Seleccione la selección:",opciones)
    df = jugadores[jugadores["seleccion_nacional"] == sele].copy()
elif op == "Posición":
    opciones = jugadores["posicion"].unique()
    posi = st.selectbox("Seleccione la posición:", opciones)
    df = jugadores[jugadores["posicion"] == posi].copy()
df["ha_marcado"] = "No"
cond_goles = df["goles"] > 0
df.loc[cond_goles, "ha_marcado"] = "Si"
fig6 = px.scatter(df,
                x= "calificacion_media",
                y = "minutos_jugados",
                size = "valor_mercado",
                color = "ha_marcado",
                hover_data = ["nombre_jugador"],
                labels = {"nombre_jugador":"Jugador"},
                title = "Relación entre valoracion_media y minutos_jugados")
st.plotly_chart(fig6, use_container_width=True)

st.info("A partir del gráfico de burbujas, se puede afirmar que sí que se observan casos. En primer lugar, se puede observar que hay\
         casos en los que jugadores de alto nivel (gran valor de mercado) simbolizados con burbujas grandes están desplazados hacia la\
         izquierda (baja calificación) reflejando infrarrendimiento. También pasa lo contrario, casos en los que burbujas pequeñas\
         (bajo valor de mercado) están desplazadas hacia la derecha(alta calificación), reflejando sobrerrendimiento. ")

#Analisis 3: Impacto Arbitral 
st.header("Análisis 3: Impacto Arbitral ")
#Primer grafico: gráfico de cajas

eventos_tarjetas = eventos[(eventos["tipo_evento"] == "Yellow Card") | (eventos["tipo_evento"] == "Red Card")]

tarjetas_count = eventos_tarjetas.groupby("index_partido").size().reset_index(name="numero_tarjetas")
df_boxplot = partidos.merge(tarjetas_count, on="index_partido", how="left")
df_boxplot["numero_tarjetas"] = df_boxplot["numero_tarjetas"].fillna(0)  # para no perder los partidos en los que no hubo tarjetas

fig7 = px.box(df_boxplot,
              x = "ronda",
              y = "numero_tarjetas",
              hover_data=["index_partido"],
              points="all", # para ver todos los puntos individuales sobre las cajas
              title="Distribución de tarjetas por partido según la ronda")
st.plotly_chart(fig7, use_container_width=True)

st.info("A partir de los boxplots, se puede observar que la mediana de tarjetas se mantiene bastante constante durante la fase de\
        grupos, octavos y cuartos de final aunque existe una ligera bajada en la dispersión y mediana durante los dieciseisavos de\
        final(round of 32). También se puede observar que en ambas semifinales hubo un valor de 3 tarjetas en total y que en el partido\
        de tercer y cuarto puesto no hubo ninguna. Esto tiene sentido porque al ser un partido de menor intensidad y competitividad\
        ya que no había gran cosa en juego, el arbitraje probablemente fue menos estricto. Por último, si se puede ver que en la final\
        hubo un valor atípico de 8 tarjetas en total, lo que refleja la alta tensión e intensidad del partido más importante del torneo.\
        Sin embargo, al tratarse de un partido único, no demuestra un cambio en el criterio arbitral. En conclusión, no se puede afirmar\
        que hubo un cambio en el criterio arbitral conforme se avanzaban en las fases del torneo.")

# Segundo grafico: 
indice_arbitral = {"Yellow Card":1, "Red Card":3, "VAR Review":1, "Goal":0.2}
eventos_intervencion = eventos[eventos["tipo_evento"].isin(indice_arbitral.keys())].copy()
eventos_intervencion["puntos_indice"] = eventos_intervencion["tipo_evento"].map(indice_arbitral)

indice_por_partido = eventos_intervencion.groupby("index_partido")["puntos_indice"].sum().reset_index(name="indice_arbitral")
 
df_arbitros = partidos.merge(indice_por_partido, on="index_partido", how="left")
df_arbitros["indice_arbitral"] = df_arbitros["indice_arbitral"].fillna(0)

rondas_disponibles = ["Todas"] + list(df_arbitros["ronda"].unique())
ronda_sel = st.selectbox("Seleccione la ronda:", rondas_disponibles)

equipos_disponibles = ["Todos"] + list(pd.concat([df_arbitros["seleccion_local"], df_arbitros["seleccion_visitante"]]).unique())
equipo_sel = st.selectbox("Seleccione el equipo:", equipos_disponibles)

df_filtrado = df_arbitros.copy()
if ronda_sel != "Todas":
    df_filtrado = df_filtrado[df_filtrado["ronda"] == ronda_sel]

if equipo_sel != "Todos":
    cond_equipo = (df_filtrado["seleccion_local"] == equipo_sel) | (df_filtrado["seleccion_visitante"] == equipo_sel)
    df_filtrado = df_filtrado[cond_equipo]

# Calculamos tanto la media filtrada como la media global para que tenga sentido analítico
media_global_arbitros = df_arbitros.groupby("arbitro_partido")["indice_arbitral"].mean().reset_index(name="media_global")
media_filtrada_arbitros = df_filtrado.groupby("arbitro_partido").agg(media_indice=("indice_arbitral", "mean")).reset_index()

df_plot = df_filtrado.merge(media_filtrada_arbitros, on="arbitro_partido", how="left").merge(media_global_arbitros, on="arbitro_partido", how="left")

# Gráfico base con los puntos de cada partido
fig8 = px.scatter(
    data_frame=df_plot,
    y="arbitro_partido",
    x="indice_arbitral",
    hover_data=["media_indice", "media_global", "index_partido"],
    title="Índice de intervención arbitral por partido y media por árbitro"
)

# Añadimos visualmente la media global del árbitro (rombo rojo) para cumplir el requisito
resumen_arb = df_plot[["arbitro_partido", "media_global"]].drop_duplicates()
fig8.add_trace(
    go.Scatter(
        x=resumen_arb["media_global"],
        y=resumen_arb["arbitro_partido"],
        mode="markers",
        marker=dict(symbol="diamond", size=10, color="red"),
        name="Media global del árbitro"
    )
)

# Altura dinámica: si hay muchos árbitros crece, si hay pocos se queda en 400px
fig8.update_layout(height=max(400, len(resumen_arb) * 25))

st.plotly_chart(fig8, use_container_width=True)

st.info("A través del gráfico de puntos y filtrando por cada selección de la competición, se puede observar qué arbitros han sido\
        los más severos y estrictos con ellas, y cuales menos. También se puede observar si alguno de los árbitros que les ha \
        arbitrado más de una vez ha repetido un comportamiento en concreto, ya sea a favor o en contra. En cuanto a ejemplos concretos\
        se puede observar que hay árbitros excepcionalmente estrictos como Wilton Sampaio(13.4 indice_arbitral) o Cristián Garay(10.2).\
        Además se ha observado algún comportamiento reiterado en varias ocasioens. Por ejemplo, Clément Turpin mantuvo un comportamiento\
        muy permisivo (1.2 y 1.6) durante dos partidos a favor de inglaterra y Espen Eskas con España también arbitró varias veces en su\
        favor(1.6 y 2.8). Otros arbitros como Alireza Faghani cambió drásticamente su nivel de permisividad con Inglaterra, siendo\
        muy estricto durante un partido (12) y permisivo durante otro (3.4). Por último, es importante recalcar que esto no implica \
        directamente un comportamiento de favoritismo ni de mania ya que se puede deber a eventos objetivos del partido. ")