"""Bloque 4 Mundial 2026.

Preparación (desde la carpeta de los Excel):
    python -m pip install pandas openpyxl numpy "plotly>=5.24" "streamlit>=1.38" "pypdf>=4.2" scipy
    python Grupo1_Bloque4.py
    python -m streamlit run Grupo1_Bloque4.py

La primera orden de Python que ejecuta el script pide el token de football-data.org
sin mostrarlo. También admite la variable de entorno FOOTBALL_DATA_TOKEN. Los Excel pueden llevar el sufijo (1); --jugadores y --partidos permiten indicar
otras rutas. Con --solo-estadios fichero.xlsx basta la columna «estadio» y no hace falta un token. Los resultados y la caché se guardan en resultados_b4/.

Fuentes y criterio:
- https://docs.football-data.org/general/v4/competition.html  (teams y matches)
- https://docs.football-data.org/general/v4/policies.html  (cabeceras y límites)
- https://fdp.fifa.org/assetspublic/ce281/pdf/SquadLists-English.pdf  (convocatorias)
- https://wiki.openstreetmap.org/wiki/API_v0.6  (geometría de ways/relations)
- https://nominatim.org/release-docs/latest/api/Search/  (búsqueda por nombre)
La población del estudio son las filas del Excel del curso. La fuente principal de fechas es football-data.org. Las fichas ausentes o discrepantes se contrastan con la lista de
la FIFA del 19 de julio. El CSV conserva la fecha de la API y la fuente de la fecha usada
"""

import argparse
from collections import defaultdict
from getpass import getpass
from io import BytesIO
import hashlib
import json
import os
import re
import sys
import time
import unicodedata
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import numpy as np
import pandas as pd
import plotly.express as px

BASE = Path(__file__).resolve().parent
OUT = BASE / "resultados_b4"
API = "https://api.football-data.org/v4"
LIGAS = {"PL": ("Premier League", 20), "PD": ("La Liga", 20), "BL1": ("Bundesliga", 18),
         "SA": ("Serie A", 20), "FL1": ("Ligue 1", 18)}
GRANDES = [nombre for nombre, _ in LIGAS.values()]
MESES = "Ene Feb Mar Abr May Jun Jul Ago Sep Oct Nov Dic".split()
DIAS = np.array([31, 28.24, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31])
REFRESCAR = False
ULTIMA = {}  


# Como el plan gratuito de football-data.org limita a 10 peticiones/minuto y Nominatim/OSM pide como máximo 1 petición/segundo, guardamos cada JSON en
# resultados_b4/cache/. Así evitamos gastar cuota al repetir pruebas.

# Control de tiempos entre llamadas (6.2s para football-data y 1.1s para OSM). Si aun así recibimos un HTTP 429, respetamos la cabecera Retry-After (mín. 60s).
# Escribimos en un archivo .tmp y luego renombramos para no dejar JSON a medias si cortamos la ejecución con Ctrl+C.
def descargar(url, token=None):
    """Una respuesta JSON por URL. Solo se guarda si se pudo descargar e interpretar."""
    carpeta = OUT / "cache"
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / hashlib.sha256(url.encode()).hexdigest()
    futbol = url.startswith(API + "/")
    if ruta.is_file() and not (REFRESCAR and futbol):
        try:
            contenido = ruta.read_bytes()
            json.loads(contenido)
            return contenido
        except ValueError:
            pass
    servicio = "futbol" if futbol else "osm"
    intervalo = 6.2 if futbol else 1.1  # 10/min en football-data; OSM siempre en serie
    headers = {"User-Agent": "ICAI-Proyecto-Mundial-2026/1.1", "Accept": "application/json"}
    if futbol:
        if not token:
            raise ValueError("Se necesita un token de football-data.org para la primera descarga.")
        headers["X-Auth-Token"] = token
        if "/matches" in url:
            headers.update({"X-Unfold-Lineups": "true", "X-Unfold-Subs": "true"})
    for intento in range(2):
        time.sleep(max(0, ULTIMA.get(servicio, 0) + intervalo - time.monotonic()))
        ULTIMA[servicio] = time.monotonic()
        try:
            with urlopen(Request(url, headers=headers), timeout=35) as respuesta:
                contenido = respuesta.read()
            datos = json.loads(contenido)
            if futbol and isinstance(datos, dict) and datos.get("errorCode"):
                raise ValueError(f"{datos['errorCode']}: {datos.get('message', 'error de la API')}")
            break
        except HTTPError as exc:
            if exc.code != 429 or intento:
                raise
            espera = exc.headers.get("Retry-After", "")
            time.sleep(max(60, int(espera) if espera.isdecimal() else 0))
    temporal = ruta.with_suffix(f".{os.getpid()}.tmp")
    temporal.write_bytes(contenido)
    temporal.replace(ruta)
    return contenido


def api(ruta, token):
    return json.loads(descargar(API + ruta, token))


def validar_edicion(datos, codigo, anio):
    """El año pedido en la URL por sí solo no prueba qué edición devolvió el servidor."""
    recibido = str((datos.get("season") or {}).get("startDate") or (datos.get("filters") or {}).get("season") or "")[:4]
    competicion = (datos.get("competition") or {}).get("code")
    if recibido != str(anio) or (competicion and competicion != codigo):
        raise ValueError(f"Se esperaba {codigo} ({anio}); la API indicó {competicion}, {recibido or 'sin año'}.")

# Normalizamos los nombres quitando tildes, mayúsculas y caracteres especiales como (ø, ł, đ, ß/æ...) para poder relacionar jugadores y clubs entre el excell y la API

def normalizar(texto):
    if texto is None or pd.isna(texto):
        return ""
    t = str(texto).casefold().translate(str.maketrans({"ø": "o", "ł": "l", "đ": "d", "ð": "d",
                                                       "ı": "i", "æ": "ae", "œ": "oe", "þ": "th"}))
    t = "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))
    return " ".join(re.findall("[a-z0-9]+", t))


def buscar_excel(tipo, explicita=None):
    if explicita:
        p = Path(explicita).expanduser()
        if not p.is_file():
            raise FileNotFoundError(f"No se encuentra {p}.")
        return p
    bases = [tipo + "WC26", tipo + "WC2026"]
    candidatos = [p for p in BASE.glob("*.xlsx") if p.stem.casefold() in {b.casefold() for b in bases}]
    if not candidatos:
        patron = rf"{tipo}WC(?:20)?26\s*\(\d+\)"
        candidatos = [p for p in BASE.glob("*.xlsx") if re.fullmatch(patron, p.stem, re.I)]
    if len(candidatos) != 1:
        raise ValueError(f"Indica --{tipo} con la ruta del Excel; se encontraron {len(candidatos)} candidatos junto al script.")
    return candidatos[0]

# Aqui cargamos jugadoresWC2026.xlsx manteniendo una fila por convocado (guardamos el numero de fila de Excel para rastrear errores). Validamos que no haya duplicados,
# valores negativos ni casos incoherentes (0 partidos con minutos > 0). Consideramos que disputó el torneo si tiene >0 partidos
def cargar_jugadores(ruta):
    """Una fila del Excel = un convocado. Hay varios 'Mc' en una misma selección."""
    j = pd.read_excel(ruta)
    campos = ["nombre_jugador", "seleccion_nacional", "club_jugador", "partidos_jugados", "minutos_jugados"]
    faltan = set(campos) - set(j.columns)
    if faltan:
        raise ValueError(f"Faltan columnas en {ruta}: {', '.join(sorted(faltan))}.")
    if j.duplicated().any():
        raise ValueError("Hay filas enteras repetidas en jugadores: revisa el Excel antes de contar.")
    j = j[campos].copy().rename(columns={"nombre_jugador": "jugador", "seleccion_nacional": "seleccion"})
    for c in ["jugador", "seleccion", "club_jugador"]:
        j[c] = j[c].astype("string").str.strip().replace("", pd.NA)
    if j[["seleccion", "jugador"]].isna().any().any():
        raise ValueError("Falta el nombre o la selección de algún convocado.")
    j.insert(0, "fila_excel", j.index + 2)
    for c in ["partidos_jugados", "minutos_jugados"]:
        j[c] = pd.to_numeric(j[c], errors="raise").astype("Int64")
        if j[c].lt(0).any():
            raise ValueError(f"Hay cifras negativas en {c}.")
    #una sustitución en el descuento puede registrar una aparición y cero minutos.
    j["disputo"] = j.partidos_jugados.gt(0).fillna(j.minutos_jugados.gt(0)).astype("boolean")
    if (j.partidos_jugados.eq(0) & j.minutos_jugados.gt(0)).any():
        raise ValueError("Hay jugadores con cero partidos y minutos positivos: revisa el Excel.")
    return j

# Al cruzar el excel con football-data.org aparecieron tres problemas: nombres de países distintos ("Korea Republic" vs "South Korea"),
# varios apellidos del excell venían truncados como "Mc" (McTominay, McGinn) y por ultimo, diferencias entre nombre completo en el Excel 
# y apodo deportivo en la API. Los diccionarios PAISES, ALIAS_MC, VARIANTES_FICHA e IDS_REVISADOS corrigen estos casos sin inventar datos: solo ayudan a emparejar con la ficha real.
# Vemos la identidad del jugador y su fecha de nacimiento
PAISES = {
    "united states of america": "usa", "united states": "usa", "usmnt": "usa",
    "korea republic": "south korea", "korea south": "south korea", "republic of korea": "south korea",
    "czech republic": "czechia", "turkey": "turkiye", "curacao": "curacao",
    "cape verde islands": "cabo verde", "cape verde": "cabo verde",
    "iran": "ir iran", "iran islamic republic of": "ir iran",
    "ivory coast": "cote d ivoire", "dr congo": "congo dr", "congo kinshasa": "congo dr",
    "democratic republic of the congo": "congo dr", "bosnia herzegovina": "bosnia and herzegovina",
}


def pais(nombre):
    n = normalizar(nombre)
    return PAISES.get(n, n)


# El fichero trunca estos apellidos a 'Mc'.Para evitarlo, hemos contrastado nombre, selecion y club:
# https://www.premierleague.com/en/news/4664379/premier-league-players-appearing-at-fifa-world-cup-2026-by-nation/
ALIAS_MC = {
    ("scotland", "ssc napoli"): "Scott McTominay", ("scotland", "aston villa fc"): "John McGinn",
    ("scotland", "norwich city fc"): "Kenny McLean", ("scotland", "gnk dinamo zagreb"): "Scott McKenna",
    ("new zealand", "silkeborg if"): "Callum McCowatt",
    ("usa", "juventus fc"): "Weston McKennie", ("usa", "toulouse fc"): "Mark McKenzie",
}


