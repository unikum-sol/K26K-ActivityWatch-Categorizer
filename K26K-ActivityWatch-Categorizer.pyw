# Double-click this file to open K26K ActivityWatch Categorizer without a console window.
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from awcategorizer.gui import main  # noqa: E402

main()
