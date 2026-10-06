import pandas as pd
from pathlib import Path
import numpy as np
import re
from sklearn.linear_model import LinearRegression
import matplotlib.pyplot as plt

carpeta = Path("datasetsWC26") #Ruta relativa al directorio desde el que ejecutas el programa
datasets = {}

for ruta in sorted(carpeta.glob("*.csv")):
    print(f"\nARCHIVO:   {ruta.name}")

    #Averiguar el separador leyendo solo la primera línea
    with open(ruta, "r", encoding="utf-8") as f:
        primera_linea = f.readline()

        #Comparamos si hay más ';' que ','
        if primera_linea.count(";") > primera_linea.count(","):
            separador = ";"
        else:
            separador = ","

    try:
        #intentamos primero con UTF-8 (el estándar ideal)
        df = pd.read_csv(ruta, sep=separador, encoding="utf-8")
    except UnicodeDecodeError:
        try:
            #Si falla, es altamente probable que sea Mac OS Roman por los caracteres que muestras
            df = pd.read_csv(ruta, sep=separador, encoding="mac_roman")
        except UnicodeDecodeError:
            #Opción de rescate
            df = pd.read_csv(ruta, sep=separador, encoding="latin1")

    #Leer el DataFrame usando el separador detectado
    df = pd.read_csv(ruta, sep=separador, encoding="utf-8")
    datasets[ruta.stem] = df


    print(df.head())
    df.info()
    print(f"dimension ={df.ndim}")

    print("\nNULOS POR COLUMNA:")
    print(df.isna().sum())

    print("\nFILAS DUPLICADAS:", df.duplicated().sum())


partidos_raw = datasets["matches_mundial2026"]
tournament_stages = datasets["tournament_stages"]
index_referees = datasets["index_referees"]
worldcup_venues = datasets["worldcup_venues"]
national_teams26 = datasets["2026nationalteams"]

#Creación de DataFrame partidos
partidos = pd.merge(
    partidos_raw,
    index_referees[["referee_id", "name"]],
    on="referee_id",
    how="left"
)

partidos = pd.merge(
    partidos,
    tournament_stages[["stage_id", "stage_name"]],
    on="stage_id",
    how="left"
)

partidos = pd.merge(
    partidos,
    worldcup_venues[["venue_id", "stadium_name", "city", "country"]],
    on="venue_id",
    how="left"
)

partidos = pd.merge(
    partidos,
    national_teams26[["team_id", "team_name"]],
    left_on="home_team_id",
    right_on="team_id",
    how="left"
)
partidos = partidos.rename(columns={"team_name": "seleccion_local"})

partidos = pd.merge(
    partidos,
    national_teams26[["team_id", "team_name"]],
    left_on="away_team_id",
    right_on="team_id",
    how="left"
)
partidos = partidos.rename(columns={"team_name": "seleccion_visitante"})

partidos["prorroga"] = "NO"
condicion = (partidos["result_type"] == "AET") | (partidos["result_type"] == "Penalties")
partidos.loc[condicion, "prorroga"] = "SI"

partidos = partidos.rename(columns={
    "date": "fecha_partido",
    "stage_name": "ronda",
    "stadium_name": "estadio",
    "city": "ciudad_partido",
    "country": "pais_partido",
    "home_score": "marcador_local",
    "away_score": "marcador_visitante",
    "home_penalty_score": "penalty_local",
    "away_penalty_score": "penalty_visitante",
    "name": "arbitro_partido"
})

# Conservamos el identificador original para relacionar partidos y eventos
partidos = partidos.set_index("match_id")
partidos.index.name = "index_partido"

partidos = partidos[[
    "fecha_partido", "ronda", "estadio", "ciudad_partido", "pais_partido",
    "seleccion_local", "seleccion_visitante", "marcador_local",
    "marcador_visitante", "prorroga", "penalty_local", "penalty_visitante",
    "arbitro_partido"
]]

# El enunciado indica 0 si no aplica
partidos["penalty_local"] = partidos["penalty_local"].fillna(0)
partidos["penalty_visitante"] = partidos["penalty_visitante"].fillna(0)

# Convertimos a int: la presencia de nulos puede hacer que pandas use float
partidos["penalty_local"] = partidos["penalty_local"].astype(int)
partidos["penalty_visitante"] = partidos["penalty_visitante"].astype(int)


# Creación de DataFrame eventos
squads_players = datasets["2026squads_and_players"]
eventos_raw = datasets["2026match_register"]

