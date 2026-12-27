# revit-dynamo-helpers

Python helpers for producing Revit construction drawings from a Dynamo CPython3 node: versioned saves, transactions with logging, dimensions, spot elevations, leaders, break lines and PDF export.

They come from day-to-day architectural and site-plan work, and mostly wrap Revit API calls that are awkward to use through pythonnet.

## Requirements

- Revit 2026 with its bundled Dynamo, CPython3 engine
- IronPython 2.7 is not supported

## Quick start

1. Create `C:\RevitScripts` and copy `revit_helpers.py` into it.
2. Copy `examples/list_sheets.py` there as `run.py`. This example is read-only.
3. In Revit, open a project, then open `run_script.dyn` in Dynamo and press **Run**.
4. To run something else, edit `run.py`, then close and reopen the graph and press **Run** again.

If `run.py` fails to load, the traceback is written to `run.py.err.txt`. To use another folder, change the path in the Dynamo node and in `run.py`.

## What is included

| Function | Purpose |
|---|---|
| `SAVEV` | Save as the next version (`house_v3.rvt` to `house_v4.rvt`); never overwrites |
| `TX`, `step` | Start a transaction; run a function and roll back the open transaction on error |
| `P`, `flush_log` | Logging to the Dynamo output or a file |
| `change_type` | Change an element type in a way that works through pythonnet |
| `IP`, `shared_to_internal` | Survey coordinates in metres to Revit internal coordinates |
| `sheet_to_model` | Convert a point on a sheet to model space |
| `hide_rest`, `railing_ids`, `halftone` | Isolate elements in a view |
| `DIM`, `TXT`, `LBL`, `DL`, `CIRC`, `DOT`, `ZIGZAG` | Dimensions, text, leaders and detail graphics |
| `RS2`, `HIDEML` | Spot elevations where an element gives no usable reference, such as railings |
| `spot_type_abs`, `text_type_color` | Create spot and text types |
| `export_pdf` | Combine sheets into one PDF |

## Things to know

- **Work on a copy.** Most functions modify the model, and apart from `hide_rest` they expect you to open the transaction with `TX` and commit it.
- **`TX` dismisses Revit warnings** and accepts Revit's default resolution for resolvable errors, which can delete elements. Resolved errors are listed in `ERRS`; check it after each run.
- `step` rolls back only the transaction that is still open. Earlier commits stay.
- `SAVEV` requires a file name ending in `_vN.rvt`.
- `RS2` leaves short helper model lines in the project. Call `HIDEML` to hide them in other views.

## License

MIT. See [LICENSE](LICENSE).
