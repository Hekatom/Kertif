import os

def listar_estructura(ruta_base, archivo_salida):
    with open(archivo_salida, "w", encoding="utf-8") as salida:
        for carpeta, subcarpetas, archivos in os.walk(ruta_base):
            # Escribir la ruta de la carpeta
            nivel = carpeta.replace(ruta_base, "").count(os.sep)
            indent = "    " * nivel
            salida.write(f"{indent}[DIR] {os.path.basename(carpeta) or carpeta}\n")

            # Escribir los archivos en esa carpeta
            for archivo in archivos:
                salida.write(f"{indent}    - {archivo}\n")


if __name__ == "__main__":
    ruta = os.path.dirname(os.path.abspath(__file__))
    listar_estructura(ruta, "estructura.txt")
    print("Estructura generada en 'estructura.txt'")