# Variantes comprobadas en las listas del torneo (ortografia y nombres deportivos)
# https://fdp.fifa.org/assetspublic/ce281/pdf/SquadLists-English.pdf
# https://www.premierleague.com/en/news/4664379/premier-league-players-appearing-at-fifa-world-cup-2026-by-nation/
# Una variante sirve para buscar en la misma selección no aporta por sí sola un ID ni una fecha.
VARIANTES_FICHA = {
    'Algeria': {
        'Zineddine Belaid': 'Zinédine Belaïd', 'Oussama Benbot': 'Oussama Benbout',
        'Selmane Rami Bensebaini': 'Ramy Bensebaini', 'Yassine Titraoui': 'Yacine Titraoui',
    },
    'Argentina': {
        'Cristian Gabriel Romero': 'Christian Romero', 'Nicolas Paz': 'Nico Paz',
    },
    'Australia': {
        'Mathew David Ryan': 'Maty Ryan', 'Nestory Irankunda': 'Nestor Irankunda',
    },
    'Austria': {
        'Phillip Mwene': 'Philipp Mwene', 'Alessandro Andre Schoepf': 'Alessandro Schöpf',
    },
    'Brazil': {
        'Ramsés Alisson': 'Alisson Becker', 'MARQUINHOSMarcos': 'Marquinhos', 'Henrique': 'Casemiro',
        'José Vinicius': 'Vinicius Junior', 'GUIMARAESBruno Bruno': 'Bruno Guimarães',
        'Neymar Neymar Jr': 'Neymar', 'Raphael Raphinha': 'Raphinha', 'PEREIRALeonardo Leo': 'Léo Pereira',
        'Henrique Fabinho': 'Fabinho', 'Felipe Endrick': 'Endrick', 'MARTINELLIGabriel Gabriel': 'Martinelli',
        'IBANEZRoger Roger': 'Roger Ibañez', 'Thiago Igor Thiago': 'Thiago', 'Vitor Rayan': 'Rayan',
    },
    'Cabo Verde': {
        'José Vozinha': 'Vózinha', 'Ianique Stopira': 'Stopira', 'Alberto Diney': 'Diney Borges',
        'Carlos Pico Lopes': 'Roberto Lopes', 'Eduardo Jovane': 'Jovane Cabral',
        'BENCHIMOLGilson Gilson': 'Gilson Tavares', 'RODRIGUESGarry Garry': 'Garry Rodrigues',
        'Salomão Marcio': 'Márcio Rosa', 'CABRALSidny Sidny Lopes': 'Sidny Lopes Cabral',
        'SEMEDOJair Yannick': 'Yannick Semedo', 'Johnson Willy': 'Willy Semedo',
        'Emanuel Telmo': 'Telmo Arcanjo', 'Isaac Ryan': 'Ryan Mendes',
        'MOREIRASteven Steven': 'Steven Moreira', 'Joaquim Cj Dos Santos': 'C.J. dos Santos',
        'PIRESKelvin Kelvin': 'Kelvin Pires',
    },
    'Canada': {
        'Tanitoluwa Oluwatimilehin Oluwaseyi': 'Tani Oluwaseyi', 'Richmond Mamah Laryea': 'Richie Laryea',
        'Promise Oluwatobi Emmanuel David': 'Promise Akinpelu',
    },
    'Colombia': {
        'Juan Camilo Hernandez': 'Cucho Hernández',
    },
    'Congo DR': {
        'Tshibola Tshibola': 'Aaron Tshibola',
    },
    'Curaçao': {
        'Sherel Constancio Floranus': 'Sheral Floranus', 'Juniffer Naigelino Hansen': 'Sontje Hansen',
        'Jainel Archenir Martha': "Ar'jany Martha",
    },
    'Czechia': {
        'Mat ě j Kovar': 'Matej Kovar', 'ě pán Chaloupek': 'Štěpán Chaloupek',
        'Jind ř ich Stanek': 'Jindřich Staněk',
    },
    "Côte d'Ivoire": {
        'Elye Delmas Wahi': 'Sepe Elye Wahi',
    },
    'Ecuador': {
        'Willian Joel Pacho': 'William Pacho', 'Jeremy Alberto Arevalo': 'Jeremy',
    },
    'Egypt': {
        'Elsayed Mohamed Mohamed Elshenawy': 'Mohamed El Shenawy',
        'Abdelaziz Moustafa Ramy Rabia': 'Rami Rabia', 'Abdelmoneim Elsayed Mohamed': 'Mohamed Abdelmonem',
        'Ahmed Ibrahim Trezeguet': 'Trezeguet', 'Mohamed Zaky Mostafa Zico': 'Mostafa Ziko',
        'Mohamed Aboelfetouh Ahmed Fatouh': 'Ahmed El Fotouh',
        'Mohamed Soliman Mahdy Soliman': 'El Mahdi Soliman', 'Aly Elmahdy Nabil': 'Nabil Dunga',
        'Attia Fahim Marawan Attia': 'Marwan Attia', 'Mohamed Abdelsalam Omar': 'Omar Marmoush',
        'Mostafa Mohamed Zizo': 'Zizo',
    },
    'England': {
        'Daniel Johnson Burn': 'Dan Burn', 'George Arthur Watkins': 'Ollie Watkins',
        'Azuka Tristan Madueke': 'Noni Madueke',
    },
    'France': {
        'Dayotchanculle Oswald Upamecano': 'Dayot Upamecano', 'Emmanuel Boris Kone': 'Manu Koné',
        'Marcus Lilian Thuram': 'Marcus Thuram-Ulien',
    },
    'Germany': {
        'Antonio Ruediger': 'Antonio Rüdiger', 'Alexander Nuebel': 'Alexander Nübel',
    },
    'Ghana': {
        'Abdul Fatawu Fatawu': 'Abdul Issahaku',
    },
    'Haiti': {
        'Markhus Lacroix': 'Duke LaCroix',
    },
    'IR Iran': {
        'Ali Reza Beiranvand': 'Alireza Beiranvand', 'Ehsan Hajisafi': 'Ehsan Hajsafi',
        'Mohammad Mohebbi': 'Mohammad Mohebi', 'Mehdi Ghayedi': 'Medhi Ghayedi',
        'Seyedpayam Niazmand': 'Payam Niazmand', 'Mohammadhossein Kanani': 'Hossein Kanaanizadegan',
        'Roozbeh Cheshmi': 'Rouzbeh Cheshmi', 'Mahdi Torabi': 'Mehdi Torabi', 'Arya Yousefi': 'Ariya Yousefi',
        'Amirhossein Hosseinzadeh': 'Amir Hosseinzadeh', 'Shahriyar Moghanloo': 'Shahriar Moghanlou',
        'Seyedhossein Hosseini': 'Hossein Hosseini', 'Dennis Dargahi': 'Dennis Eckert',
        'Danial Iri': 'Danial Eiri', 'Amirmohammad Razaghinia': 'Amir Razzaghinia',
    },
    'Iraq': {
        'Haydar Hussein Hussein': 'Hussein Ali', 'Hashim Rahman Akam Hashim': 'Akam Hashem',
        'Younus Hashim Munaf Younus': 'Manaf Younis', 'Ibrahim Karim Ali Alhamadi': 'Ali Al-Hamadi',
        'Ihab Ahmed Ahmed': 'Ahmed Qasem', 'Fouad Aboud Amir Alammari': 'Amir Al Ammari',
        'Jasim Elaibi Ali Jasim': 'Ali Jassim El-Aibi', 'Hazar Anwar Aimar': 'Aimar Sher',
        'Ghazi Salih Merchas': 'Merchas Doski', 'Ismael Khaleel Zaid Ismael': 'Zaid Ismail',
        'Saadoon Abbood Mustafa': 'Mustafa Saadoun', 'Dhia Jirjis Frans': 'Frans Putros',
    },
    'Japan': {
        'Kou Itakura': 'Ko Itakura',
    },
    'Jordan': {
        "Mo'ien Hasan Yazeed Abulaila": 'Yazeed Abu Layla', 'Ali Hasan Mohammad': 'Mohammad Abu Hasheesh',
        'Mousa Musallam Abdallah Nasib': 'Abdallah Naseeb', 'Ali Mohammad Husam Abudahab': 'Husam Abu Dahab',
        'Mousa Mahmoud Yazan Alarab': 'Yazan Al Arab', 'Faisal Yousef Mohammad': 'Mohammad Abu Zrayq',
        'Mahmoud Ali Noor Alrawabdeh': 'Noor Al Rawabdeh', 'Mohammad Mousa Mousa Altamari': 'Musa Al Taamari',
        'Zaid Khaleel Nour Baniateyah': 'Noureddin Bani Ateyah',
        'Nayef Ahmad Mahmoud Almardi': 'Mahmoud Al Mardi', 'Mohammad Sami Ibrahim': 'Ibrahim Saadeh',
        'Amer Saleem Saleem': 'Saleem Obaid', 'Ahmad Salameh Saed': 'Saed Al Rosan',
        'Mahmoud Saleh Mohannad Abutaha': 'Mohannad Abu Taha',
        'Mahmoud Ahmed Nizar Alrashdan': 'Nizar Al Rashdan',
        "Ra'ed Mahmoud Abdallah Alfakhori": 'Abdallah Al Fakhouri',
        'Ratib Mohammad Mohammad Aldaoud': 'Mohammad Al-Dawoud',
    },
    'Morocco': {
        'Azz-Eddine Ounahi': 'Azzedine Ounahi', 'Monir El Kajoui': 'Munir Mohamedi',
    },
    'Netherlands': {
        'Micky Van De Ven': 'Mickey van de Ven',
    },
    'New Zealand': {
        'Maxime Teremoana Crocombe': 'Max Crocombe', 'Timothy John Payne': 'Tim Payne',
        'Christopher Grant Wood': 'Chris Wood', 'Alexander Noah Paulsen': 'Alex Paulsen',
        'Benjamin Peter Waine': 'Ben Waine', 'Benjamin Craig Old': 'Ben Old',
        'Thomas Jefferson Smith': 'Tommy Smith',
    },
    'Norway': {
        'Thelonious Gerard Aasgaard': 'Thelo Aasgaard',
    },
    'Panama': {
        'Cristian Jesus Martinez': 'Christian Martinez',
    },
    'Paraguay': {
        'Alejandro Sebastian Romero Gamarra': 'Kaku',
    },
    'Portugal': {
        'SEMEDONélson Nelson': 'Nélson Semedo', 'Luiz Matheus': 'Matheus Nunes',
        'Miguel Bruno': 'Bruno Fernandes', 'RAMOSGonçalo Goncalo': 'Gonçalo Ramos',
        'António Francisco Trincao': 'Trincão', 'Manuel Goncalo': 'Gonçalo Guedes',
        'Diogo Ruben': 'Rúben Neves', 'Vitor Vitinha': 'Vitinha', 'Samuel Samu Costa': 'Samuel Almeida Costa',
        'Alexandre Nuno': 'Nuno Mendes',
    },
    'Qatar': {
        'Miguel Pedro': 'Ró-Ró', 'Michel Lucas': 'Lucas Mendes', 'Alaaeldin Ahmed': 'Ahmed Alaa Eldin',
        'Junior Edmilson': 'Edmílson', 'Khalid Hassan Alhaydos': 'Hassan Al Haydos',
        'Hassan Akram': 'Akram Afif', 'Mohamed Ayoub Aloui': 'Ayoub Al-Oui', 'Elamin Homam': 'Homam Ahmed',
        'KHOUKHIBoualem Boualem': 'Boualem Khoukhi', 'Mohamed Ahmed Alganehi': 'Ahmed Al Ganehi',
        'Hussain Sultan': 'Sultan Al Brake', 'Mohammad Tahsin': 'Tahsin Jamshid',
        'Alhussein Alhashmi': 'Hashemi Al Hussain', 'Naceur Mohamed Manai': 'Mohamed Al-Mannai',
    },
    'Saudi Arabia': {
        'Dhahi Nawaf Alaqidi': 'Nawaf Al Aqidi', 'Ali Abdulelah Alamri': 'Abdulelah Al Amri',
        'Mohammed Hassan Altambakti': 'Hassan Al Tambakti', 'Essa Nasser Aldawsari': 'Nasser Al Dawsari',
        'Fahad Musab Aljuwayr': 'Musab Al Juwayr', 'Yahya Aiman Yahya': 'Ayman Yahya',
        'Tariq Feras': 'Firas Al Brikan', 'Mohammed Salem Aldawsari': 'Salem Al Dawsari',
        'Khalid Saleh': 'Saleh Al Shehri', 'Meshari Nawaf Bu Washl': 'Nawaf Boushal',
        'Kadish Hassan': 'Hassan Kadesh', 'Mohammed Abdullah Alkhaibari': 'Abdullah Al Khaibari',
        'Mubarak Ziyad Aljohani': 'Ziyad Al-Johani', 'Essa Khalid Alghannam': 'Khalid Al Ghannam',
        'Mohsen Ala Alhajji': 'Alaa Al Hejji', 'Abdulrahman Abdullah Alhamddan': 'Abdullah Al-Hamdan',
        'Khalil Mohammed Alowais': 'Mohammed Al Owais', 'Ali Ahmed': 'Ahmed Al Kassar',
        'Ibrahim Mohamed': 'Mohammed Kanno', 'Saad Moteb Alharbi': 'Moteb Al Harbi',
        'Abdullatif Jehad Thikri': 'Jehad Thakri', 'Waheeb Mohammed Abu Alshamat': 'Mohammed Abu Al Shamat',
    },
    'South Africa': {
        'Samukele Alucious Kabini': 'Samukelo Kabini',
    },
    'South Korea': {
        'Seunggyu Kim': 'Seung-Gyu Kim', 'Hanbeom Lee': 'Han-bum Lee', 'Gihyuk Lee': 'Gi-hyuk Lee',
        'Minjae Kim': 'Min-Jae Kim', 'Taehyeon Kim': 'Tae-hyeon Kim', 'Inbeom Hwang': 'In-beom Hwang',
        'Seungho Paik': 'Seung-Ho Paik', 'Guesung Cho': 'Gue-Sung Cho', 'Hee Chan Hwang': 'Hwang Heechan',
        'Bumkeun Song': 'Bum-keun Song', 'Taeseok Lee': 'Tae-seok Lee', 'Wije Cho': 'Cho Wi-Je',
        'Moonhwan Kim': 'Moon-hwan Kim', 'Jinseob Park': 'Jin-seob Park', 'Junho Bae': 'Joon-ho Bae',
        'Hyeongyu Oh': 'Hyun-Gyu Oh', 'Kangin Lee': 'Kang-in Lee', 'Hyunjun Yang': 'Hyun-jun Yang',
        'Hyeonwoo Jo': 'Hyeon-woo Jo', 'Youngwoo Seol': 'Young-woo Seol', 'Jingyu Kim': 'Jin-Gyu Kim',
        'Jisung Eom': 'Ji-sung Eom', 'Donggyeong Lee': 'Dong-gyeong Lee',
    },
    'Spain': {
        'Pablo Gavi': 'Pablo Gavira', 'Daniel Olmo': 'Dani Olmo', 'Yeremy Jesús Pino': 'Yeremi Pino',
        'Alejandro Baena': 'Álex Baena', 'Rodrigo Rodri': 'Rodri', 'Nicholas Williams': 'Nico Williams',
        'Pedro Pedri': 'Pedri', 'Marc Cucurella': 'Cucurella',
    },
    'Sweden': {
        'Victor Jörgen Lindelof': 'Victor Nilsson-Lindelöf',
    },
    'Switzerland': {
        'Ardon Jashari': 'Ardon Jasari', 'Eray Ervin Coemert': 'Eray Cömert',
    },
    'Tunisia': {
        'Adam Arous': 'Adem Arous', 'Mohamed Elyes Achouri': 'Elias Achouri',
        'Mohamed Amine Ben Hmida': 'Mohamed Amine Ben Hamida',
    },
    'Türkiye': {
        'Ça ğ lar Soyuncu': 'Çağlar Söyüncü', 'Abdülker Bardakci': 'Abdülkerim Bardakcı',
        'Ismailİsma Yuksek': 'İsmail Yüksek', 'Barı ş Alper Yilmaz': 'Baris Yilmaz',
    },
    'USA': {
        'Matthew Charles Turner': 'Matt Turner', 'Christopher Jeffrey Richards': 'Chris Richards',
        'Giovanni Alejandro Reyna': 'Gio Reyna', 'Timothy Michael Ream': 'Tim Ream',
        'Alexander Michael Freeman': 'Alex Freeman', 'Maximilian Michael Arfsten': 'Max Arfsten',
        'Timothy Tarpeh Weah': 'Tim Weah', 'Matthew Andrew Geary Freese': 'Matt Freese',
        'Christopher Keith Brady': 'Chris Brady',
    },
    'Uruguay': {
        'Radrigo Zalazar': 'Rodrigo Zalazar',
    },
    'Uzbekistan': {
        'Khojiakbar Alijonov': 'Khodjiakbar Alijonov', 'Farrukh Sayfiev': 'Farrukh Sayfiyev',
        'Rustamjon Ashurmatov': 'Rustam Ashurmatov', 'Odiljon Xamrobekov': 'Odiljon Hamrobekov',
        'Sherzod Nasrullaev': 'Sherzod Nasrullayev', 'Umarbek Eshmurodov': 'Umar Eshmurodov',
        'Botirali Ergashev': 'Botir Ergashev', 'Dostonbek Khamdamov': 'Dostonbek Xamdamov',
        'Abdulla Abdullaev': 'Abdulla Abdullayev', 'Behruzjon Karimov': 'Bekhruz Karimov',
        'Avazbek Ulmasaliyev': 'Avazbek Ulmasaliev', 'Jakhongir Urozov': "Jakhongir O'rozov",
    },
}
ALIAS_FICHA = {(pais(sel), normalizar(nombre)): alias for sel, nombres in VARIANTES_FICHA.items()
              for nombre, alias in nombres.items()}

