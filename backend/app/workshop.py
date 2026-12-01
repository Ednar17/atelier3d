"""Réglages de l'atelier : procédés, plus la machine et les règles de prix DE DÉPART.

La machine et les règles de prix sont copiées en base au premier démarrage ; ensuite elles se
règlent depuis l'écran d'administration (/admin) et ce fichier ne sert plus que de valeur initiale.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Printer:
    bed: tuple[float, float, float] = (256, 256, 256)  # volume utile en mm
    line_width: float = 0.42      # largeur d'extrusion en mm
    walls: int = 3                # nombre de périmètres
    avg_speed: float = 55         # vitesse moyenne réelle en mm/s
    layer_overhead: float = 4     # secondes perdues par couche
    warmup: float = 300           # chauffe + calibration en secondes
    support_density: float = 0.15
    # Calage sur les impressions réelles : 1,2 si elles durent 20 % de plus que l'estimation.
    time_factor: float = 1.0
    # Écart toléré (%) entre le prix estimé et le prix ferme du tranchage avant « prix à confirmer ».
    price_tolerance: float = 15.0

    @property
    def volume(self) -> float:
        return self.bed[0] * self.bed[1] * self.bed[2]


@dataclass(frozen=True)
class Pricing:
    machine_hourly: float = 2.5       # € par heure d'impression
    setup_fee: float = 3.0            # € par référence
    support_removal_fee: float = 1.5  # € par pièce avec supports
    waste_factor: float = 1.08        # purge, jupe, rebuts
    min_unit_price: float = 5.0       # € minimum par pièce
    # (quantité minimale, remise) : la plus grande tranche atteinte s'applique
    discounts: tuple[tuple[int, float], ...] = ((5, 0.05), (10, 0.10), (25, 0.15))


@dataclass(frozen=True)
class Technology:
    id: str
    label: str
    enabled: bool
    note: str


PRINTER = Printer()
PRICING = Pricing()

# Seule la FDM est active ; passer enabled=True quand un procédé est prêt.
TECHNOLOGIES = (
    Technology("fdm", "Impression FDM", True, "Dépôt de fil fondu : pièces solides et économiques, du prototype à la petite série."),
    Technology("resin", "Impression résine", False, "Détails très fins et surfaces lisses, pour figurines, bijoux et pièces de précision."),
    Technology("laser", "Découpe laser", False, "Découpe et gravure de plaques : bois, acrylique, carton, à partir d’un tracé 2D."),
)