eventos = pd.merge(
    eventos_raw,
    squads_players[["player_id", "player_name"]],
    on="player_id",
    how="left"
)

eventos = pd.merge(
    eventos,
    national_teams26[["team_id", "team_name"]],
    on="team_id",
    how="left"
)

eventos = eventos.rename(columns={
    "minute": "minuto_evento",
    "match_id": "index_partido",
    "player_name": "nombre_jugador",
    "event_type": "tipo_evento",
    "team_name": "seleccion_evento"
})

# CAMBIO: conservamos event_id para distinguir eventos diferentes
# aunque coincidan los valores de las demás columnas.
eventos = eventos[[
    "event_id", "minuto_evento", "index_partido", "nombre_jugador",
    "tipo_evento", "seleccion_evento"
]]

eventos.index = range(1, len(eventos) + 1)
eventos.index.name = "index_evento"


# Creación de DataFrame jugadores
jugadores_raw = datasets["2026player_stats"]

jugadores = pd.merge(
    jugadores_raw,
    national_teams26[["team_id", "team_name"]],
    on="team_id",
    how="left"
)

jugadores = pd.merge(
    jugadores,
    squads_players[["player_id", "club_team", "caps", "market_value_eur"]],
    on="player_id",
    how="left"
)

jugadores = jugadores.rename(columns={
    "player_name": "nombre_jugador",
    "team_name": "seleccion_nacional",
    "club_team": "club_jugador",
    "caps": "partidos_seleccion",
    "position": "posicion",
    "market_value_eur": "valor_mercado",
    "matches_played": "partidos_jugados",
    "minutes_played": "minutos_jugados",
    "goals": "goles",
    "assists": "asistencias",
    "shots": "tiros",
    "yellow_cards": "tarjetas_amarillas",
    "red_cards": "tarjetas_rojas",
    "saves": "paradas",
    "goals_conceded": "goles_concedidos",
    "average_rating": "calificacion_media"
})

jugadores = jugadores.set_index("nombre_jugador")

jugadores = jugadores[[
    "seleccion_nacional", "club_jugador", "partidos_seleccion", "posicion",
    "valor_mercado", "partidos_jugados", "minutos_jugados", "goles",
    "asistencias", "tiros", "tarjetas_amarillas", "tarjetas_rojas",
    "paradas", "goles_concedidos", "calificacion_media"
]]


print(partidos.shape)
print(partidos.head(5))
print(partidos.dtypes)

print(eventos.shape)
print(eventos.head(5))
print(eventos.dtypes)

print(jugadores.shape)
print(jugadores.head(5).to_string())  # Mostrar las filas sin recortar
print(jugadores.dtypes)

# Comprobar que todos los eventos tienen un identificador de partido existente
print(
    "Todos los eventos corresponden a partidos existentes:",
    eventos["index_partido"].isin(partidos.index).all()
)


#limpieza partidos
"""Para la limpieza de partidos vamos a ir limpiando nulos por columnas, vemos que tenemos dos nulos en
la columna de árbitros, luego vamos a ver si buscando el partido concreto encontramos la id del árbitro
para obtener su nombre"""

print(partidos.isnull().sum())
print(partidos[partidos["arbitro_partido"].isnull()])

id_Scotland = national_teams26.loc[national_teams26["team_name"] == "Scotland","team_id"].iloc[0]
id_Brazil = national_teams26.loc[national_teams26["team_name"] == "Brazil","team_id"].iloc[0]
print(id_Brazil,id_Scotland)

condicion = (
    (partidos_raw["home_team_id"] == id_Scotland) &
    (partidos_raw["away_team_id"] == id_Brazil)
)

ref_id = partidos_raw.loc[condicion, "referee_id"].iloc[0]
print("ID del árbitro:", ref_id)
"""Vemos que el ID también es Nan luego lo más coherente es dejarlo como desconocido. Vamos a ver el otro caso"""
partidos["arbitro_partido"] = partidos["arbitro_partido"].fillna("desconocido")
"""Al exploralo nos damos cuenta de que es un repetido, por lo que la conclusión es la misma.
Nos damos cuenta además de que tenemos que eliminar los duplicados del df"""
partdos_ini = partidos
partidos = partidos.drop_duplicates()
print(len(partidos),len(partdos_ini))
"""Observamos que hemos pasado de tener 204 filas a tener 104, luego había 100 filas repetidas en el df"""
"""Vamos a revisar que los marcadores, así como los penaltis sean números enteros positivos"""

