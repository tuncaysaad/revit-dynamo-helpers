# -*- coding: utf-8 -*-
# SPDX-License-Identifier: MIT
"""Helpers for Revit automation from a Dynamo CPython3 (pythonnet) node.

Load with exec() from your own script (see examples/). Nothing in the model
changes on load; only the functions you call modify it.
All helper lengths are METRES unless noted (Revit internal unit = decimal feet).
"""
import clr, math, traceback, uuid, re, os
clr.AddReference('RevitServices')
from RevitServices.Persistence import DocumentManager
clr.AddReference('RevitAPI')
from Autodesk.Revit.DB import *
from System.Collections.Generic import List

DOC = DocumentManager.Instance.CurrentDBDocument
FT = 1 / 0.3048
LOG = []; ERRS = []
LOGFILE = None          # set to a path to get the log written by flush_log()
NS = "C" + uuid.uuid4().hex[:10]   # unique namespace: pythonnet classes can't be redefined


def P(*a):
    LOG.append(" | ".join([str(x) for x in a]))


def flush_log():
    if LOGFILE:
        with open(LOGFILE, "w", encoding="utf-8") as f:
            f.write("\n".join(LOG + ["ERRS:"] + ERRS))
    return "\n".join(LOG[-200:])


# ---------- versioned save (never overwrites: file_v3.rvt -> file_v4.rvt) ----------
def SAVEV(doc=None, pattern=r"^(.*_v)(\d+)\.rvt$"):
    doc = doc or DOC
    m = re.search(pattern, doc.PathName)
    if not m:
        raise Exception("SAVEV: file name has no _vN suffix: " + doc.PathName)
    new = "%s%d.rvt" % (m.group(1), int(m.group(2)) + 1)
    so = SaveAsOptions(); so.OverwriteExistingFile = False
    doc.SaveAs(new, so); P("SAVED", new)
    return new


# ---------- transactions ----------
# NOTE: TX() dismisses Revit warnings and auto-resolves resolvable errors (logged in ERRS).
try:
    class _FP(IFailuresPreprocessor):
        __namespace__ = NS + "fp"
        def PreprocessFailures(self, fa):
            res = False
            for f in fa.GetFailureMessages():
                if f.GetSeverity() == FailureSeverity.Warning:
                    fa.DeleteWarning(f)
                else:
                    try:
                        if f.HasResolutions():
                            fa.ResolveFailure(f); ERRS.append(str(f.GetDescriptionText())); res = True
                    except Exception:
                        pass
            return FailureProcessingResult.ProceedWithCommit if res else FailureProcessingResult.Continue
    FPRE = _FP()
except Exception:
    FPRE = None; P("FP fail", traceback.format_exc())

CUR = [None]


def TX(doc, name):
    tr = Transaction(doc, name)
    if FPRE is not None:
        o = tr.GetFailureHandlingOptions(); o.SetFailuresPreprocessor(FPRE); tr.SetFailureHandlingOptions(o)
    tr.Start(); CUR[0] = tr
    return tr


def step(name, fn):
    """Run fn; on error log + roll back ONLY the current transaction (earlier commits stay!)."""
    try:
        r = fn(); P("OK", name); return r
    except Exception:
        P("ERR", name, traceback.format_exc()[-1500:])
        tr = CUR[0]
        if tr is not None and tr.GetStatus() == TransactionStatus.Started:
            tr.RollBack(); P("rolled back", name)
        return None


def nm(e):
    for bip in (BuiltInParameter.SYMBOL_NAME_PARAM, BuiltInParameter.ALL_MODEL_TYPE_NAME, BuiltInParameter.VIEW_NAME):
        try:
            p = e.get_Parameter(bip)
            if p and p.AsString():
                return p.AsString()
        except Exception:
            pass
    try:
        return Element.Name.GetValue(e)
    except Exception:
        return "?"


def by_name(cls, name, doc=None):
    return [x for x in FilteredElementCollector(doc or DOC).OfClass(cls) if nm(x) == name]


def change_type(doc, eid, tid):
    """pythonnet-safe type change (instance.ChangeTypeId fails)."""
    Element.ChangeTypeId(doc, List[ElementId]([eid]), tid)


# ---------- coordinates ----------
def shared_to_internal(doc=None):
    """Transform SHARED (survey E/N/Z, feet) -> INTERNAL. (GetTotalTransform maps shared->internal.)"""
    return (doc or DOC).ActiveProjectLocation.GetTotalTransform()


def IP(x, y, z=None, doc=None):
    """Survey metres -> internal XYZ."""
    T = shared_to_internal(doc)
    return T.OfPoint(XYZ(x * FT, y * FT, (z or 0.0) * FT))


