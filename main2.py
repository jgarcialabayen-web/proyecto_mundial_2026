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

print(partidos.shape)
print(partidos.head(5))
print(partidos.dtypes)