condicion_pos = (partidos["marcador_local"]< 0) | (partidos["penalty_local"]<0) | (partidos["marcador_visitante"] <0) | (partidos["penalty_visitante"]<0)
print(partidos.loc[condicion_pos])
columnas_numericas = [
    "marcador_local", "marcador_visitante",
    "penalty_local", "penalty_visitante"
]

for columna in columnas_numericas:
    condicion_decimal = partidos[columna] % 1 != 0
    print(partidos.loc[condicion_decimal, columna])
"""En el print vemos que devuelve un empty dataframe, lo que implica que no ha encontrado estos 4 errores posibles."""
"""Vamos a buscar ahora posibles casos en los que tanto local como visitante sean mismo equipo, lo cual se trataría de otro error"""

condicion_mismo = partidos["seleccion_local"] == partidos["seleccion_visitante"]
print(partidos.loc[condicion_mismo])
"""Vuelve a salir empty dataframe luego no ha encontrado ninguna línea en el que se produzca este error"""
"""Por último vamos a revisar que las columnas que contienen variables categóricas estén escritas siempre igual en lo relativo
a los espacios   """

print(partidos["ronda"].unique())
print(partidos["seleccion_local"].unique())
print(partidos["seleccion_visitante"].unique())
print(partidos["prorroga"].unique())
print(partidos["estadio"].unique())
print(partidos["ciudad_partido"].unique())

"""Apreciamos que en columnas como la de prórroga solo encontramos SI y NO como posibles valores, lo cual es correcto,
pero no podemos asegurar que otras columnas con más elementos no contengan un pequeño error, lo que aseguramos también
es que ninguna tiene espacios extra en los extremos, ya que aparece como un conjunto vacío para todas las columnas"""
columnas_texto = [
    "ronda", "estadio", "ciudad_partido", "pais_partido",
    "seleccion_local", "seleccion_visitante",
    "prorroga", "arbitro_partido"
]

for columna in columnas_texto:
    condicion_espacios = (
        partidos[columna] != partidos[columna].str.strip()
    )

    print(f"\nEspacios sobrantes en {columna}:")
    print(partidos.loc[condicion_espacios, columna])

##CAMBIO: 
# Aplicar strip a todas las columnas de texto para eliminar espacios sobrantes
for columna in columnas_texto:
    partidos[columna] = partidos[columna].str.strip()





# Limpieza de eventos
"""Vamos a dividir la limpieza en distintas tareas: búsqueda de nulos y repetidos,
asegurar que las variables numéricas son coherentes y mirar la coherencia
y el estilo de las variables categóricas."""

print(eventos.isnull().sum())

"""Con este bucle mostramos las filas que tienen algún nulo.
Se detectan filas que parecen repetidas y selecciones no válidas
con las otras cuatro columnas vacías."""

for columna in eventos.columns:
    if eventos[columna].isna().any():
        print(f"\nFILAS CON NULOS EN: {columna}")
        print(eventos.loc[eventos[columna].isna()])

# CAMBIO: eliminamos duplicados teniendo en cuenta también event_id.
# Dos eventos con diferente event_id no se eliminan aunque el resto coincida.
eventos = eventos.drop_duplicates()

"""Si nos fijamos en el CSV de 2026nationalteams, las selecciones no válidas
que hemos identificado no tienen team_id. Usaremos esto para detectarlas
en el DataFrame de eventos."""

columnas = [
    "minuto_evento", "index_partido", "nombre_jugador", "tipo_evento"
]

selecciones_validas = national_teams26.loc[
    national_teams26["team_id"].notna(), "team_name"
]

# Calculamos las condiciones después de eliminar los duplicados
seleccion_no_valida = ~eventos["seleccion_evento"].isin(selecciones_validas)

todo_nulo = eventos[columnas].isna().all(axis=1)

condicion = todo_nulo & seleccion_no_valida

print("\nFILAS VACÍAS CON SELECCIÓN NO VÁLIDA:")
print(eventos.loc[condicion])

"""Estas filas no tienen minuto, partido, jugador ni tipo de evento,
y su selección no es válida. Pueden aparecer porque el merge de pandas
empareja también los team_id nulos de ambas tablas.
Las eliminamos y después revisamos los nulos restantes."""

# Conservamos las filas que no cumplen la condición anterior
eventos = eventos.loc[~condicion].copy()

"""Repetimos el bucle anterior para analizar los nulos que quedan."""

for columna in eventos.columns:
    if eventos[columna].isna().any():
        print(f"\nFILAS CON NULOS EN: {columna}")
        print(eventos.loc[eventos[columna].isna()])

