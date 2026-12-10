"""Interfaz de escritorio: tres fuentes, extracción y resultado automático."""
from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from datetime import date
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ..bootstrap import build_extractor
from ..domain.models import Result
from ..infrastructure.csv_table import export_csv
from ..reconciliation.engine import consolidate
from ..reconciliation.ai_review import ReviewAssistant
from ..reconciliation.models import EVENT_HEADERS, ISSUE_HEADERS, EVIDENCE_HEADERS, Trajectory
from ..reconciliation.normalization import read_equivalences
from ..reconciliation.catalogo_institucional import CatalogoInstitucional, local_catalog_path
from ..rusp.records import RAW_HEADERS, RuspData, load_records
from ..sinavid.table import TABLE_COLUMNS, periods_to_frame
from .trajectory_isr import OUTPUT_HEADERS, rows_with_isr
from .text_format import format_rows
from ..imss.models import ImssResult
from ..imss.reader import load_imss
from ..imss.table import IMSS_HEADERS, imss_rows
from .trajectory_imss import add_imss
from ..reconciliation.current_employment import order_newest


class TableView(ttk.Frame):
    def __init__(self, parent, headers, filename, *, format_labels=False, raw_export=False):
        super().__init__(parent, padding=8)
        self.headers, self.filename = tuple(headers), filename
        self.format_labels, self.raw_export = format_labels, raw_export
        self.rows = ()
        export_label = "Exportar datos originales CSV" if raw_export else "Exportar tabla CSV"
        self.export_button = ttk.Button(self, text=export_label, command=self.save,
                                        state="disabled")
        self.export_button.grid(row=0, column=0, sticky="w", pady=(0, 8))
        self.count = tk.StringVar(master=self, value="Sin datos")
        ttk.Label(self, textvariable=self.count).grid(row=0, column=0, sticky="e")
        columns = tuple(f"c{i}" for i in range(len(headers)))
        self.table = ttk.Treeview(self, columns=columns, show="headings")
        for key, label in zip(columns, headers):
            self.table.heading(key, text=label)
            width = 270 if any(s in label.lower() for s in
                                ("puesto", "instituci", "pagadur", "detalle", "observaciones", "evidencia", "referencia")) else 140
            self.table.column(key, width=width, minwidth=70, stretch=False)
        y = ttk.Scrollbar(self, orient="vertical", command=self.table.yview)
        x = ttk.Scrollbar(self, orient="horizontal", command=self.table.xview)
        self.table.configure(yscrollcommand=y.set, xscrollcommand=x.set)
        self.table.grid(row=1, column=0, sticky="nsew")
        y.grid(row=1, column=1, sticky="ns")
        x.grid(row=2, column=0, sticky="ew")
        self.rowconfigure(1, weight=1)
        self.columnconfigure(0, weight=1)

    def set_rows(self, rows):
        original = tuple(tuple(row) for row in rows)
        visible = format_rows(self.headers, original) if self.format_labels else original
        self.rows = original if self.raw_export else visible
        self.table.delete(*self.table.get_children())
        for row in visible:
            values = tuple(v.strftime("%d/%m/%Y") if isinstance(v, date)
                           else "" if v is None else str(v) for v in row)
            self.table.insert("", "end", values=values)
        self.count.set(f"{len(self.rows)} registros")
        self.export_button.configure(state="normal" if self.rows else "disabled")

    def save(self):
        if not self.rows:
            return
        path = filedialog.asksaveasfilename(parent=self, defaultextension=".csv",
                                           initialfile=self.filename, filetypes=[("CSV", "*.csv")])
        if not path:
            return
        try:
            export_csv(Path(path), self.headers, self.rows)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Exportación", str(exc), parent=self)
        else:
            self.count.set(f"{len(self.rows)} registros | CSV exportado")


def extract_sinavid(path: Path) -> tuple[Result, tuple[tuple, ...]]:
    result = build_extractor().run(path)
    frame = periods_to_frame(result.periods, result.warnings)
    rows = tuple((inst, unit, start, end or "A LA FECHA", salary)
                 for inst, unit, start, end, salary in frame.itertuples(index=False, name=None))
    if not rows:
        raise ValueError("No se encontraron períodos SINAVID; revise el documento y OCR.")
    return result, rows