def sheet_to_model(view, vp, p_sheet):
    m2p = view.GetModelToProjectionTransforms()[0].GetModelToProjectionTransform()
    return m2p.Inverse.OfPoint(vp.GetProjectionToSheetTransform().Inverse.OfPoint(p_sheet))


# ---------- view helpers ----------
HIDE_CATS = ("OST_Grids", "OST_Levels", "OST_Topography", "OST_Toposolid", "OST_Planting", "OST_Entourage",
             "OST_StairsPaths", "OST_StairsCutMarks", "OST_SectionBox", "OST_Viewers", "OST_RvtLinks")


def hide_rest(doc, v, keep_ids, extra_cats=()):
    """Hide everything in view v except keep_ids (ints) and own annotations."""
    keep = set(keep_ids)
    tr = TX(doc, "hide " + v.Name)
    for bn in HIDE_CATS + tuple(extra_cats):
        try: v.SetCategoryHidden(ElementId(getattr(BuiltInCategory, bn)), True)
        except Exception: pass
    hid = []
    for e in FilteredElementCollector(doc, v.Id).WhereElementIsNotElementType():
        try:
            if e.Id.Value in keep or e.Category is None: continue
            if e.Category.CategoryType == CategoryType.Annotation and e.OwnerViewId == v.Id: continue
            if e.CanBeHidden(v): hid.append(e.Id)
        except Exception:
            pass
    if hid: v.HideElements(List[ElementId](hid))
    tr.Commit(); P("hidden in", v.Name, len(hid))


def railing_ids(rail):
    """Railing + its TopRail + HandRails (separate elements!)."""
    s = {rail.Id.Value}
    try:
        if rail.TopRail != ElementId.InvalidElementId: s.add(rail.TopRail.Value)
    except Exception: pass
    try:
        for h in rail.GetHandRails(): s.add(h.Value)
    except Exception: pass
    return s


def halftone(doc, v, ids):
    o = OverrideGraphicSettings(); o.SetHalftone(True)
    for i in ids: v.SetElementOverrides(ElementId(i), o)


# ---------- annotation ----------
def DL(doc, v, p, q, style=None):
    dc = doc.Create.NewDetailCurve(v, Line.CreateBound(p, q))
    if style is not None: dc.LineStyle = style
    return dc


def TXT(doc, v, p, s, typ, ha="L", va="M"):
    o = TextNoteOptions(typ.Id)
    o.HorizontalAlignment = {"L": HorizontalTextAlignment.Left, "C": HorizontalTextAlignment.Center, "R": HorizontalTextAlignment.Right}[ha]
    o.VerticalAlignment = {"T": VerticalTextAlignment.Top, "M": VerticalTextAlignment.Middle, "B": VerticalTextAlignment.Bottom}[va]
    return TextNote.Create(doc, v.Id, p, s, o)


def LBL(doc, v, text_pt, txt, end_pt, typ, al="L"):
    """Text with straight leader (leaders must never overlap - choose text_pt accordingly)."""
    tn = TXT(doc, v, text_pt, txt, typ, al, "M")
    ld = tn.AddLeader(TextNoteLeaderTypes.TNLT_STRAIGHT_L if al == "L" else TextNoteLeaderTypes.TNLT_STRAIGHT_R)
    ld.End = end_pt
    return tn


def DIM(doc, v, pts, off, dim_type=None, inv_style=None):
    """Dimension chain through pts (XYZ) using invisible helper detail lines; off = XYZ offset of dim line."""
    cs = [DL(doc, v, pts[i], pts[i + 1], inv_style) for i in range(len(pts) - 1)]
    ra = ReferenceArray(); ra.Append(cs[0].GeometryCurve.GetEndPointReference(0))
    for c in cs: ra.Append(c.GeometryCurve.GetEndPointReference(1))
    dm = doc.Create.NewDimension(v, Line.CreateBound(pts[0].Add(off), pts[-1].Add(off)), ra)
    if dim_type is not None: dm.DimensionType = dim_type
    return dm


def CIRC(doc, v, c, r_m, style=None):
    rd, up = v.RightDirection, v.UpDirection
    for a0, a1 in ((0, math.pi), (math.pi, 2 * math.pi)):
        dc = doc.Create.NewDetailCurve(v, Arc.Create(c, r_m * FT, a0, a1, rd, up))
        if style is not None: dc.LineStyle = style


def DOT(doc, v, c, r_m, fill_type):
    """Black filled dot (break-point marker on unfolded elevations)."""
    rd, up = v.RightDirection, v.UpDirection
    cl = CurveLoop()
    cl.Append(Arc.Create(c, r_m * FT, 0, math.pi, rd, up)); cl.Append(Arc.Create(c, r_m * FT, math.pi, 2 * math.pi, rd, up))
    return FilledRegion.Create(doc, fill_type.Id, v.Id, List[CurveLoop]([cl]))