"""Los minutos restantes los vamos a dejar como nulos ya que no hay información
fiable para sustituirlos, y un 0 o la media no serían coherentes, pero tampoco
podemos eliminarlos ya que las estadísticas de goles, asistencias, etc. sí sirven."""

# Minutos coherentes
# Comprobar que las variables numéricas sean enteras y tengan valores válidos
columnas_numericas = ["event_id", "index_partido", "minuto_evento"]

for columna in columnas_numericas:
    valores = eventos[columna]

    # Un número es entero si su resto al dividir entre 1 es cero
    no_enteros = valores.notna() & (valores % 1 != 0)

    print(f"\nVALORES NO ENTEROS EN: {columna}")
    print(eventos.loc[no_enteros])

    if columna == "minuto_evento":
        no_validos = valores.notna() & (valores < 0)
    else:
        no_validos = valores.notna() & (valores <= 0)

    print(f"\nVALORES CON SIGNO NO VÁLIDO EN: {columna}")
    print(eventos.loc[no_validos])

print("\nMINUTOS SUPERIORES A 130 PARA REVISAR:")
print(eventos.loc[eventos["minuto_evento"] > 130])

"""Revisamos que los valores sean enteros y positivos, event_id e index_partido
no dan ningún problema, pero minutos da varios: tenemos minutos negativos
y minutos incoherentes por ser demasiado grandes.
Usamos 130 como umbral de revisión para estos datos.
Al igual que antes, no contamos con información suficiente para recuperar
el minuto correcto y conservamos las filas porque los demás datos son relevantes.
Sustituimos los minutos incorrectos por nulos y repetimos drop_duplicates,
ya que con este valor actualizado podemos tener filas repetidas."""

condicion = (
    (eventos["minuto_evento"] < 0) |
    (eventos["minuto_evento"] > 130)
)

print(eventos.loc[condicion])

# Sustituimos únicamente el minuto, conservando el resto del evento
eventos.loc[condicion, "minuto_evento"] = np.nan

eventos = eventos.drop_duplicates()

"""Nos damos cuenta de que hay event_id repetidos, donde todas las columnas
son iguales salvo la del minuto, en la que encontramos un NaN en una de
las repetidas. Nos quedamos con la versión que tiene el minuto válido."""

print("\nMISMO EVENT_ID CON DATOS DIFERENTES:")
print(eventos.loc[
    eventos["event_id"].duplicated(keep=False)
].sort_values("event_id").to_string())

#  agrupamos las filas que coinciden en todo salvo el minuto
columnas = [
    "event_id", "index_partido", "nombre_jugador",
    "tipo_evento", "seleccion_evento"
]

"""Para cada fila, comprobamos si su grupo tiene algún minuto conocido.
Count() cuenta únicamente los minutos no nulos."""
hay_minuto_conocido = (
    eventos.groupby(columnas, dropna=False)["minuto_evento"]
    .transform("count") > 0
)
condicion = eventos["minuto_evento"].isna() & hay_minuto_conocido

eventos = eventos.loc[~condicion].copy()

print("\nEVENT_ID REPETIDOS QUE QUEDAN POR REVISAR:")
print(eventos.loc[
    eventos["event_id"].duplicated(keep=False)
].sort_values("event_id").to_string())

"""En cuanto a las variables categóricas quitaremos los posibles espacios, y en tipo_evento usaremos el value_count
para ver que los tipos de evento están siempre escritos de la misma manera, haciendo lo mismo con las selecciones.
En cuanto a los nombres buscaremos que los nombres no difieran en cuanto a mayúsculas"""

columnas_texto = ["nombre_jugador", "tipo_evento", "seleccion_evento"]

for columna in columnas_texto:
    eventos[columna] = (
        eventos[columna]
        .str.strip()
        .str.replace(r"\s+", " ", regex=True)
    )

print("EVENTOS")
print(eventos["tipo_evento"].value_counts())#nos sale que hay un evento llamado VAR Review y otro llamado Review VAR, vanos a juntarlos
eventos.loc[eventos["tipo_evento"] == "Review VAR", "tipo_evento"] = "VAR Review"

print("SELECCIONES:")
print(eventos["seleccion_evento"].value_counts(dropna=False)) #vemos que es todo coherente

nombres = eventos["nombre_jugador"].dropna().drop_duplicates()

print("\nNOMBRES CON VARIANTES DE MAYÚSCULAS:")
print(nombres.loc[
    nombres.str.lower().duplicated(keep=False)
].sort_values())  