def build_trajectory(sinavid: Result | None, rusp: RuspData | None,
                     cutoff: date, imss: ImssResult | None = None) -> Trajectory:
    # El motor y sus contratos siguen intactos; IMSS se añade después.
    if sinavid is None and rusp is None:
        base = Trajectory((), (), (), (), cutoff)
    else:
        catalog = Path("config/equivalencias.json")
        equivalences = read_equivalences(catalog) if catalog.is_file() else ()
        pef = None
        pef_issue = ""
        try:
            pef_path = local_catalog_path()
            if pef_path is None:
                pef_issue = "Catálogo histórico PEF no encontrado; se conserva la homologación anterior."
            else:
                pef = CatalogoInstitucional.read(pef_path)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            pef_issue = f"Catálogo histórico PEF inválido: {exc}. Se conserva la homologación anterior."
        base = consolidate(sinavid if sinavid is not None else Result(),
                           rusp if rusp is not None else RuspData((), (), ()),
                           cutoff, equivalences=equivalences, catalog=pef,
                           reviewer=ReviewAssistant.from_environment())
        if pef_issue:
            from dataclasses import replace
            base = replace(base, issues=base.issues + (("CATALOGO_PEF_NO_DISPONIBLE",
                           None, None, "PEF", pef_issue),))
        if sinavid is None or rusp is None:
            from dataclasses import replace
            missing = "SINAVID" if sinavid is None else "RUSP"
            base = replace(base, issues=base.issues + (("FUENTE_NO_CARGADA", None, None,
                            missing, "No se cargó esta fuente; no implica ausencia de empleo."),))
    return order_newest(add_imss(base, imss))