def ZIGZAG(doc, v, a, b, amp_m=None, style=None):
    """Break line a->b as detail lines (use when M_Break Line instances don't render)."""
    amp = (amp_m or 0.0025 * v.Scale) * FT
    d = b.Subtract(a); L = d.GetLength(); u = d.Normalize(); n = v.ViewDirection.CrossProduct(u)
    m = a.Add(u.Multiply(L / 2))
    p1 = m.Subtract(u.Multiply(amp)); p2 = m.Add(u.Multiply(-amp / 3)).Add(n.Multiply(amp * 1.5))
    p3 = m.Add(u.Multiply(amp / 3)).Subtract(n.Multiply(amp * 1.5)); p4 = m.Add(u.Multiply(amp))
    for p, q in ((a, p1), (p1, p2), (p2, p3), (p3, p4), (p4, b)):
        DL(doc, v, p, q, style)


# ---------- text types ----------
def text_type_color(doc, base_type, new_name, rgb_int):
    """Duplicate a TextNoteType with a colour (Revit colour integer, 255 = red)."""
    ex = [x for x in FilteredElementCollector(doc).OfClass(TextNoteType) if nm(x) == new_name]
    if ex: return ex[0]
    x = base_type.Duplicate(new_name); x.get_Parameter(BuiltInParameter.LINE_COLOR).Set(rgb_int)
    return x


# ---------- spot elevations ----------
def spot_type_abs(doc, base_name, new_name, ref_name):
    """Duplicate spot type and copy Elevation Base/Origin from a survey-based type (absolute levels)."""
    ex = by_name(SpotDimensionType, new_name, doc)
    if ex: return ex[0]
    b = by_name(SpotDimensionType, base_name, doc); ref = by_name(SpotDimensionType, ref_name, doc)
    if not b: return None
    d = b[0].Duplicate(new_name)
    for p in d.Parameters:
        dn = p.Definition.Name
        if ("Base" in dn or "Origin" in dn) and ref and not p.IsReadOnly:
            rp = ref[0].LookupParameter(dn)
            try:
                if rp is None: continue
                if p.StorageType == StorageType.Integer: p.Set(rp.AsInteger())
                elif p.StorageType == StorageType.ElementId: p.Set(rp.AsElementId())
            except Exception:
                P("spot param fail", dn)
    return d


SPOT_LINES = []   # (model curve id, view id)


def RS2(doc, v, p, typ, inv_style=None, bend=None):
    """Spot elevation on an invisible 0.3 m model line at point p (works where elements give no refs:
    railings, hidden floors, sloped stones). Call HIDEML(doc, v) afterwards."""
    sp = SketchPlane.Create(doc, Plane.CreateByNormalAndOrigin(v.ViewDirection, p))
    a = p.Subtract(v.RightDirection.Multiply(0.15 * FT)); b = p.Add(v.RightDirection.Multiply(0.15 * FT))
    mc = doc.Create.NewModelCurve(Line.CreateBound(a, b), sp)
    if inv_style is not None:
        try: mc.LineStyle = inv_style
        except Exception: pass
    ow = OverrideGraphicSettings(); w = Color(255, 255, 255)
    ow.SetProjectionLineColor(w); ow.SetCutLineColor(w); v.SetElementOverrides(mc.Id, ow)
    doc.Regenerate()
    if bend is None:
        spe = doc.Create.NewSpotElevation(v, mc.GeometryCurve.Reference, p, p, p, p, False)
    else:
        spe = doc.Create.NewSpotElevation(v, mc.GeometryCurve.Reference, p, bend, bend, p, True)
    if typ is not None: spe.DimensionType = typ
    SPOT_LINES.append((mc.Id, v.Id))
    return spe


def HIDEML(doc, v):
    """Hide RS2 helper lines of view v in every other view."""
    mids = [m for (m, vid) in SPOT_LINES if vid == v.Id]
    skip = (ViewType.DrawingSheet, ViewType.Schedule, ViewType.Legend, ViewType.DraftingView,
            ViewType.ProjectBrowser, ViewType.SystemBrowser, ViewType.Internal)
    for vw in FilteredElementCollector(doc).OfClass(View):
        try:
            if vw.IsTemplate or vw.Id == v.Id or vw.ViewType in skip: continue
            hh = [m for m in mids if doc.GetElement(m).CanBeHidden(vw)]
            if hh: vw.HideElements(List[ElementId](hh))
        except Exception:
            pass


# ---------- export ----------
def export_pdf(doc, sheet_ids, folder, name):
    o = PDFExportOptions(); o.Combine = True; o.FileName = name
    doc.Export(folder, List[ElementId]([ElementId(i) if isinstance(i, int) else i for i in sheet_ids]), o)