##CAMBIO
# Eliminamos la columna auxiliar event_id para cumplir con el formato final del enunciado
eventos = eventos.drop(columns=["event_id"])








#limpieza de jugadores
"""De manera similar a los otros datasets trabajaremos con los nulos y los duplicados y estudiaremos el comportamiento
de las variables númericas y la coherencia de las categóricas"""
print(jugadores.isnull().sum())

"""Tenemos nulos en la mayoría de variables númericas, 
vamos a ir explorando una a una para ver si descubrimos el motivo"""
print(jugadores.loc[jugadores["valor_mercado"].isnull(),"valor_mercado"])

"""No encontramos nada claro para sustituir los nulos de estos jugadores, ya que hacer una media
de su selección o club puede no ser adecuado y lo más apropiado es dejarlo como nulo ya que no hay forma de saberlo."""

print(jugadores.loc[jugadores["goles"].isnull(),["goles","minutos_jugados"]].to_string())

"""Al mirar los minutos jugados de los jugadores con nulos en goles nos damos cuenta de que todos han jugado
0 minutos, luego es lógico que no haya registros de sus goles y es coherente cambiar los nulos por 0, las 
asistencias y las tarjetas tienen exactamente los mismos nulos,es posible que la causa sea la misma"""
jugadores["goles"] = jugadores["goles"].fillna(0)

print(jugadores.loc[jugadores["asistencias"].isnull(),["asistencias","minutos_jugados"]].to_string())
print(jugadores.loc[jugadores["tarjetas_amarillas"].isnull(),["tarjetas_amarillas","minutos_jugados"]].to_string())
print(jugadores.loc[jugadores["tarjetas_rojas"].isnull(),["tarjetas_rojas","minutos_jugados"]].to_string())

"""Efectivamente, nuestras sospechas se confirman, luego procedemos de la misma manera"""
jugadores["asistencias"] = jugadores["asistencias"].fillna(0)
jugadores["tarjetas_amarillas"] = jugadores["tarjetas_amarillas"].fillna(0)
jugadores["tarjetas_rojas"] = jugadores["tarjetas_rojas"].fillna(0)


print(jugadores.loc[jugadores["tiros"].isnull(),["tiros","minutos_jugados","posicion"]].to_string())


"""Vemos que para los tiros se repiten los que han jugado 0 minutos pero se le suman jugadores que si que han contado
con minutos, los que han jugado 0 minutos los podemos sustituir por 0, sin embargo no tenemos forma de saber
los tiros de los otros jugadores a partir de sus minutos.A través de tiros a puerta podríamos hacer
una estimación pero solo asegura al menos esos tiros, pero pueden ser muchos más.
Ni siquiera con los porteros se puede asegurar que sean 0 tiros, luego esos valores los dejaremos como nulos.
En calificación media contamos con exactamente los mismos nulos, puede que se hayan perdido los mismos datos
"""

condicion = (jugadores["tiros"].isna() &(jugadores["minutos_jugados"] == 0))
jugadores.loc[condicion, "tiros"] = 0

print(jugadores.loc[jugadores["calificacion_media"].isnull(),["calificacion_media","minutos_jugados","posicion"]].to_string())

"""Efectivamente así es, pero un jugador que no ha jugado no debe tener un 0, el nulo es adecuado"""
condicion = (jugadores["calificacion_media"].isna() &(jugadores["minutos_jugados"] == 0))
jugadores.loc[condicion, "calificacion_media"] = 0


"""Ahora veamos los goles concedidos y las paradas, como hipótesis planteamos que seguiran estando los jugadores
con 0 minutos y además los jugadores que no sean porteros, sería coherente"""

print(jugadores.loc[jugadores["goles_concedidos"].isnull(),["goles_concedidos","minutos_jugados","posicion"]].to_string())
print(jugadores.loc[jugadores["paradas"].isnull(),["paradas","minutos_jugados","posicion"]].to_string())

"""Parece que es así pero se nos podría colar un portero que tenga minutos jugados y
 nulo en estas áreas, luego vamos a crear una condición para filtrar"""

condicion = (
    jugadores["goles_concedidos"].isna() &
    (jugadores["posicion"] == "GK") &
    (jugadores["minutos_jugados"] > 0)
)

print(jugadores.loc[
    condicion, ["goles_concedidos", "minutos_jugados", "posicion"]
].to_string())

print("Número de casos:", condicion.sum())



condicion = (
    jugadores["paradas"].isna() &
    (jugadores["posicion"] == "GK") &
    (jugadores["minutos_jugados"] > 0)
)