class Desktop:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.sinavid: Result | None = None
        self.rusp: RuspData | None = None
        self.imss: ImssResult | None = None
        self.closed = False
        root.title("Trayectoria laboral IA | SINAVID, RUSP e IMSS")
        root.geometry("1160x690")
        root.minsize(760, 480)
        toolbar = ttk.Frame(root, padding=12)
        toolbar.pack(fill="x")
        self.sinavid_button = ttk.Button(toolbar, text="Cargar SINAVID", command=self.open_sinavid)
        self.sinavid_button.pack(side="left", padx=(0, 10))
        self.rusp_button = ttk.Button(toolbar, text="Cargar RUSP", command=self.open_rusp)
        self.rusp_button.pack(side="left", padx=(0, 10))
        self.imss_button = ttk.Button(toolbar, text="Cargar IMSS", command=self.open_imss)
        self.imss_button.pack(side="left")
        self.status = tk.StringVar(master=root, value="Cargue SINAVID, RUSP e IMSS de una sola persona; IMSS opcional.")
        ttk.Label(root, textvariable=self.status, padding=(12, 4)).pack(fill="x")
        self.tabs = ttk.Notebook(root)
        self.tabs.pack(fill="both", expand=True, padx=10, pady=10)
        self.sinavid_view = TableView(self.tabs, TABLE_COLUMNS, "sinavid.csv",
                                      format_labels=True, raw_export=True)
        self.rusp_view = TableView(self.tabs, RAW_HEADERS, "rusp.csv",
                                   format_labels=True, raw_export=True)
        self.tabs.add(self.sinavid_view, text="SINAVID · datos extraídos")
        self.tabs.add(self.rusp_view, text="RUSP · datos extraídos")
        self.imss_view = TableView(self.tabs, IMSS_HEADERS, "imss.csv",
                                   format_labels=True, raw_export=True)
        self.tabs.add(self.imss_view, text="IMSS · datos extraídos")

        result = ttk.Frame(self.tabs)
        self.tabs.add(result, text="Trayectoria laboral")
        self.result_tab = result
        self.output_tabs = ttk.Notebook(result)
        self.output_tabs.pack(fill="both", expand=True)
        self.outputs = []
        for label, headers, name in (
            ("Trayectoria", OUTPUT_HEADERS, "trayectoria_laboral.csv"),
            ("Eventos", EVENT_HEADERS, "eventos.csv"),
            ("Discrepancias", ISSUE_HEADERS, "discrepancias.csv"),
            ("Evidencia", EVIDENCE_HEADERS, "evidencia.csv"),
        ):
            view = TableView(self.output_tabs, headers, name, format_labels=(label == "Trayectoria"))
            self.output_tabs.add(view, text=label)
            self.outputs.append(view)
        root.protocol("WM_DELETE_WINDOW", self.close)

    def busy(self, value):
        for button in (self.sinavid_button, self.rusp_button, self.imss_button):
            button.configure(state="disabled" if value else "normal")

    def clear_output(self):
        for view in self.outputs:
            view.set_rows(())

    def open_sinavid(self):
        path = filedialog.askopenfilename(parent=self.root, title="Cargar SINAVID",
                                          filetypes=[("PDF SINAVID", "*.pdf")])
        if path:
            self.load("SINAVID", Path(path))

    def open_rusp(self):
        path = filedialog.askopenfilename(parent=self.root, title="Cargar RUSP",
                                          filetypes=[("RUSP (Excel o CSV)", "*.xlsx *.xls *.csv")])
        if path:
            self.load("RUSP", Path(path))

    def open_imss(self):
        path = filedialog.askopenfilename(parent=self.root, title="Cargar constancia IMSS",
                                          filetypes=[("PDF IMSS", "*.pdf")])
        if path:
            self.load("IMSS", Path(path))

    def load(self, source, path):
        self.clear_output()
        self.busy(True)
        self.status.set(f"Procesando {source}...")
        if source == "SINAVID":
            self.sinavid = None
            self.sinavid_view.set_rows(())
            future = self.pool.submit(extract_sinavid, path)
        elif source == "RUSP":
            self.rusp = None
            self.rusp_view.set_rows(())
            future = self.pool.submit(load_records, path)
        else:
            self.imss = None
            self.imss_view.set_rows(())
            future = self.pool.submit(load_imss, path)
        self.root.after(100, lambda: self.poll_source(source, future))

    def poll_source(self, source: str, future: Future):
        if self.closed:
            return
        if not future.done():
            self.root.after(100, lambda: self.poll_source(source, future))
            return
        try:
            value = future.result()
            if source == "SINAVID":
                self.sinavid, rows = value
                self.sinavid_view.set_rows(rows)
                self.tabs.select(self.sinavid_view)
                self.status.set(f"SINAVID: {len(rows)} períodos; {len(self.sinavid.warnings)} advertencias.")
            elif source == "RUSP":
                self.rusp = value
                self.rusp_view.set_rows(value.raw_rows)
                self.tabs.select(self.rusp_view)
                self.status.set(f"RUSP: {len(value.raw_rows)} filas; {len(value.warnings)} advertencias.")
            else:
                self.imss = value
                self.imss_view.set_rows(imss_rows(value))
                self.tabs.select(self.imss_view)
                self.status.set(f"IMSS: {len(value.periods)} registros; "
                                f"{len(value.warnings) + sum(len(p.warnings) for p in value.periods)} advertencias.")
        except Exception as exc:
            self.busy(False)
            self.status.set(f"No se pudo cargar {source}.")
            messagebox.showerror(source, str(exc), parent=self.root)
            return
        if self.imss is not None or (self.sinavid is not None and self.rusp is not None):
            cutoff = date.today()
            self.status.set("Construyendo trayectoria con las fuentes cargadas...")
            future = self.pool.submit(build_trajectory, self.sinavid, self.rusp, cutoff, self.imss)
            self.root.after(100, lambda: self.poll_result(future))
        else:
            self.busy(False)

    def poll_result(self, future: Future):
        if self.closed:
            return
        if not future.done():
            self.root.after(100, lambda: self.poll_result(future))
            return
        self.busy(False)
        try:
            value = future.result()
            for view, rows in zip(self.outputs, (rows_with_isr(value), value.events, value.issues, value.evidence)):
                view.set_rows(rows)
            self.status.set(f"{len(value.rows)} tramos | {len(value.issues)} avisos | "
                            f"Corte de cálculo: {value.cutoff:%d/%m/%Y} | identidad no verificada")
            self.tabs.select(self.result_tab)
        except Exception as exc:
            self.clear_output()
            self.status.set("No se pudo conciliar; las extracciones siguen disponibles.")
            messagebox.showerror("Trayectoria", str(exc), parent=self.root)

    def close(self):
        self.closed = True
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()


def main():
    root = tk.Tk()
    Desktop(root)
    root.mainloop()
