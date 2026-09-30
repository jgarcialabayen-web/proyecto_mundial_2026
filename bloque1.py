import pandas as pd
from pathlib import Path
import numpy as np

carpeta = Path("datasetsWC26")  # ruta relativa para poder trabajar con independencia de donde estén los csv
datasets = {}

for ruta in sorted(carpeta.glob("*.csv")):
    print(f"\nARCHIVO: {ruta.name}")

    # 1. Averiguar el separador leyendo solo la primera línea
    with open(ruta, "r", encoding="utf-8") as f:
        primera_linea = f.readline()
        # Comparamos si hay más ';' que ','
        if primera_linea.count(";") > primera_linea.count(","):
            separador = ";"
        else:
            separador = ","

    # 2. Leer el DataFrame usando el separador detectado
    df = pd.read_csv(ruta, sep=separador)
    datasets[ruta.stem] = df
"""
    print(df.head())
    df.info()
    print(f"dimension ={df.ndim}")

    print("\nNULOS POR COLUMNA:")
    print(df.isna().sum())

    print("\nFILAS DUPLICADAS:", df.duplicated().sum())
"""
partidos_raw = datasets["matches_mundial2026"]
tournament_stages = datasets["tournament_stages"]
index_referees = datasets["index_referees"]
worldcup_venues = datasets["worldcup_venues"]
national_teams26 = datasets["2026nationalteams"]

partidos = pd.merge(partidos_raw, index_referees[["referee_id", "name"]], on ="referee_id", how = "left")
partidos = pd.merge(partidos, tournament_stages[["stage_id","stage_name"]], on = "stage_id", how = "left" )
partidos = pd.merge(partidos, worldcup_venues[["venue_id","stadium_name","city","country"]], on="venue_id", how="left")

partidos = pd.merge(partidos, national_teams26[["team_id","team_name"]],left_on = "home_team_id" ,right_on="team_id", how = "left")
partidos = partidos.rename(columns={"team_name":"seleccion_local"})

partidos = pd.merge(partidos, national_teams26[["team_id","team_name"]],left_on ="away_team_id", right_on="team_id", how = "left")
partidos = partidos.rename(columns={"team_name": "seleccion_visitante"})

partidos["prorroga"] = "NO"
condicion = (partidos["result_type"] == "AET") | (partidos["result_type"] == "Penalties")
partidos.loc[condicion, "prorroga"] = "SI"

partidos = partidos.rename(columns={"date":"fecha_partido", "stage_name":"ronda", "stadium_name":"estadio","city":"ciudad_partido","country":"pais_partido","home_score":"marcador_local","away_score":"marcador_visitante","home_penalty_score":"penalty_local", "away_penalty_score":"penalty_visitante", "name":"arbitro_partido"})
partidos = partidos[["fecha_partido", "ronda", "estadio", "ciudad_partido", "pais_partido", 
    "seleccion_local", "seleccion_visitante", "marcador_local", 
    "marcador_visitante", "prorroga", "penalty_local", "penalty_visitante", "arbitro_partido"]]

partidos["penalty_local"] = partidos["penalty_local"].fillna(0)  # por lo que dice el enunciado de 0 si no aplica
partidos["penalty_visitante"] = partidos["penalty_visitante"].fillna(0)
partidos["penalty_local"] = partidos["penalty_local"].astype(int) # por lo que dice el enunciado de int no float ya que python pone un float al haber sido 0
partidos["penalty_visitante"] = partidos["penalty_visitante"].astype(int)

partidos.index = range(1,len(partidos)+1)
partidos.index.name = "index_partido"

eventos = pd.DataFrame({})
jugadores = pd.DataFrame({})

"""
print(partidos.shape)
print(partidos.head(5))
print(partidos.dtypes)
"""

"""Para la limpieza de partidos vamos a ir limpiando nulos por columnas, vemos que tenemos dos nulos en
la columna de árbitros, luego vamos a ver si buscando el partido concreto encontramos la id del árbitro
para obtener su nombre"""
print(partidos.isnull().sum())
print(partidos[partidos["arbitro_partido"].isnull()])

print(partidos.loc[105])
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
print(partidos.loc[106])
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