print(jugadores.loc[
    condicion, ["paradas", "minutos_jugados", "posicion"]
].to_string())

print("Número de casos:", condicion.sum())

"""Como el num de casos es 0 ahora sí que podemos confirmar la sospecha, y por tanto sabemos que es coherente
sustituir los nulos de ambos campos por 0"""

jugadores["paradas"] = jugadores["paradas"].fillna(0)
jugadores["goles_concedidos"] = jugadores["goles_concedidos"].fillna(0)


"""Buscamos jugadores duplicados teniendo en cuenta también su nombre,
que está en el índice. drop_duplicates ignora el índice, por lo que
primero lo convertimos temporalmente en una columna."""

jugadores = jugadores.reset_index()

print("Número de filas duplicadas:", jugadores.duplicated().sum())

jugadores = jugadores.drop_duplicates()
jugadores = jugadores.set_index("nombre_jugador")


"""Comprobamos que las variables que representan recuentos sean enteras
y no negativas. El cero es válido: un jugador puede tener 0 goles,
0 asistencias o 0 minutos. Excluimos los nulos de estas comprobaciones,
ya que su tratamiento se ha estudiado anteriormente."""

columnas_enteras = [
    "partidos_seleccion",
    "partidos_jugados",
    "minutos_jugados",
    "goles",
    "asistencias",
    "tiros",
    "tarjetas_amarillas",
    "tarjetas_rojas",
    "paradas",
    "goles_concedidos"
]

for columna in columnas_enteras:
    valores = jugadores[columna]

    no_enteros = valores.notna() & (valores % 1 != 0)
    negativos = valores.notna() & (valores < 0)

    print(f"\nVALORES NO ENTEROS EN: {columna}")
    print(jugadores.loc[no_enteros, [columna]].to_string())

    print(f"\nVALORES NEGATIVOS EN: {columna}")
    print(jugadores.loc[negativos, [columna]].to_string())


"""El valor de mercado y la calificación media pueden tener decimales,
por lo que no exigimos que sean enteros. Comprobamos que no sean negativos.
Los casos detectados se muestran para revisarlos antes de modificarlos."""

for columna in ["valor_mercado", "calificacion_media"]:
    negativos = jugadores[columna].notna() & (jugadores[columna] < 0)

    print(f"\nVALORES NEGATIVOS EN: {columna}")
    print(jugadores.loc[negativos, [columna]].to_string())


"""Mostramos los nombres que siguen repetidos después de eliminar las
filas idénticas. Pueden corresponder a registros con datos diferentes
o a jugadores que comparten nombre. Debemos contrastarlos con player_id
en el original antes de eliminar ninguna fila."""

print("\nNOMBRES REPETIDOS PARA REVISAR:")
print(jugadores.loc[
    jugadores.index.duplicated(keep=False)
].sort_index().to_string())

print(jugadores.isnull().sum())



#APARTADO 6: Regex para las fechas del dataframe partidos
print(partidos.head(5))
print("PARTIDOS_FECHAS:",partidos["fecha_partido"])
print(partidos["fecha_partido"].value_counts())
map_meses = {
    "01": "enero", "1": "enero", "jan": "enero", "january": "enero", "enero": "enero",
    "02": "febrero", "2": "febrero", "feb": "febrero", "february": "febrero", "febrero": "febrero",
    "03": "marzo", "3": "marzo", "mar": "marzo", "march": "marzo", "marzo": "marzo",
    "04": "abril", "4": "abril", "apr": "abril", "april": "abril", "abril": "abril",
    "05": "mayo", "5": "mayo", "may": "mayo", "mayo": "mayo",
    "06": "junio", "6": "junio", "jun": "junio", "june": "junio", "junio": "junio",
    "07": "julio", "7": "julio", "jul": "julio", "july": "julio", "julio": "julio",
    "08": "agosto", "8": "agosto", "aug": "agosto", "august": "agosto", "agosto": "agosto",
    "09": "septiembre", "9": "septiembre", "sep": "septiembre", "september": "septiembre", "septiembre": "septiembre",
    "10": "octubre", "oct": "octubre", "october": "octubre", "octubre": "octubre",
    "11": "noviembre", "nov": "noviembre", "november": "noviembre", "noviembre": "noviembre",
    "12": "diciembre", "dec": "diciembre", "december": "diciembre", "diciembre": "diciembre"}

