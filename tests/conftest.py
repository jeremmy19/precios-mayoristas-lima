"""Permite que las pruebas importen el código de src/ y dashboard/."""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path += [str(RAIZ / "src"), str(RAIZ / "dashboard")]