# Mismo nombre o doble nacionalidad. Hemos contrastado nombre, selección y club en las dos fuentes. Solo se utiliza un ID si la API lo devuelve en esta ejecución
IDS_REVISADOS = {
    ("brazil", "jose ederson silva", "atalanta bergamo"): 81440,
    ("brazil", "ederson ederson", "fenerbahce sk"): 3222,("morocco", "mohamed amine sbai", "angers sco"): 185033,
    ("cote d ivoire", "mohamed kone", "sporting charleroi"): 170943,("portugal", "vitor vitinha", "paris saint germain"): 178722,}


def ficha(p, seleccion, club=None, mundial=False):
    return dict(id=p["id"], nombre=p.get("name") or "", completo=" ".join(
        v for v in (p.get("firstName"), p.get("lastName")) if v), seleccion=pais(seleccion),
        fecha=p.get("dateOfBirth"), club=club or "", mundial=mundial)


def convocatoria(token):
    datos = api("/competitions/WC/teams?season=2026", token)
    validar_edicion(datos, "WC", 2026)
    equipos = datos["teams"]
    perfiles = [ficha(p, eq["name"], mundial=True) for eq in equipos for p in eq.get("squad") or [] if p.get("id")]
    avisos = []
    if len(equipos) != 48:
        avisos.append(f"El Mundial devuelve {len(equipos)} selecciones; en el curso son 48.")
    vacias = [eq["name"] for eq in equipos if not eq.get("squad")]
    if vacias:
        avisos.append("Selecciones sin plantilla en la API: " + ", ".join(vacias))
    return perfiles, avisos