#Creamso una funcion para poder capturar los diferentes formatos de fechas que hay
def formatear_fecha_regex(fecha):
    fecha = str(fecha).strip()
    
    #Patron 1: ej: 2026-07-19T19:00:00Z
    match1 = re.match(r'^(\d{4})-(\d{2})-(\d{2})T.*$', fecha)
    if match1:
        a, m, d = match1.groups() # .groups() coge cada elemento de la tupla que se forma al estar la expresión entre parentesis y los asigna a a,m,d
        return f"{d}/{map_meses[m.lower()]}/{a[-2:]}"
        
    #Patron 2: DD mes YYYY (ej: 12 June 2026)
    match2 = re.match(r'^(\d{1,2})\s+([a-zA-Z]+)\s+(\d{4})$', fecha)
    if match2:
        d, m, a = match2.groups()
        return f"{d.zfill(2)}/{map_meses[m.lower()[:3]]}/{a[-2:]}" #el .zfill() sirve para que si un dia es el 6, se rellene como 06
        
    #Patrón 3: mes DD, YYYY (ej: June 13, 2026)
    match3 = re.match(r'^([a-zA-Z]+)\s+(\d{1,2}),\s+(\d{4})$', fecha)
    if match3:
        m, d, a = match3.groups()
        return f"{d.zfill(2)}/{map_meses[m.lower()[:3]]}/{a[-2:]}"
        
    #Patron 4: DD-mes-YY (ej: 15-jul-26)
    match4 = re.match(r'^(\d{1,2})-([a-zA-Z]{3})-(\d{2})$', fecha)
    if match4:
        d, m, a = match4.groups()
        return f"{d.zfill(2)}/{map_meses[m.lower()]}/{a}"
        
    #Patrón 5: DD/MM/YYYY (ej: 11/06/2026 o 06/12/2026)
    #Asume formato de día primero excepto si detecta un día 12 y mes 06
    match5 = re.match(r'^(\d{2})/(\d{2})/(\d{4})$', fecha)
    if match5:
        p1, p2, a = match5.groups() 
        
        #si el primer elemento es 06 y el segundo 12, es June 12
        if p1 == '06' and p2 == '12':
            d, m = p2, p1
        else:
            d, m = p1, p2 
        return f"{d.zfill(2)}/{map_meses[m.lower()]}/{a[-2:]}"

    #Patron 6: DD.MM.YYYY(ej: 14.06.2026)
    match6 = re.match(r'^(\d{1,2})\.(\d{1,2})\.(\d{4})$', fecha)
    if match6:
        d, m, a = match6.groups()
        return f"{d.zfill(2)}/{map_meses[m.zfill(2)]}/{a[-2:]}"

    #Patron 7: YYYYMMDD continuo (ej: 20260614)
    match7 = re.match(r'^(\d{4})(\d{2})(\d{2})$', fecha)
    if match7:
        a, m, d = match7.groups()
        return f"{d.zfill(2)}/{map_meses[m.zfill(2)]}/{a[-2:]}"

    #Patrón 8: DD de mes de YYYY (ej: 14 de junio de 2026)
    match8 = re.match(r'^(\d{1,2})\s+de\s+([a-zA-Z]+)\s+de\s+(\d{4})$', fecha)
    if match8:
        d, m, a = match8.groups()
        return f"{d.zfill(2)}/{map_meses[m.lower()]}/{a[-2:]}"

    #Patron 9: DD/mes/AA (ej: 13/junio/26)
    match9 = re.match(r'^(\d{1,2})/([a-zA-Z]+)/(\d{2})$', fecha)
    if match9:
        d, m, a = match9.groups()
        return f"{d.zfill(2)}/{map_meses[m.lower()]}/{a[-2:]}"

    #Patron 10: MM-DD-YYYY con guiones (ej: 06-15-2026)
    match10 = re.match(r'^(\d{2})-(\d{2})-(\d{4})$', fecha)
    if match10:
        p1, p2, a = match10.groups()
        # Si el segundo número es mayor que 12, es claramente el día (ej: 15)
        if int(p2) > 12:
            m, d = p1, p2
        else:
            d, m = p1, p2
        return f"{d.zfill(2)}/{map_meses[m.zfill(2)]}/{a[-2:]}"
    #Patron 11: DD mes YYYY (ej:Jun 17 2026)
    match11 = re.match(r'^([a-zA-Z]+)\s+(\d{1,2})\s+(\d{4})$', fecha)
    if match11:
        m, d, a = match11.groups()
        return f"{d.zfill(2)}/{map_meses[m.lower()[:3]]}/{a[-2:]}"

    #Returnea la fecha original si no encuentra ninguna patron de los anteriores
    return fecha

