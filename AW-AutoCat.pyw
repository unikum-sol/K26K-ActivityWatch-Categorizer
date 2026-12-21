# Double-click this file to open AW AutoCat without a console window.
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from autocat.gui import main  # noqa: E402

main()