# Club del jugador durante el torneo y división en 2025/26. Creamo un respaldo fechado para cuando el plan gratuito deniega el histórico. Se prioriza la consulta a football-data.
# Fuentes: clasificaciones finales oficiales, no la liga de los clubes a día de hoy.
# PL: https://www.premierleague.com/en/tables/premier-league/2025-26
# PD: https://www.laliga.com/laliga-easports/resultados/2025-26/jornada-38
# BL1: https://www.bundesliga.com/en/bundesliga/table/2025-2026
# SA: https://images.legaseriea.it/image/private/fl_attachment/prd/qh1hx4kdoeqm5bxyn9lo.pdf
# FL1: https://ligue1.com/fr/feuille-de-match/l1_championship_match_73419/summary
CLUBES_2526 = {
    "PL": ("Arsenal FC|Manchester City FC|Manchester United FC|Aston Villa FC|Liverpool FC|AFC Bournemouth|"
           "Sunderland AFC|Brighton & Hove Albion FC|Brentford FC|Chelsea FC|Fulham FC|Newcastle United FC|"
           "Everton FC|Leeds United FC|Crystal Palace FC|Nottingham Forest FC|Tottenham Hotspur FC|"
           "West Ham United FC|Burnley FC|Wolverhampton Wanderers FC"),
    "PD": ("FC Barcelona|Real Madrid C. F.|Villarreal CF|Atlético de Madrid|Real Betis|RC Celta Vigo|"
           "Getafe CF|Rayo Vallecano|Valencia CF|Athletic Club|Real Sociedad|RCD Espanyol|CA Osasuna|"
           "Girona FC|RCD Mallorca|Sevilla FC|Deportivo Alavés|Elche CF|Levante UD|Real Oviedo"),
    "BL1": ("FC Bayern München|Borussia Dortmund|RB Leipzig|VfB Stuttgart|TSG Hoffenheim|Bayer 04 Leverkusen|"
            "SC Freiburg|Eintracht Frankfurt|FC Augsburg|1. FSV Mainz 05|1. FC Union Berlin|Borussia Mönchengladbach|"
            "Hamburger SV|1. FC Köln|SV Werder Bremen|VfL Wolfsburg|1. FC Heidenheim 1846|FC St. Pauli"),
    "SA": ("FC Internazionale Milano|SSC Napoli|AS Roma|Como|AC Milan|Juventus FC|Atalanta Bergamo|Bologna FC|"
           "SS Lazio|Udinese|US Sassuolo|Torino FC|Parma|Cagliari|ACF Fiorentina|Genoa CFC|US Lecce|"
           "US Cremonese|Hellas Verona FC|Pisa SC"),
    "FL1": ("Paris Saint-Germain|RC Lens|Lille OSC|Olympique Lyonnais|Olympique Marseille|Stade Rennais FC|"
            "AS Monaco|RC Strasbourg|Toulouse FC|FC Lorient|Paris FC|Stade Brestois 29|Angers SCO|"
            "Le Havre AC|AJ Auxerre|OGC Nice|FC Nantes|FC Metz"),}

# Equivalencias de nombres de clubes entre el excel y el API (no de jugadores)
VARIANTES_CLUB = {
    "Atlético de Madrid": "Atlético Madrid|Club Atlético de Madrid",
    "RC Celta Vigo": "Celta|Celta de Vigo|RC Celta de Vigo|Real Club Celta de Vigo",
    "RCD Espanyol": "Espanyol de Barcelona", "Athletic Club": "Athletic Bilbao|Athletic Club Bilbao",
    "Real Betis": "Real Betis Balompié", "FC Internazionale Milano": "Inter|Internazionale|Inter Milan",
    "Atalanta Bergamo": "Atalanta|Atalanta BC", "Bologna FC": "Bologna FC 1909",
    "Cagliari": "Cagliari Calcio", "Parma": "Parma Calcio 1913", "Como": "Como 1907",
    "US Sassuolo": "US Sassuolo Calcio", "Udinese": "Udinese Calcio", "RC Strasbourg": "RC Strasbourg Alsace",
    "Lille OSC": "LOSC Lille|Lille", "Olympique Marseille": "Olympique de Marseille|Marseille",
    "Paris Saint-Germain": "Paris Saint-Germain FC|PSG", "TSG Hoffenheim": "TSG 1899 Hoffenheim",
    "FC Bayern München": "Bayern Munich|Bayern", "SC Freiburg": "Sport-Club Freiburg",
    "Wolverhampton Wanderers FC": "Wolves", "1. FC Union Berlin": "Union Berlin",}


def base_club(texto):
    n = re.sub(r"\b(c f|f c)\b", "", normalizar(texto))
    # No se eliminan palabras como 'City' o 'United', que sí distinguen a los clubes
    return " ".join(w for w in n.split() if w not in {"cf", "fc", "afc", "ac", "sc", "as", "ssc", "cfc", "ud", "rcd"})


EQUIV_CLUB = {base_club(alt): base_club(oficial) for oficial, alts in VARIANTES_CLUB.items() for alt in alts.split("|")}


def clave_club(nombre):
    n = base_club(nombre)
    return EQUIV_CLUB.get(n, n)


REFERENCIA = {clave_club(c): LIGAS[k][0] for k, lista in CLUBES_2526.items() for c in lista.split("|")}
# Huella del VOCABULARIO de clubes revisado en el excell entregado. Si cambia ese vocabulario, un nombre no reconocido queda pendiente en vez de contar como 'otras'
HUELLA_CLUBES_CURSO = "030669d97a797b195959e837490bc60febdac399d3cc78015059a568c41f5fa7"


def apariciones(codigo, temporada, token):
    """Evidencia histórica de partidos: solo titulares y sustituciones, nunca el banquillo entero."""
    datos = api(f"/competitions/{codigo}/matches?season={temporada}", token)
    registros, clubes, completos = {}, {}, 0
    finalizados = 0
    for m in datos["matches"]:
        if m.get("status") != "FINISHED":
            continue
        anio = str((m.get("season") or {}).get("startDate") or (datos.get("filters") or {}).get("season") or "")[:4]
        if anio != str(temporada) or (m.get("competition") or {}).get("code", codigo) != codigo:
            raise ValueError(f"Partido sin edición verificable: {codigo} {temporada}.")
        finalizados += 1
        for lado in ("homeTeam", "awayTeam"):
            eq = m[lado]
            clubes[eq["id"]] = eq
            for p in eq.get("lineup") or []:
                if p.get("id"):
                    registros[p["id"], eq["id"]] = (p, eq)
        for cambio in m.get("substitutions") or []:
            eq = cambio.get("team") or {}
            for campo in ("playerIn", "playerOut"):
                p = cambio.get(campo) or {}
                if p.get("id") and eq.get("id"):
                    registros[p["id"], eq["id"]] = (p, eq)
        completos += all(len(m[lado].get("lineup") or []) == 11 for lado in ("homeTeam", "awayTeam"))
    return list(registros.values()), list(clubes.values()), completos, finalizados

# Consultamos PL, PD, BL1, SA y FL1 en la temporada 2025/26. Como el plan gratuito a veces restringe históricos o alineaciones completas 
# incluimos el listado oficial de los 96 clubes de 2025/26 como respaldo para clasificar el club del excel sin perder convocados por culpa de la cuota.
def plantillas_ligas(token):
    """Extrae futbolistas por competición y registra qué evidencia proporciona cada consulta."""
    perfiles, filas, fuentes = [], [], []
    indice = defaultdict(set)
    for codigo, (liga, esperados) in LIGAS.items():
        notas = []
        equipos, historicos, edicion = [], [], "desconocida"
        try:
            d = api(f"/competitions/{codigo}/teams?season=2025", token)
            validar_edicion(d, codigo, 2025)
            historicos = equipos = d["teams"]
            edicion = "2025/26"
        except (OSError, ValueError, KeyError) as e:
            notas.append(f"Equipos históricos no disponibles: {e}")
        if not any(eq.get("squad") for eq in equipos):
            # Solo para obtener identidades y fechas invariables nunca asigna la liga de junio.
            try:
                d = api(f"/competitions/{codigo}/teams", token)
                equipos = d["teams"]
                edicion = str((d.get("season") or {}).get("startDate") or "vigente")[:10]
                notas.append("Plantillas sin filtro usadas solo para identificar jugadores.")
            except (OSError, ValueError, KeyError) as e:
                notas.append(f"Plantillas no disponibles: {e}")
        for eq in equipos:
            for p in eq.get("squad") or []:
                if p.get("id"):
                    perfiles.append(ficha(p, p.get("nationality"), eq["name"] if edicion == "2025/26" else None))
                    filas.append((liga, eq["name"], p["id"], p.get("name"), "plantilla devuelta", edicion))
        try:
            reg, eq_partidos, completos, n_partidos = apariciones(codigo, 2025, token)
            historicos = historicos + eq_partidos
        except (OSError, ValueError, KeyError) as e:
            reg, completos, n_partidos = [], None, None
            notas.append(f"Alineaciones no disponibles: {e}")
        for p, eq in reg:
            perfiles.append(ficha(p, p.get("nationality"), eq["name"]))
            filas.append((liga, eq["name"], p["id"], p.get("name"), "aparición en liga", "2025/26"))
        for eq in historicos:
            for nombre in [eq.get("name"), eq.get("shortName")]:
                if clave_club(nombre):
                    indice[clave_club(nombre)].add(liga)
        if n_partidos and completos == 0:
            notas.append("La respuesta no incluye onces completos.")
        fuentes.append((liga, edicion, esperados, len({e["id"] for e in historicos}),
                        sum(bool(e.get("squad")) for e in equipos), n_partidos, completos, "; ".join(notas) or "OK"))
    fuentes = pd.DataFrame(fuentes, columns=["liga", "temporada_consulta_plantillas", "clubes_esperados",
                             "clubes_historicos_API", "plantillas_con_datos", "partidos_finalizados_API",
                             "partidos_con_ambos_onces", "observaciones"])
    jugadores = pd.DataFrame(filas, columns=["liga_consulta", "club_api", "id", "nombre_api", "evidencia",
                                             "temporada_consulta"]).drop_duplicates()
    return perfiles, indice, jugadores, fuentes


def asignar_ligas(grupo, indice):
    """Cruce por el CLUB del Excel. No aparecer en una plantilla de la API no demuestra nada."""
    nombres = "\n".join(sorted({normalizar(x) for x in grupo.club_jugador.dropna()}))
    revisados = hashlib.sha256(nombres.encode()).hexdigest() == HUELLA_CLUBES_CURSO
    def asignar(nombre):
        clave = clave_club(nombre)
        ligas = indice.get(clave, set())
        ref = REFERENCIA.get(clave)
        if len(ligas) > 1 or (ligas and ref and ref not in ligas):
            return "Sin determinar", "Discrepancia entre catálogos"
        if ligas:
            return next(iter(ligas)), "Club del Excel en la competición 2025/26 de la API"
        if ref:
            return ref, "Club del Excel en la clasificación oficial 2025/26"
        if revisados and clave:
            return "Otras ligas", "Club contrastado con el listado completo de los 96 clubes"
        return "Sin determinar", "Club sin identificar en un fichero distinto o sin nombre"
    grupo[["liga", "fuente_liga"]] = pd.DataFrame([asignar(v) for v in grupo.club_jugador], index=grupo.index)

def palabras(nombre):
    t = re.sub(r"['’]", "", nombre)
    return frozenset(x for x in normalizar(t).split() if x not in {"de", "da", "do", "dos", "das", "del", "la"})



