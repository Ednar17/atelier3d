"""Contrôle des licences en intégration continue.

    python ci/check_licences.py scancode reports/scancode.json
    python ci/check_licences.py dependances reports/licences-python.json reports/licences-front.json

Échoue (code 1) si une licence à réciprocité forte est trouvée : elle obligerait à publier le
code du site sous la même licence. La liste se règle ci-dessous.
"""
import json
import re
import sys

# Licences refusées. LGPL et MPL (réciprocité limitée au fichier ou à la bibliothèque) restent admises.
FORBIDDEN = re.compile(r"\b(AGPL|GPL|SSPL|EUPL|OSL|CC-BY-NC|CC-BY-SA)\b", re.IGNORECASE)
ALLOWED_DESPITE_MATCH = re.compile(r"\bLGPL\b", re.IGNORECASE)


def forbidden(expression: str) -> bool:
    """Vrai si TOUTES les options de l'expression (séparées par OR) sont refusées."""
    options = [o for o in re.split(r"\s+OR\s+|;|/", expression or "") if o.strip()]
    return bool(options) and all(FORBIDDEN.search(ALLOWED_DESPITE_MATCH.sub("", o)) for o in options)


def check_scancode(path: str) -> list[str]:
    data = json.load(open(path, encoding="utf-8"))
    problems = []
    for entry in data.get("files", []):
        expression = entry.get("detected_license_expression_spdx") or entry.get("detected_license_expression") or ""
        if forbidden(expression):
            problems.append(f"{entry.get('path')} : {expression}")
    print(f"ScanCode : {len(data.get('files', []))} fichiers examinés.")
    return problems


def check_dependencies(python_report: str, front_report: str) -> list[str]:
    problems = []
    python_packages = json.load(open(python_report, encoding="utf-8"))
    for package in python_packages:
        if forbidden(package.get("License", "")):
            problems.append(f"Python : {package.get('Name')} {package.get('Version')} : {package.get('License')}")
    front_packages = json.load(open(front_report, encoding="utf-8"))
    for name, package in front_packages.items():
        licenses = package.get("licenses", "")
        expression = " OR ".join(licenses) if isinstance(licenses, list) else str(licenses).strip("()")
        if forbidden(expression):
            problems.append(f"Front : {name} : {expression}")
    print(f"Dépendances : {len(python_packages)} paquets Python et {len(front_packages)} paquets front examinés.")
    return problems


def main(argv: list[str]) -> int:
    if len(argv) >= 3 and argv[1] == "scancode":
        problems = check_scancode(argv[2])
    elif len(argv) >= 4 and argv[1] == "dependances":
        problems = check_dependencies(argv[2], argv[3])
    else:
        print(__doc__)
        return 2
    for problem in problems:
        print("LICENCE REFUSÉE —", problem)
    print("Aucune licence refusée." if not problems else f"{len(problems)} licence(s) refusée(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
