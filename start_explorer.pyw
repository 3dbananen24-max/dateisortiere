# Startet den Dateisortierer-Explorer (wird vom Installer als Verknüpfung genutzt)
import os
import runpy
import sys

APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app")
sys.path.insert(0, APP)
sys.argv[0] = os.path.join(APP, "explorer.py")
runpy.run_path(sys.argv[0], run_name="__main__")