# Emparejamos con dos pasadas dentro de la misma selección: primero puntuamos coincidencias (5=revisado, 4=exacto, 3=compuesto, 2=apellido+club)
# y descartamos empates ambiguos para no asignar el mismo ID a dos filas. Luego solo para los IDs sin fecha o selecciones con huecos, pedimos la ficha
# individual (/persons/{id}) para completar nombres completos y fechas.
def cruzar_fechas(grupo, perfiles, token=None):
    """Mantén todas las filas del Excel. No asignes un ID a dos filas, ni resuelvas empates al azar."""
    info = {}
    pais_por_id, selecciones_wc = defaultdict(set), defaultdict(set)
    #primero reunimos alias y fechas de TODAS las apariciones del mismo identificador.
    for p in perfiles:
        pid = p["id"]
        f = info.setdefault(pid, {"nombres": set(), "fechas": set(), "clubes": set()})
        f["nombres"].update(x for x in (p["nombre"], p["completo"]) if x)
        if p["fecha"]:
            fecha = pd.to_datetime(str(p["fecha"])[:10], format="%Y-%m-%d", errors="coerce")
            if pd.notna(fecha) and fecha < pd.Timestamp("2026-06-11"):
                f["fechas"].add(fecha)
        if p["club"]:
            f["clubes"].add(clave_club(p["club"]))
        if p["seleccion"]:
            pais_por_id[pid].add(p["seleccion"])
            if p["mundial"]:
                selecciones_wc[pid].add(p["seleccion"])
    por_pais = defaultdict(list)
    for pid, ps in pais_por_id.items():
        #en caso de doble nacionalidad, la selección observada en el Mundial tiene prioridad
        equipos_wc = selecciones_wc.get(pid, set())
        if len(equipos_wc) > 1:
            continue
        for seleccion in (equipos_wc or ps):
            por_pais[seleccion].append((pid, [palabras(n) for n in info[pid]["nombres"]]))
    #Las propuestas se evalúan conjuntamente: el resultado es independiente del orden del excell
    propuestas, dudas = [], []
    for r in grupo.itertuples():
        seleccion = pais(r.seleccion)
        nombre = r.jugador
        if normalizar(nombre) == "mc":
            nombre = ALIAS_MC.get((seleccion, normalizar(r.club_jugador)), "")
        alias_ficha = ALIAS_FICHA.get((seleccion, normalizar(r.jugador)), "")
        variantes = {palabras(nombre), palabras(alias_ficha)} - {frozenset()}
        puntuaciones = {}
        for pid, alias in por_pais[seleccion]:
            for a in variantes:
                for b in alias:
                    if not a or not b:
                        continue
                    if a == b:
                        nivel = 4
                    elif min(len(a), len(b)) >= 2 and (a <= b or b <= a):
                        nivel = 3
                    elif a & b and clave_club(r.club_jugador) in info[pid]["clubes"]:
                        comun = {t for t in (a & b) if len(t) >= 4}
                        iniciales_a = {t[0] for t in a - comun}
                        iniciales_b = {t[0] for t in b - comun}
                        abreviadas = {t for t in (a | b) if len(t) == 1}
                        nivel = 2 if comun and iniciales_a & iniciales_b & abreviadas else 0
                    else:
                        nivel = 0
                    if nivel:
                        puntuaciones[pid] = max(puntuaciones.get(pid, 0), nivel)
        revisado = IDS_REVISADOS.get((seleccion, normalizar(r.jugador), normalizar(r.club_jugador)))
        if revisado in info and (not selecciones_wc.get(revisado) or seleccion in selecciones_wc[revisado]):
            puntuaciones[revisado] = 5
        nivel = max(puntuaciones.values(), default=0)
        opciones = sorted(i for i, v in puntuaciones.items() if v == nivel)
        if len(opciones) > 1:
            club = clave_club(r.club_jugador)
            por_club = [i for i in opciones if club and club in info[i]["clubes"]]
            if len(por_club) == 1:
                opciones = por_club
        propuestas.append((opciones[0], nivel) if len(opciones) == 1 else (None, 0))
        dudas.append(" | ".join(f"{i}: {min(info[i]['nombres'], key=lambda n: (len(n), n))}"
                                for i in opciones if info[i]["nombres"]))
    por_id = defaultdict(list)
    for pos, (pid, nivel) in enumerate(propuestas):
        if pid is not None:
            por_id[pid].append((pos, nivel))
    ids, estados = [None] * len(grupo), ["Candidatos ambiguos" if d else "Sin coincidencia" for d in dudas]
    for pid, candidatos in por_id.items():
        mejor = max(n for _, n in candidatos)
        primeros = [i for i, n in candidatos if n == mejor]
        for pos, _ in candidatos:
            estados[pos] = "ID disputado por varias filas"
        if len(primeros) == 1:
            pos = primeros[0]
            ids[pos] = pid
            estados[pos] = {5: "Identidad revisada por nombre, club y selección", 4: "Nombre exacto",
                            3: "Nombre compuesto", 2: "Nombre y club histórico"}[mejor]

    # Las plantillas a menudo traen solo el nombre corto. Pedimos los nombres completos de los candidatos del Mundial que quedaron libres, y las fechas que falten en IDs
    # ya identificados. Hacemos esto como una segunda pasada selectiva en l aque cada ficha se descarga una vez.
    usados = {i for i in ids if i is not None}
    sin_id = {pais(seleccion) for seleccion, pid in zip(grupo.seleccion, ids) if pid is None}
    pendientes = {pid for pid in usados if not info[pid]["fechas"]}
    pendientes.update(pid for pid, selecciones in selecciones_wc.items()
                      if pid not in usados and selecciones & sin_id)
    # La plantilla histórica del Schalke (GET /teams/6) permite localizar a Ljubičić aunque falte en la lista abreviada del Mundial y jugara en segunda división.
    if any(pd.isna(pid) and pais(r.seleccion) == "austria" and normalizar(r.jugador) == "dejan ljubicic"
           for pid, r in zip(ids, grupo.itertuples())):
        pendientes.add(10656)
    if token and pendientes:
        print(f"Se comprobarán hasta {len(pendientes)} fichas individuales; se reutilizan las de la caché.", flush=True)
        nuevas = []
        for pid in sorted(pendientes):
            try:
                persona = api(f"/persons/{pid}", token)
                if persona.get("id") == pid:
                    nuevas.append(ficha(persona, persona.get("nationality")))
            except HTTPError as e:
                if e.code == 404:
                    continue
                print(f"Consulta de fichas detenida: HTTP {e.code}. Se conservarán las fechas confirmadas.")
                break
            except (OSError, ValueError) as e:
                print(f"No se pudo completar la consulta de fichas: {e}")
                break
        if nuevas:
            #ahora siin token 
            return cruzar_fechas(grupo, perfiles + nuevas)
    fechas = []
    for i, pid in enumerate(ids):
        ff = info[pid]["fechas"] if pid is not None else set()
        fechas.append(next(iter(ff)) if len(ff) == 1 else pd.NaT)
        if pid is not None and len(ff) != 1:
            estados[i] += " / " + ("fechas contradictorias" if ff else "sin fecha en API")
    grupo["id"] = pd.array(ids, dtype="Int64")
    grupo["fecha"] = pd.to_datetime(fechas)
    grupo["metodo_cruce"] = estados
    grupo["candidatos_api"] = dudas
    if grupo.id.dropna().duplicated().any():
        raise ValueError("Un ID de la API aparece dos veces en el excel.")


LISTA_FIFA = "https://fdp.fifa.org/assetspublic/ce281/pdf/SquadLists-English.pdf"

# Contrastamos los datos con el PDF oficial de convocados de la FIFA extrayendo dorsal, nombre, fecha y club con regex.
# Al parsear el PDF vimos que la ligadura "fi" salía como byte nulo, por eso la sustituimos antes de limpiar. Si hay diferencia 
# entre la API y la FIFA, priorizamos la lista oficial pero conservamos ambas fechas en el CSV para poder trazarla si es necesario.
def lista_oficial():
    """Lee la lista pública de la FIFA. Solo requiere una descarga para las 48 selecciones."""
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError
    ruta = OUT / "cache" / "FIFA_convocados_2026.pdf"
    if ruta.is_file():
        contenido = ruta.read_bytes()
    else:
        peticion = Request(LISTA_FIFA, headers={"User-Agent": "ICAI-Proyecto-Mundial-2026/1.1"})
        with urlopen(peticion, timeout=35) as respuesta:
            contenido = respuesta.read()
    if not contenido.startswith(b"%PDF-"):
        raise ValueError("La descarga de la FIFA no contiene un PDF.")
    try:
        pdf = PdfReader(BytesIO(contenido))
    except PdfReadError as e:
        raise ValueError("El PDF de la FIFA no se pudo leer.") from e
    equipos = defaultdict(list)
    for pagina in pdf.pages:
        texto = pagina.extract_text(extraction_mode="layout", layout_mode_scale_weight=1.5)
        equipo = re.search(r"^\s*([^\n()]+?)\s+\([A-Z]{3}\)\s*$", texto, re.M)
        if not equipo:
            continue
        seleccion = pais(equipo[1].strip())
        for linea in texto.splitlines():
            fila = re.match(r"^\s*(\d{1,2})\s*(?:GK|DF|MF|FW)\s*(.+?)(\d{2}/\d{2}/\d{4})(.*)", linea)
            if not fila:
                continue
            dorsal, nombres, fecha, resto = fila.groups()
            #La fuente del PDF codifica la ligadura «fi» como un carácter sin mapa.
            nombres = re.sub(r"([a-z])([A-Z]{2,})", r"\1 \2", nombres.replace("\x00", "fi"))
            club = re.match(r"(.*?)\s*\([A-Z]{3}\)", resto.replace("\x00", "fi"))
            equipos[seleccion].append((int(dorsal), palabras(nombres), normalizar(nombres).replace(" ", ""),
                                       clave_club(club[1]) if club else "", pd.to_datetime(fecha, format="%d/%m/%Y")))
    if len(equipos) != 48 or any(len({r[0] for r in filas}) != 26 for filas in equipos.values()):
        raise ValueError("El formato o la composición de la lista oficial han cambiado.")
    if not ruta.is_file():
        ruta.parent.mkdir(parents=True, exist_ok=True)
        temporal = ruta.with_suffix(f".{os.getpid()}.tmp")
        temporal.write_bytes(contenido)
        temporal.replace(ruta)
    return equipos

