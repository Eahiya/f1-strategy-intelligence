from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
BACKEND_DIR = PACKAGE_DIR.parent
ARTIFACT_DIR = PACKAGE_DIR / "artifacts"
RAW_DIR = BACKEND_DIR / "data" / "raw"

OPENF1_URL = "https://api.openf1.org/v1"
JOLPICA_URL = "https://api.jolpi.ca/ergast/f1"

SEASONS = [2023, 2024, 2025, 2026]
ERAS = {2023: "2023-2025", 2024: "2023-2025", 2025: "2023-2025", 2026: "2026"}
DEFAULT_ERA = "2026"
DRY_COMPOUNDS = ("SOFT", "MEDIUM", "HARD")
