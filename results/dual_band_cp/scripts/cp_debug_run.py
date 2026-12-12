# -*- coding: utf-8 -*-
"""Debug runner for Dual_Band_CP_run.py — logs progress/errors to cp_run_log.txt.
Runs under AEDT's IronPython engine:  ansysedt.exe -ng -RunScriptAndExit cp_debug_run.py
"""
import ScriptEnv
ScriptEnv.Initialize("Ansoft.ElectronicsDesktop")

LOG = r"C:\Users\Hulede\Documents\Ansoft\cp_run_log.txt"

def log(msg):
    f = open(LOG, "a")
    f.write(msg + "\n")
    f.close()

import traceback

log("=" * 60)
log("RUNNER START (desktop init OK)")
try:
    ver = oDesktop.GetVersion()
    log("AEDT version: %s" % ver)
except Exception:
    log("could not get version:\n" + traceback.format_exc())

try:
    src = open(r"C:\Users\Hulede\Documents\Ansoft\Dual_Band_CP_run.py").read()
    exec(compile(src, "Dual_Band_CP_run.py", "exec"), globals())
    log("SCRIPT COMPLETED OK")
except Exception:
    log("SCRIPT FAILED:\n" + traceback.format_exc())
