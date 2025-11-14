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
                ruta_archivo = os.path.join(carpeta, archivo)
                salida.write(f"{indent}    - {archivo}\n")

                # Si quieres también escribir el contenido:
                try:
                    with open(ruta_archivo, "r", encoding="utf-8") as f:
                        contenido = f.read()
                        salida.write(f"{indent}        --- Contenido de {archivo} ---\n")
                        for linea in contenido.splitlines():
                            salida.write(f"{indent}        {linea}\n")
                        salida.write(f"{indent}        --- Fin del archivo ---\n\n")
                except Exception:
                    # Si no es un archivo de texto o no se puede leer
                    salida.write(f"{indent}        [No se pudo leer el contenido]\n\n")


if __name__ == "__main__":
    ruta = os.path.dirname(os.path.abspath(__file__))
    listar_estructura(ruta, "contenidos.txt")
    print("Estructura generada en 'contenidos.txt'")
