# -*- coding: utf-8 -*-
"""READ-ONLY example: list every sheet as "number | name | viewport count".

Copy to C:\\RevitScripts\\run.py, next to revit_helpers.py, then press Run
in run_script.dyn.
"""
HELPERS = r"C:\RevitScripts\revit_helpers.py"
exec(open(HELPERS, encoding="utf-8").read())


def _main():
    sheets = [s for s in FilteredElementCollector(DOC).OfClass(ViewSheet) if not s.IsPlaceholder]
    for s in sorted(sheets, key=lambda x: x.SheetNumber):
        P(s.SheetNumber, s.Name, len(list(s.GetAllViewports())))
    P("Sheets:", len(sheets))


step("list sheets", _main)   # errors are logged instead of stopping Dynamo
OUT = flush_log()
