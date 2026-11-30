"""Keep existing ml.correction_* imports with source files grouped in src/."""
from pathlib import Path

__path__.append(str(Path(__file__).resolve().parent / "src"))
