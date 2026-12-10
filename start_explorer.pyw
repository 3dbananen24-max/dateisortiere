# Startet den Dateisortierer (Verknüpfung im Startmenü; Name bleibt für alte Updates gleich)
import os
import runpy
import sys

APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app")
sys.path.insert(0, APP)
sys.argv[0] = os.path.join(APP, "sortierer.py")
runpy.run_path(sys.argv[0], run_name="__main__")
