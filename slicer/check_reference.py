"""Rejoue le tranchage des pièces de référence et compare au résultat attendu (slicer/reference.json).

    python slicer/check_reference.py http://127.0.0.1:8200            # contrôle (CI)
    python slicer/check_reference.py http://127.0.0.1:8200 --record   # enregistre les valeurs mesurées

Échoue si la durée ou le poids s'écarte de plus de la tolérance : une montée de version du moteur
est ainsi vue avant d'être livrée. Tant que les valeurs attendues n'ont pas été enregistrées avec le
vrai moteur, le contrôle échoue en le disant (aucune valeur n'est inventée).
"""
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = Path(__file__).with_name("reference.json")


def slice_part(url: str, part: dict) -> dict:
    model = (ROOT / part["file"]).read_bytes()
    request = urllib.request.Request(  # noqa: S310 (adresse donnée par la CI)
        f"{url.rstrip('/')}/slice", data=model, method="POST",
        headers={"X-File-Ext": part["file"].rsplit(".", 1)[1], "X-Slice-Settings": json.dumps(part["settings"])})
    started = time.monotonic()
    with urllib.request.urlopen(request, timeout=900) as response:  # noqa: S310
        result = json.loads(response.headers["X-Slice-Result"])
        response.read()                   # lit le G-code jusqu'au bout : le service n'écrit pas dans le vide
    result["wall_seconds"] = round(time.monotonic() - started, 1)
    return result


def compare(expected: dict, measured: dict, tolerance: float) -> list[str]:
    problems = []
    for key in ("seconds", "part_grams", "support_grams"):
        want, got = expected.get(key), measured[key]
        if want is None:
            problems.append(f"{key} : valeur de référence à enregistrer (mesuré {got})")
        elif abs(got - want) > max(abs(want) * tolerance, 0.5):
            problems.append(f"{key} : attendu {want}, obtenu {got} (tolérance {tolerance:.0%})")
    return problems


def main(argv: list[str]) -> int:
    url, record = argv[1], "--record" in argv
    data = json.loads(REFERENCE.read_text(encoding="utf-8"))
    failures = 0
    for part in data["parts"]:
        try:
            measured = slice_part(url, part)
        except urllib.error.HTTPError as error:      # refus du moteur : son message dit pourquoi
            print(f"{part['file']} : REFUSÉ ({error.code}) {error.read().decode('utf-8', 'replace')}")
            failures += 1
            continue
        print(f"{part['file']} : {measured}")
        if record:
            part["expected"] = {k: measured[k] for k in ("seconds", "part_grams", "support_grams", "engine")}
            continue
        problems = compare(part["expected"], measured, data["tolerance"])
        for problem in problems:
            print(f"  ÉCART {problem}")
        failures += bool(problems)
    if record and not failures:
        REFERENCE.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("Valeurs enregistrées dans slicer/reference.json : relisez-les puis versionnez-les.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