def contrastar_fechas(grupo, avisos):
    """Conserva las dos fechas y da prioridad a la lista oficial ante una discrepancia."""
    grupo["fecha_api"] = grupo.fecha
    grupo["fecha_fifa"] = pd.NaT
    grupo["fuente_fecha"] = np.where(grupo.fecha.notna(), "football-data.org", "Sin fecha")
    try:
        equipos = lista_oficial()
    except (OSError, ImportError, ValueError) as e:
        avisos.append(f"No se pudo contrastar la lista FIFA. Se mantienen las fechas de la API. {e}")
        return
    propuestas = defaultdict(list)
    for r in grupo.itertuples():
        sel, club = pais(r.seleccion), clave_club(r.club_jugador)
        nombre = ALIAS_MC.get((sel, normalizar(r.club_jugador)), "") if normalizar(r.jugador) == "mc" else r.jugador
        variantes = {palabras(nombre), palabras(ALIAS_FICHA.get((sel, normalizar(r.jugador)), ""))} - {frozenset()}
        candidatas = []
        for dorsal, nombres, compacto, club_fifa, fecha in equipos.get(sel, []):
            mismo_club = bool(club and club == club_fifa)
            if any(len(v) >= 2 and v <= nombres for v in variantes):
                candidatas.append((3 if mismo_club else 2, dorsal, fecha))
            elif mismo_club and any(any(len(p) >= 4 for p in v) and all(p in compacto for p in v if len(p) >= 2)
                                   for v in variantes):
                candidatas.append((1, dorsal, fecha))
        if candidatas:
            nivel = max(c[0] for c in candidatas)
            mejores = [c for c in candidatas if c[0] == nivel]
            if len(mejores) == 1:
                _, dorsal, fecha = mejores[0]
                propuestas[sel, dorsal].append((r.Index, fecha))
    for coincidencias in propuestas.values():
        if len(coincidencias) == 1:
            indice, fecha = coincidencias[0]
            grupo.at[indice, "fecha_fifa"] = fecha
    hay_fifa = grupo.fecha_fifa.notna()
    sin_api = hay_fifa & grupo.fecha_api.isna()
    distintas = hay_fifa & grupo.fecha_api.notna() & grupo.fecha_api.ne(grupo.fecha_fifa)
    grupo.loc[sin_api, "fuente_fecha"] = "FIFA (sin fecha de la API)"
    grupo.loc[distintas, "fuente_fecha"] = "FIFA (discrepancia con la API)"
    grupo["fecha"] = grupo.fecha_fifa.combine_first(grupo.fecha_api)
    avisos.append(f"Fechas contrastadas con la FIFA: {int(hay_fifa.sum())}. "
                  f"La lista oficial completa {int(sin_api.sum())} fechas y resuelve {int(distintas.sum())} discrepancias.")


def analizar(token, grupo, completar=True):
    perfiles, avisos = [], []
    try:
        perfiles, avisos = convocatoria(token)
    except HTTPError as e:
        if e.code == 401:
            raise ValueError("football-data.org ha rechazado el token (401).") from None
        avisos.append(f"Plantillas del Mundial no disponibles: HTTP {e.code}.")
    except (OSError, ValueError, KeyError) as e:
        avisos.append(f"Plantillas del Mundial no disponibles: {e}")
    try:
        wc, _, completos_wc, total_wc = apariciones("WC", 2026, token)
    except (OSError, KeyError, ValueError) as e:
        wc, completos_wc, total_wc = [], None, None
        avisos.append(f"Alineaciones del Mundial no disponibles: {e}")
    ids_wc = {p["id"] for p, eq in wc}
    perfiles.extend(ficha(p, eq["name"], mundial=True) for p, eq in wc)
    perf_clubes, indice, liga_api, fuentes = plantillas_ligas(token)
    perfiles.extend(perf_clubes)
    if not perfiles:
        raise ValueError("La API no proporcionó fichas, plantillas ni alineaciones. Revisa el token, "
                         "la conexión y el plan de football-data.org. " + " ".join(avisos))
    asignar_ligas(grupo, indice)
    cruzar_fechas(grupo, perfiles, token if completar else None)
    contrastar_fechas(grupo, avisos)
    grupo["aparicion_wc_api"] = pd.array([True if pd.notna(i) and i in ids_wc else pd.NA
                                         for i in grupo.id], dtype="boolean")
    #Los no observados no se convierten en «no jugaron» si el plan oculta alineaciones/cambios.
    fuentes["partidos_mundial_API"] = total_wc
    fuentes["partidos_mundial_con_ambos_onces"] = completos_wc
    return grupo, liga_api, fuentes, avisos


# Apartados 3 y 4: distribuciones, comparativa y conclusiones

def texto_nacimientos(meses, total):
    n = int(meses.sum())
    if not n:
        return f"No se ha confirmado ninguna fecha de los {total} convocados; no se puede interpretar la distribución."
    q1, q4 = int(meses.iloc[:3].sum()), int(meses.iloc[-3:].sum())
    texto = (f"Se analizan {n} de los {total} convocados ({100*n/total:.1f}%). "
             f"Nacieron {q1} entre enero y marzo ({100*q1/n:.1f}%) y {q4} entre octubre y diciembre ({100*q4/n:.1f}%). "
             f"Con igual probabilidad por día, se esperarían {100*DIAS[:3].sum()/DIAS.sum():.1f}% y "
             f"{100*DIAS[-3:].sum()/DIAS.sum():.1f}%, respectivamente. ")
    if n * DIAS.min() / DIAS.sum() >= 5:
        try:
            from scipy.stats import chisquare
            p = chisquare(meses.to_numpy(), n * DIAS / DIAS.sum()).pvalue
            texto += (f"Contraste de los doce meses: p={p:.3g}. " +
                      ("Hay evidencia de diferencias respecto a esa referencia. " if p < 0.05 else
                       "No se observa una diferencia estadísticamente significativa con esa referencia. "))
        except ImportError:
            pass  # El recuento y la comparación descriptiva no dependen de scipy.
    return texto + ("El resultado describe las fechas conocidas. " if n < total else "") + \
        "Esta distribución por sí sola no demuestra que nacer antes mejore el rendimiento deportivo."

# Calculamos la distribucion mensual de nacimientos (con test chi-cuadrado frente a la proporción real de días por mes, teniendo en cuenta 28.24 días en febrero),
# el ranking de las 5 grandes ligas, el desglose por selección y la comparación porcentual frente a 2018 (385/736) y 2022 (417/831).
def estadisticas(df):
    tabla = df.groupby("liga", observed=True).agg(convocados=("fila_excel", "size"),
        disputaron=("disputo", "sum"), participacion_desconocida=("disputo", lambda s: s.isna().sum()))
    tabla = tabla.reindex(GRANDES + ["Otras ligas", "Sin determinar"], fill_value=0)
    clasif = tabla.loc[GRANDES, "convocados"].sort_values(ascending=False)
    por_pais = pd.crosstab(df.seleccion, df.liga).reindex(columns=tabla.index, fill_value=0)
    meses = df.fecha.dt.month.value_counts().reindex(range(1, 13), fill_value=0)
    meses.index = MESES
    total, cinco = len(df), int(clasif.sum())
    pendientes = int(tabla.loc["Sin determinar", "convocados"])
    historia = pd.DataFrame({"Mundial": ["2018", "2022", "2026"], "Convocados": [736, 831, total],
                             "Cinco ligas": [385, 417, cinco], "Pendientes": [0, 0, pendientes]})
    historia["Mínimo (%)"] = 100 * historia["Cinco ligas"] / historia.Convocados
    historia["Máximo (%)"] = 100 * (historia["Cinco ligas"] + historia.Pendientes) / historia.Convocados
    p18, p22, p26 = historia["Mínimo (%)"]
    sup = historia.iloc[-1]["Máximo (%)"]
    if pendientes:
        cambio = f"queda entre {p26:.2f}% y {sup:.2f}% ({pendientes} sin liga confirmada)"
    else:
        cambio = f"fue del {p26:.2f}% ({p26-p22:+.2f} puntos porcentuales respecto a 2022)"
    lideres = " y ".join(clasif.index[clasif == clasif.max()])
    disputaron = int(tabla.loc[GRANDES, "disputaron"].sum())
    texto = [texto_nacimientos(meses, total),
        (f"{lideres}: {clasif.max()} convocados, el mayor recuento observado. " if cinco else "Sin convocados identificados en las cinco ligas. ")
        + f"Las cinco suman {cinco} convocados y {disputaron} que disputaron el Mundial según el Excel. "
        + f"Quedan {pendientes} sin clasificar por liga y {int(df.disputo.isna().sum())} sin dato de participación.",
        f"La cuota de las cinco ligas entre todos los convocados fue del {p18:.2f}% en 2018 y del {p22:.2f}% en 2022. "
        f"En 2026 {cambio}. La comparación utiliza convocados en las tres ediciones. "
        "Con estas tres ediciones no se puede atribuir causalmente el cambio a la ampliación."]
    if not pendientes:
        cuota = 100 * por_pais[GRANDES].sum(axis=1) / por_pais.sum(axis=1)
        texto[1] += (f" La mayor proporción de convocados de estas ligas corresponde a "
                     f"{', '.join(cuota.index[cuota.eq(cuota.max())])} ({cuota.max():.1f}%).")
    return meses, clasif, por_pais, historia, texto, tabla

# OpenStreetMap v0.6 devuelve la geometría del recinto no un punto único. Por eso calculamos el centro del bounding box (media de lat/lon
# mínimas y máximas) y verificamos que caiga dentro de un margen de ~15 km (0.15º). Si se pasa otro excell externo con --solo-estadios o falla un ID, usamos Nominatim
# filtrando por etiquetas de tipo 'stadium'.
_SEDES = [
    ("Estadio Azteca", "way/4758704", 19.303, -99.150),
    ("Estadio Akron", "way/133439454", 20.681, -103.463),
    ("BMO Field", "way/663457707", 43.633, -79.419),
    ("SoFi Stadium", "way/860635712", 33.953, -118.339),
    ("Gillette Stadium", "relation/18511570", 42.091, -71.264),
    ("MetLife Stadium", "way/24221553", 40.814, -74.074),
    ("Lincoln Financial Field", "way/32891768", 39.901, -75.168),
    ("Lumen Field", "relation/5838734", 47.595, -122.332),
    ("Mercedes-Benz Stadium", "way/536744534", 33.755, -84.401),
    ("Levi's Stadium", "way/296503400", 37.403, -121.970),
    ("NRG Stadium", "way/119422708", 29.685, -95.411),
    ("Arrowhead Stadium", "way/65960012", 39.049, -94.484),
    ("Hard Rock Stadium", "way/171419981", 25.958, -80.239),
    ("AT&T Stadium", "way/47086748", 32.748, -97.093),
    ("Estadio BBVA", "way/346397099", 25.669, -100.244),
    ("BC Place", "way/24705904", 49.277, -123.112)]
