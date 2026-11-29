"""Agrega la voz natural a un libro interactivo (el archivo …-libro.zip).

Lectura domiciliaria: el libro (páginas, texto y audio) NO va al repositorio
público, porque tiene derechos de autor. Vive en un archivo .zip dentro de
privado/ (carpeta ignorada por git), que se carga una vez en el iPad desde la
actividad («📖 Leer el libro» → «Elegir el archivo del libro»).

Ese .zip trae libro.json y las páginas (paginas/*.jpg). Este script lee el texto
de cada página, lo graba con la voz neuronal chilena de Microsoft Edge (edge-tts,
la misma de generar-audios.py) y guarda dentro del mismo .zip:
    audio/<pagina>.mp3        la página narrada
    libro.json → "marcas"     el momento en que se dice cada palabra, para irla
                              marcando en pantalla mientras se lee

Requisitos (una sola vez):
    pip install edge-tts

Uso (desde la raíz del repositorio):
    python herramientas/narrar-libro.py privado/libros/la-cuncuna-filomena-libro.zip

Opciones:
    --voz es-CL-LorenzoNeural   otra voz (por defecto es-CL-CatalinaNeural)
    --velocidad -12%            más lento o más rápido (por defecto -10%: es para
                                una niña que está aprendiendo a leer)
    --rehacer                   vuelve a grabar todas las páginas

Es seguro correrlo muchas veces: solo graba las páginas cuyo texto cambió o que
todavía no tienen audio. Al terminar, copia el .zip al iPad (iCloud Drive) y
vuelve a elegirlo en la actividad para reemplazar el que estaba guardado.
"""
from pathlib import Path
import argparse
import asyncio
import json
import os
import re
import sys
import tempfile
import zipfile


def para_decir(texto):
    """Texto de la página tal como se lee en voz alta (sin las marcas de verso)."""
    lineas = [re.sub(r"^>\s?", "", l).strip() for l in texto.splitlines()]
    return re.sub(r"\s+", " ", " ".join(l for l in lineas if l)).strip()


def huella(t):
    h = 0x811C9DC5
    for b in t.encode("utf-8"):
        h ^= b
        h = (h * 0x01000193) & 0xFFFFFFFF
    return f"{h:08x}"


async def graba(texto, voz, velocidad):
    import edge_tts
    for intento in range(3):
        try:
            com = edge_tts.Communicate(texto, voz, rate=velocidad, boundary="WordBoundary")
            audio, marcas = bytearray(), []
            async for trozo in com.stream():
                if trozo["type"] == "audio":
                    audio.extend(trozo["data"])
                elif trozo["type"] == "WordBoundary":
                    # edge-tts mide en unidades de 100 ns → milisegundos
                    marcas.append([round(trozo["offset"] / 1e4), round(trozo["duration"] / 1e4), trozo["text"]])
            if not audio:
                raise RuntimeError("sin audio")
            return bytes(audio), marcas
        except Exception as e:  # la conexión a veces se corta: se reintenta
            if intento == 2:
                raise
            print(f"  … reintento ({e})")
            await asyncio.sleep(2 * (intento + 1))


async def principal(args):
    ruta = Path(args.libro).resolve()
    if not ruta.exists():
        sys.exit(f"No encuentro {ruta}")
    with zipfile.ZipFile(ruta) as z:
        libro = json.loads(z.read("libro.json").decode("utf-8"))
        archivos = {n: z.read(n) for n in z.namelist() if n != "libro.json"}

    paginas = libro["paginas"]
    con_texto = [p for p in paginas if para_decir(p.get("texto", ""))]
    hechas = 0
    print(f"«{libro.get('titulo', ruta.stem)}»: {len(con_texto)} páginas con texto · voz {args.voz} · velocidad {args.velocidad}")

    for k, p in enumerate(paginas):
        t = para_decir(p.get("texto", ""))
        if not t:
            p.pop("audio", None); p.pop("marcas", None); p.pop("h", None)
            continue
        nombre = "audio/" + Path(p["img"]).stem + ".mp3"
        if not args.rehacer and p.get("h") == huella(t + args.voz + args.velocidad) and nombre in archivos:
            continue
        etiqueta = f"página {p['n']}" if "n" in p else p.get("et", f"hoja {k + 1}")
        print(f"  ● {etiqueta}")
        audio, marcas = await graba(t, args.voz, args.velocidad)
        archivos[nombre] = audio
        p["audio"], p["marcas"], p["h"] = nombre, marcas, huella(t + args.voz + args.velocidad)
        hechas += 1

    libro["voz"] = args.voz
    # se escribe a un archivo temporal y se reemplaza al final: si algo falla, el original queda intacto
    fd, tmp = tempfile.mkstemp(suffix=".zip", dir=ruta.parent)
    os.close(fd)
    # ZIP_STORED: fotos y mp3 ya vienen comprimidos, y así la actividad los lee sin librerías
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:
        z.writestr("libro.json", json.dumps(libro, ensure_ascii=False, indent=1))
        for n in sorted(archivos):
            z.writestr(n, archivos[n])
    os.replace(tmp, ruta)
    mb = ruta.stat().st_size / 1e6
    print(f"\nListo: {hechas} páginas grabadas ahora · {ruta.name} pesa {mb:.1f} MB.")
    print("Copia el archivo a iCloud Drive y elígelo otra vez en la actividad (📖 Leer el libro → Para adultos).")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("libro", help="ruta del …-libro.zip")
    ap.add_argument("--voz", default="es-CL-CatalinaNeural")
    ap.add_argument("--velocidad", default="-10%")
    ap.add_argument("--rehacer", action="store_true")
    args = ap.parse_args()
    try:
        import edge_tts  # noqa: F401
    except ImportError:
        sys.exit("Falta edge-tts. Instálalo una vez con:  pip install edge-tts")
    asyncio.run(principal(args))


if __name__ == "__main__":
    main()