partidos["fecha_partido"] = partidos["fecha_partido"].apply(formatear_fecha_regex)
print(partidos.tail(50))

#APARTADO 7:
#Imputar los valores faltantes de valor de mercado por la media de la seleccion a la que pertenece el jugador
print(jugadores["valor_mercado"].isna().sum()) #se observa que hay 90 valores nulos
media_por_seleccion = jugadores.groupby("seleccion_nacional")["valor_mercado"].transform("mean")
jugadores["valor_mercado"] = jugadores["valor_mercado"].fillna(media_por_seleccion)

print(jugadores["valor_mercado"].isna().sum()) #se puede observar que ahora no hay ningun valor nulo

#Imputación por regresion de la calificacion_media basada en correlacion con goles, asistencias, tarjetas amarillas y rojas, paradas, goles concedidos
print(jugadores["posicion"].unique())
print(jugadores["calificacion_media"].isna().sum()) 

jugadores_imputed = jugadores.copy()
jugadores_imputed["imputed"] = jugadores_imputed["calificacion_media"].isna()
cols_campo = ["goles","asistencias","tarjetas_amarillas","tarjetas_rojas"]
cols_portero = ["goles_concedidos","paradas"]

#Primero para jugadores de campo:
mask_campo = jugadores_imputed["posicion"] != "GK"
df_campo_train = jugadores_imputed[mask_campo].dropna(subset=["calificacion_media"] + cols_campo) # ya que tanto calificacion_media como las columnas para entrenar deben de estar sin nulos 

model_campo = LinearRegression().fit(
    df_campo_train[cols_campo], 
    df_campo_train["calificacion_media"])

mask_nan_campo = mask_campo & jugadores_imputed["calificacion_media"].isna()
jugadores_imputed.loc[mask_nan_campo, "calificacion_media"] = model_campo.predict(
    jugadores_imputed.loc[mask_nan_campo, cols_campo])

#Ahora para porteros
mask_portero = jugadores_imputed["posicion"] == "GK"
df_portero_train = jugadores_imputed[mask_portero].dropna(subset=["calificacion_media"]+cols_portero)

model_portero = LinearRegression().fit(
    df_portero_train[cols_portero],
    df_portero_train["calificacion_media"])

mask_nan_portero = mask_portero & jugadores_imputed["calificacion_media"].isna()
jugadores_imputed.loc[mask_nan_portero, "calificacion_media"] = model_portero.predict(
    jugadores_imputed.loc[mask_nan_portero, cols_portero])

jugadores = jugadores_imputed.copy()
jugadores = jugadores.drop(columns=["imputed"]) #para garantizar la estructura pedida del dataframe
print(jugadores["calificacion_media"].isna().sum())

#Imputacion por Interpolacion de la columna minuto_evento considerando los momentos previos y posteriores del mismo partido 
print(eventos["minuto_evento"].isna().sum())
eventos_interpolacion = eventos.copy()

#Agrupamos por partido y aplicamos la interpolación dentro de cada grupo
eventos_interpolacion["minuto_evento"] = eventos_interpolacion.groupby("index_partido")["minuto_evento"].transform(
    lambda x: x.interpolate(method="linear", limit_direction="both"))  #La interpolación lineal calcula los valores faltantes siguiendo una línea recta entre los puntos vecinos

eventos = eventos_interpolacion.copy()
print(eventos["minuto_evento"].isna().sum()) #se puede obsevar que ya no hay valores nulos 

#para ver los nombres de los jugadores sin caracteres extraños
correcciones = {
    "Ž": "é","œ": "ú","‡": "á","’": "í","—": "ó","ç": "Á","–": "ñ", "‘": "ë","•": "ï", "\x8f": "è","\x8d": "ç", "Ÿ": "ü", 
    "š": "ö", "§": "ß","Œ": "å","¯": "Ø", "¿": "ø", "¾": "æ", "‹": "ã", "‚": "Ç",  "õ": "ı", "Õ": "'"}


for corrupto, correcto in correcciones.items():
    jugadores.index = jugadores.index.str.replace(corrupto, correcto)



"""Exportamos los DataFrames con los nombres indicados en el enunciado.
Usamos index=True para conservar los índices index_partido,
index_evento y nombre_jugador."""

partidos.to_excel("partidosWC26.xlsx", index=True, engine="openpyxl")
eventos.to_excel("eventosWC26.xlsx", index=True, engine="openpyxl")
jugadores.to_excel("jugadoresWC2026.xlsx", index=True, engine="openpyxl")

print("Los tres DataFrames se han exportado correctamente.")