SEDES = {n: i for n, i, _, _ in _SEDES}
ESPERADA = {n: (la, lo) for n, _, la, lo in _SEDES}
# Nombre de FIFA para cada sede, en el mismo orden que _SEDES.
FIFA_SEDES = dict(zip(["Mexico City", "Guadalajara", "Toronto", "Los Angeles", "Boston", "New York New Jersey",
                       "Philadelphia", "Seattle", "Atlanta", "San Francisco Bay Area", "Houston", "Kansas City",
                       "Miami", "Dallas", "Monterrey", "Vancouver"], SEDES))
# Otros nombres con los que aparecen los recintos (patrocinios y denominaciones locales).
ALIAS_SEDES = {"Estadio Banorte": "Estadio Azteca", "Estadio Ciudad de Mexico": "Estadio Azteca",
               "Estadio Guadalajara": "Estadio Akron", "Estadio Monterrey": "Estadio BBVA",
               "BC Place Vancouver": "BC Place", "GEHA Field at Arrowhead Stadium": "Arrowhead Stadium"}
TOLERANCIA = 0.15  # grados (~15 km) entre la posición obtenida y la esperada


def sede_canonica(nombre):
    claves = {normalizar(k): k for k in SEDES}
    claves.update({normalizar(k + " Stadium"): v for k, v in FIFA_SEDES.items()})
    claves.update({normalizar(a): c for a, c in ALIAS_SEDES.items()})
    # El nombre puede venir como 'Seattle Stadium (Lumen Field)': se prueba cada parte.
    for parte in re.split(r"[()]", nombre):
        if normalizar(parte) in claves:
            return claves[normalizar(parte)]
    raise ValueError("Nombre de estadio sin equivalencia OSM")



def coordenadas_id(canonico):
    """Centro del rectángulo que contiene el contorno del estadio devuelto por OSM."""
    objeto = SEDES[canonico]
    datos = json.loads(descargar(f"https://api.openstreetmap.org/api/0.6/{objeto}/full.json"))["elements"]
    tipo, ident = objeto.split("/")
    principal = next(e for e in datos if e["type"] == tipo and e["id"] == int(ident))
    if tipo == "way":
        ids = set(principal["nodes"])
    else:
        exteriores = {m["ref"] for m in principal["members"] if m["type"] == "way" and m["role"] in ("outer", "")}
        ids = {i for e in datos if e["type"] == "way" and e["id"] in exteriores for i in e["nodes"]}
    nodos = [e for e in datos if e["type"] == "node" and e["id"] in ids]
    if not nodos:
        raise ValueError("El objeto no tiene geometría.")
    lat = (min(n["lat"] for n in nodos) + max(n["lat"] for n in nodos)) / 2
    lon = (min(n["lon"] for n in nodos) + max(n["lon"] for n in nodos)) / 2
    elat, elon = ESPERADA[canonico]
    if abs(lat - elat) > TOLERANCIA or abs(lon - elon) > TOLERANCIA:
        raise ValueError("El identificador ya no coincide con la zona del estadio.")
    return lat, lon, "https://www.openstreetmap.org/" + objeto


def coordenadas(nombre, ciudad=""):
    """Primero el objeto OSM conocido. Para otros excel (o si cambió el ID), búsqueda por nombre."""
    try:
        canonico = sede_canonica(nombre)
    except ValueError:
        canonico = None
    if canonico:
        try:
            return coordenadas_id(canonico)
        except (ValueError, KeyError, StopIteration, OSError):
            pass
    q = canonico if canonico else ", ".join(x for x in (nombre, ciudad) if x)
    params = {"q": q, "format": "jsonv2", "limit": 5, "extratags": 1}
    if canonico:
        params["countrycodes"] = "us,ca,mx"
    url = "https://nominatim.openstreetmap.org/search?" + urlencode(params)
    candidatos = []
    for r in json.loads(descargar(url)):
        tags = r.get("extratags") or {}
        if r.get("type") != "stadium" and "stadium" not in (tags.get("leisure"), tags.get("building")):
            continue
        lat, lon = float(r["lat"]), float(r["lon"])
        if canonico:
            a, b = ESPERADA[canonico]
            if abs(lat-a) > TOLERANCIA or abs(lon-b) > TOLERANCIA:
                continue
        candidatos.append((lat, lon, f"https://www.openstreetmap.org/{r['osm_type']}/{r['osm_id']}"))
    if not candidatos or any(abs(a-candidatos[0][0]) > .002 or abs(b-candidatos[0][1]) > .002
                             for a, b, _ in candidatos[1:]):
        raise ValueError("Sin coincidencia única de estadio en OpenStreetMap.")
    return candidatos[0]


def extraer_sedes(tabla):
    if "estadio" not in tabla:
        raise ValueError("El Excel de sedes necesita una columna llamada 'estadio'.")
    filas = []
    for nombre, sub in tabla.dropna(subset=["estadio"]).groupby("estadio", sort=False):
        texto = str(nombre).strip()
        ciudad = sub["ciudad_partido"].dropna() if "ciudad_partido" in sub else pd.Series(dtype=str)
        try:
            if not texto:
                raise ValueError("Nombre de estadio vacío.")
            lat, lon, url = coordenadas(texto, str(ciudad.iloc[0]) if len(ciudad) else "")
            estado = "Localizado"
        except (OSError, ValueError, KeyError, StopIteration) as exc:
            lat, lon, url, estado = None, None, None, str(exc) or type(exc).__name__
        filas.append((texto, lat, lon, url, estado))
    return pd.DataFrame(filas, columns=["estadio", "latitud", "longitud", "url_osm", "estado"])
def cargar_partidos(ruta):
    """Lee partidosWC26.xlsx (Bloque 1) y valida estadio, ronda y marcadores."""
    tabla = pd.read_excel(ruta)
    for c in ("estadio", "ronda"):
        tabla[c] = tabla[c].astype("string").str.strip()
        if tabla[c].fillna("").eq("").any():
            raise ValueError(f"Faltan valores en {c}")
    if tabla.index_partido.isna().any() or tabla.index_partido.duplicated().any():
        raise ValueError("Revisa los identificadores de partido.")
    marcadores = tabla[["marcador_local", "marcador_visitante"]].apply(pd.to_numeric)
    if marcadores.isna().any().any() or ((marcadores < 0) | (marcadores % 1 != 0)).any().any():
        raise ValueError("Marcadores incompletos o inválidos")
    tabla["goles"] = marcadores.sum(axis=1).astype(int)
    return tabla


def resumen_sedes(tabla, sedes, ronda):
    vista = tabla if ronda == "Todas" else tabla[tabla.ronda.eq(ronda)]
    resumen = vista.groupby("estadio", as_index=False).agg(partidos=("index_partido", "size"), goles=("goles", "sum"))
    return resumen.merge(sedes, on="estadio", how="left", validate="one_to_one")



def graficos(df):
    meses, clasif, paises, historia, texto, tabla = estadisticas(df)
    ancho = paises.div(paises.sum(axis=1), axis=0) * 100
    hist = px.bar(historia, x="Mundial", y="Mínimo (%)", text_auto=".1f",
                  error_y=(historia["Máximo (%)"] - historia["Mínimo (%)"]),
                  error_y_minus=np.zeros(len(historia)), hover_data=["Convocados", "Cinco ligas", "Máximo (%)"],
                  labels={"Mínimo (%)": "Convocados de las cinco ligas (%)"}, title="Cinco grandes ligas: 2018, 2022 y 2026")
    hist.update_xaxes(type="category")
    comp = tabla.loc[clasif.index, ["convocados", "disputaron"]].rename_axis("Liga").reset_index()
    barras = px.bar(comp, x="Liga", y=["convocados", "disputaron"], barmode="group", text_auto=True,
                    labels={"value": "Jugadores", "variable": "Participación"}, title="Convocatoria y participación por liga")
    edad = px.bar(x=meses.index, y=meses.values, text_auto=True,
                  labels={"x": "Mes de nacimiento", "y": "Jugadores con fecha confirmada"},
                  title=f"Nacimientos por mes · {int(meses.sum())} de {len(df)} convocados con fecha")
    if not meses.sum():
        edad.add_annotation(x=.5, y=.55, xref="paper", yref="paper", text="Sin fechas confirmadas", showarrow=False)
    distrib = px.bar(ancho, orientation="h", labels={"value": "Convocados (%)", "seleccion": "Selección", "liga": "Liga"},
                     height=max(450, 21 * len(paises)), title="Distribución de los convocados de cada selección")
    return [edad, barras, distrib, hist], texto


def mapa(tabla):
    visibles = tabla.dropna(subset=["latitud", "longitud"])
    opciones = dict(lat="latitud", lon="longitud", size="partidos", color="goles", hover_name="estadio",
                    hover_data=["partidos", "goles"], size_max=34, color_continuous_scale="Viridis",
                    center={"lat": 36, "lon": -100}, zoom=2.2, height=580, title="Estadios del Mundial 2026")
    if hasattr(px, "scatter_map"):
        return px.scatter_map(visibles, map_style="carto-positron", **opciones)
    return px.scatter_mapbox(visibles, mapbox_style="carto-positron", **opciones)


