import pandas as pd
from pathlib import Path
from pathlib import Path
import pandas as pd

carpeta = Path("datasetsWC26")
datasets = {}
for ruta in sorted(carpeta.glob("*.csv")):
    print(f"\nARCHIVO: {ruta.name}")

    df = pd.read_csv(ruta, sep=None, engine="python")
    datasets[ruta.stem] = df

    print(df.head())
    df.info()
    print(f"dimension ={df.ndim}")

    print("\nNULOS POR COLUMNA:")
    print(df.isna().sum())

    print("\nFILAS DUPLICADAS:", df.duplicated().sum())



