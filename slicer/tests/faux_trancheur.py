"""Faux PrusaSlicer pour les tests : mêmes arguments, G-code minimal mais réaliste.

Comportement choisi par un drapeau ajouté à la commande : --echec (code d'erreur), --lent (dort),
--vide (aucun G-code écrit). La durée annoncée vaut FAUX_TRANCHEUR_SECONDES (60 par défaut) × l'échelle.
"""
import os
import sys
import time

args = sys.argv[1:]
if "--help" in args:
    print("PrusaSlicer-2.8.1+factice based on Slic3r")
    sys.exit(0)
options = dict(zip(args[:-1], args[1:], strict=True))
output, scale = options["--output"], float(options["--scale"])
if "--echec" in args:
    print("Objet hors du plateau", file=sys.stderr)
    sys.exit(1)
if "--lent" in args:
    time.sleep(5)
seconds = int(int(os.environ.get("FAUX_TRANCHEUR_SECONDES", 60)) * scale)
if "--vide" not in args:
    with open(output, "w", encoding="utf-8") as gcode:
        gcode.write("; généré par le faux trancheur\nG1 X0 Y0\n;TYPE:Perimeter\nG1 X1 Y1 E10.0\nG1 X2 Y2 E-1.0\n"
                    ";TYPE:Support material\nG1 X3 Y3 E5.0\n;TYPE:Support material interface\nG0 X4 Y4 E1.0\n"
                    f";TYPE:Solid infill\nG1 X5 E2.5 F1200\nG1 X6 Y6\n; estimated printing time (normal mode) = {seconds}s\n")