def exportar_cruces(df, jugadores_api):
    """Se distinguen los jugadores recuperados por API y lo que confirma el Excel del torneo."""
    j = df.dropna(subset=["id"])[["id", "fila_excel", "disputo", "liga", "aparicion_wc_api"]].copy()
    a = jugadores_api.merge(j, on="id", how="left", validate="many_to_one")
    a.to_csv(OUT / "jugadores_ligas_api.csv", index=False)
    resumen = []
    for liga in GRANDES:
        sub = a[a.liga_consulta == liga]
        apar = sub[sub.evidencia == "aparición en liga"]
        rec = df[df.liga == liga]
    
        #El recuento final utiliza únicamente el club que cada jugador tenía en el excell.
        confirmado = sub[sub.fila_excel.notna() & sub.liga.eq(liga)]
        hist = apar[apar.fila_excel.notna() & apar.liga.eq(liga)]
        resumen.append((liga, sub.id.nunique() if len(sub) else None, apar.id.nunique() if len(apar) else None,
                        len(rec), int(rec.disputo.sum()), confirmado.id.nunique() if len(sub) else None,
                        confirmado.loc[confirmado.disputo.eq(True), "id"].nunique() if len(sub) else None,
                        hist.loc[hist.disputo.eq(True), "id"].nunique() if len(apar) else None,
                        hist.loc[hist.aparicion_wc_api.eq(True), "id"].nunique()
                        if len(apar) and df.aparicion_wc_api.notna().any() else None))
    cruce = pd.DataFrame(resumen, columns=["liga", "IDs extraídos (plantillas o partidos)", "IDs con aparición 2025/26 observada",
                             "convocados del club en el Excel", "disputaron el Mundial (Excel)",
                             "convocados enlazados por ID", "enlazados por ID que disputaron el Mundial según el Excel",
                             "jugaron la liga por API y el Mundial según Excel",
                             "jugaron la liga y el Mundial observados en la API"])
    cruce.to_csv(OUT / "cruce_api.csv", index=False)
    enlaces = cruce["enlazados por ID que disputaron el Mundial según el Excel"]
    return (f"El cruce directo por ID con las plantillas de clubes de la API confirma {int(enlaces.sum())} "
            "jugadores que disputaron el Mundial según el Excel. Los totales por liga usan el club de cada convocado "
            "en el momento del torneo.") if enlaces.notna().all() else "La API ofreció un cruce parcial por ID."


def preparar(token, jugadores_xlsx, partidos_xlsx, completar=True):
    OUT.mkdir(exist_ok=True)
    #Si se interrumpe una actualización, el panel no mezcla salidas antiguas y nuevas.
    marca = OUT / "analisis_completo.json"
    marca.unlink(missing_ok=True)
    grupo = cargar_jugadores(jugadores_xlsx)
    partidos = cargar_partidos(partidos_xlsx)
    print(f"Excel: {len(grupo)} convocados, {grupo.seleccion.nunique()} selecciones y {len(partidos)} partidos.", flush=True)
    df, liga_api, fuentes, avisos = analizar(token, grupo, completar)
    resumen_cruce = exportar_cruces(df, liga_api)
    df.to_csv(OUT / "convocados.csv", index=False)
    pendientes = df[df.fecha.isna() | df.liga.eq("Sin determinar") | df.disputo.isna()]
    pendientes.to_csv(OUT / "pendientes.csv", index=False)
    fuentes.to_csv(OUT / "cobertura_api.csv", index=False)
    figs, texto = graficos(df)
    texto[1] += " " + resumen_cruce
    for i, fig in enumerate(figs, 1):
        fig.write_html(OUT / f"grafico_{i}.html", include_plotlyjs="directory")
    t = estadisticas(df)
    t[2].to_csv(OUT / "distribucion_selecciones.csv")
    t[3].to_csv(OUT / "comparacion_mundiales.csv", index=False)
    print("Consultando las sedes de OpenStreetMap…", flush=True)
    sedes = extraer_sedes(partidos)
    sedes.to_excel(OUT / "estadios.xlsx", index=False)
    #Guardamos exactamente los partidos que se prepararon, también si se usó --partidos.
    partidos[["index_partido", "estadio", "ronda", "goles"]].to_csv(OUT / "partidos_mapa.csv", index=False)
    avisos.append(f"Sedes localizadas: {sedes.latitud.notna().sum()}/{len(sedes)}.")
    avisos.extend(f"{f.estadio}: {f.estado}" for f in sedes[sedes.latitud.isna()].itertuples())
    (OUT / "conclusiones.txt").write_text("\n\n".join(texto + avisos), encoding="utf-8")
    marca.write_text(json.dumps({"jugadores": jugadores_xlsx.name, "partidos": partidos_xlsx.name,
             "pendientes": len(pendientes), "avisos": avisos, "resumen_cruce": resumen_cruce},
             ensure_ascii=False, indent=2), encoding="utf-8")
    print(*texto, *avisos, sep="\n")
    print(f"Resultados: {OUT}. Casos que requieren revisión: {len(pendientes)} (pendientes.csv).")


def panel():
    import streamlit as st
    st.set_page_config(page_title="Mundial 2026", layout="wide")
    st.title("Mundial 2026 · Jugadores, ligas y estadios")
    marca = OUT / "analisis_completo.json"
    if not marca.is_file():
        st.info("Primero, desde la terminal: python Grupo1_Bloque4.py")
        return
    info = json.loads(marca.read_text(encoding="utf-8"))
    df = pd.read_csv(OUT / "convocados.csv", dtype={"disputo": "boolean", "id": "Int64"})
    df["fecha"] = pd.to_datetime(df.fecha, errors="coerce")
    figuras, texto = graficos(df)
    jug, lig, sed = st.tabs(["Nacimientos", "Cinco grandes ligas", "Estadios"])
    with jug:
        st.plotly_chart(figuras[0])
        st.write(texto[0])
        with st.expander("Comprobar el cruce con los jugadores del Excel"):
            st.write(f"{info['jugadores']} contiene {len(df)} convocados. Se han identificado "
                     f"{df.id.notna().sum()} en football-data.org. Quedan {df.fecha.isna().sum()} sin fecha.")
            st.dataframe(df.fuente_fecha.value_counts().rename("Convocados"))
            revisar = df.fecha.isna() | df.fuente_fecha.ne("football-data.org")
            st.dataframe(df.loc[revisar, ["fila_excel", "seleccion", "jugador", "fecha_api", "fecha_fifa", "fuente_fecha"]])
    with lig:
        st.plotly_chart(figuras[1])
        st.write(texto[1])
        if info.get("resumen_cruce"):
            st.write(info["resumen_cruce"])
        seleccion = st.selectbox("Selección", sorted(df.seleccion.unique()))
        equipo = df.loc[df.seleccion == seleccion]
        por_liga = equipo.groupby("liga").agg(convocados=("fila_excel", "size"), disputaron=("disputo", "sum"))
        st.dataframe(por_liga)
        st.plotly_chart(figuras[2])
        st.plotly_chart(figuras[3])
        st.write(texto[2])
        with st.expander("Jugadores extraídos de la API y cobertura de cada liga"):
            st.dataframe(pd.read_csv(OUT / "cruce_api.csv"))
            st.dataframe(pd.read_csv(OUT / "cobertura_api.csv"))
            st.caption("Las apariciones observadas son un mínimo con alineaciones parciales. Un hueco indica que "
                       "no hay evidencia suficiente. El club para los recuentos es el del Excel en el Mundial, "
                       "clasificado según la temporada 2025/26. Una plantilla actual solo aporta identidades.")
            st.dataframe(df.fuente_liga.value_counts().rename("Convocados"))
    with sed:
        partidos = pd.read_csv(OUT / "partidos_mapa.csv")
        sedes = pd.read_excel(OUT / "estadios.xlsx")
        ronda = st.selectbox("Ronda", ["Todas", *partidos.ronda.unique()])
        vista = resumen_sedes(partidos, sedes, ronda)
        n_partidos, n_goles = vista.partidos.sum(), vista.goles.sum()
        st.write(f"{n_partidos} {'partido' if n_partidos == 1 else 'partidos'} · "
                 f"{n_goles} {'gol' if n_goles == 1 else 'goles'}, excluidas las tandas.")
        if vista.latitud.isna().any():
            st.warning("Sedes pendientes: " + ", ".join(vista.loc[vista.latitud.isna(), "estadio"]))
        if vista.latitud.notna().any():
            st.plotly_chart(mapa(vista))
        st.caption("Tamaño: partidos. Color: goles. Coordenadas © OpenStreetMap contributors (ODbL). Fondo © CARTO y OpenStreetMap.")
        st.dataframe(vista)
    st.caption("Fuentes: football-data.org, lista oficial de convocados de la FIFA, OpenStreetMap, "
               "Excel y cifras históricas del enunciado.")

# Separamos la fase de extracción/cálculo (preparar) de la visualización (panel) para que el dashboard cargue al instante desde 
# resultados_b4/ sin volver a llamar a las APIs cada vez que cambiamos el filtro de Ronda o Selección en Streamlit.

# Además, el codigo sirve tanto para preparar los datos desde consola como para lanzar el dashboard. Para ello primero se detecta el modo comprobando
# si existe un contexto activo de Streamlit.
if __name__ == "__main__":
    try:
        from streamlit.runtime.scriptrunner import get_script_run_ctx
        en_panel = get_script_run_ctx(suppress_warning=True) is not None
    except ImportError:
        en_panel = False  # La preparación de datos también funciona sin instalar Streamlit.
    if en_panel:
        panel()
    else:
        parser = argparse.ArgumentParser(description="Bloque 4 · Mundial 2026")
        parser.add_argument("--token", help="Token de football-data.org. Si se omite, se pide con entrada oculta.")
        parser.add_argument("--jugadores", help="Excel de convocados del curso")
        parser.add_argument("--partidos", help="Excel de partidos, marcadores y rondas")
        parser.add_argument("--solo-estadios", metavar="EXCEL", help="Geolocalizar un Excel con la columna estadio, sin token")
        parser.add_argument("--solo-plantillas", action="store_true", help="Omitir las fichas individuales complementarias")
        parser.add_argument("--refrescar", action="store_true", help="Volver a consultar football-data.org, sin borrar la caché OSM")
        args = parser.parse_args()
        REFRESCAR = args.refrescar
        try:
            if args.solo_estadios:
                OUT.mkdir(exist_ok=True)
                tabla = extraer_sedes(pd.read_excel(args.solo_estadios))
                #Este modo no sobrescribe las coordenadas del dashboard de otra ejecución.
                tabla.to_excel(OUT / "consulta_estadios.xlsx", index=False)
                print(f"{tabla.latitud.notna().sum()}/{len(tabla)} sedes localizadas: {OUT / 'consulta_estadios.xlsx'}")
            else:
                jugadores = buscar_excel("jugadores", args.jugadores)
                partidos = buscar_excel("partidos", args.partidos)
                token = args.token or os.environ.get("FOOTBALL_DATA_TOKEN") or getpass("Token de football-data.org (entrada oculta): ")
                if not token.strip():
                    raise ValueError("Escribe tu token de football-data.org o define FOOTBALL_DATA_TOKEN.")
                preparar(token.strip(), jugadores, partidos, not args.solo_plantillas)
        except (ValueError, OSError, KeyError, EOFError) as exc:
            sys.exit(f"No se pudo completar la preparación: {exc}")
