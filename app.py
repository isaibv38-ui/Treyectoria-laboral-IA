from __future__ import annotations
import json
import multiprocessing as mp
from pathlib import Path
import tkinter as tk
from tkinter import ttk,filedialog,messagebox,simpledialog
from trajectory_ai.core import Record, amount, review_pairs,cross_sources
from trajectory_ai.extract import read_rusp,read_pdf,parse_date

def worker(path,source,queue):
    try:
        if source=="RUSP":
            records,issues=read_rusp(Path(path)); raw=[]
        else: records,issues,raw=read_pdf(Path(path),source)
        queue.put(("ok",records,issues,raw))
    except Exception as exc: queue.put(("error",str(exc)))

class App:
    def __init__(self,root):
        self.root=root; self.records=[]; self.raw=[]; self.issues=[]; self.proc=None
        root.title("Trayectoria laboral IA - revisión documental"); root.geometry("1100x650")
        bar=ttk.Frame(root); bar.pack(fill="x")
        for source in ("RUSP","SINAVID","IMSS"):
            ttk.Button(bar,text="Cargar "+source,command=lambda s=source:self.load(s)).pack(side="left")
        for label,fn in (("Capturar periodo PDF",self.capture),("Analizar",self.analyze),("Exportar JSON",self.export),("Cancelar carga",self.cancel)):
            ttk.Button(bar,text=label,command=fn).pack(side="left")
        self.status=tk.StringVar(value="Un expediente por sesión. No cargue personas distintas.")
        ttk.Label(root,textvariable=self.status).pack(fill="x")
        cols=("source","institution","start","end","position","payroll","salary","evidence")
        self.table=ttk.Treeview(root,columns=cols,show="headings",height=12)
        for c in cols:
            self.table.heading(c,text=c); self.table.column(c,width=130)
        self.table.pack(fill="both",expand=True)
        self.text=tk.Text(root,height=14,wrap="word"); self.text.pack(fill="both",expand=True)
        root.protocol("WM_DELETE_WINDOW",self.close)
    def load(self,source):
        if self.proc is not None: return
        p=filedialog.askopenfilename(filetypes=[("Documento","*.xlsx" if source=="RUSP" else "*.pdf")])
        if not p: return
        self.queue=mp.Queue(); self.proc=mp.Process(target=worker,args=(p,source,self.queue),daemon=True)
        self.proc.start(); self.status.set("Procesando "+source); self.root.after(150,self.poll)
    def poll(self):
        if self.proc is None:return
        import queue
        try: msg=self.queue.get_nowait()
        except queue.Empty:
            if self.proc.is_alive(): self.root.after(150,self.poll)
            else:
                self.proc.join(); self.proc=None; self.status.set("El proceso terminó sin resultado.")
            return
        self.proc.join(timeout=1)
        if self.proc.is_alive(): self.proc.terminate(); self.proc.join()
        self.proc=None
        if msg[0]=="error": messagebox.showerror("Error",msg[1]); self.status.set("Error de carga"); return
        _,records,issues,raw=msg
        self.records.extend(records); self.issues.extend(issues); self.raw.extend(raw)
        self.refresh(); self.show({"advertencias":issues,"texto_pdf":raw}); self.status.set("Carga finalizada")
    def cancel(self):
        if self.proc is not None:
            self.proc.terminate(); self.proc.join(); self.proc=None; self.status.set("Carga cancelada")
    def close(self):
        self.cancel(); self.root.destroy()
    def refresh(self):
        self.table.delete(*self.table.get_children())
        for r in sorted(self.records,key=lambda x:x.start,reverse=True):
            self.table.insert("","end",values=list(r.serialize().values()))
    def show(self,obj):
        self.text.delete("1.0","end"); self.text.insert("end",json.dumps(obj,ensure_ascii=False,indent=2))
    def capture(self):
        try:
            fields={}
            for key,prompt in (("source","Fuente SINAVID o IMSS"),("institution","Institución"),("start","Fecha inicial dd/mm/aaaa"),("end","Fecha final dd/mm/aaaa"),("position","Puesto (opcional)"),("payroll","Pagaduría (opcional)"),("salary","Sueldo (opcional)"),("evidence","Página y referencia del documento")):
                v=simpledialog.askstring("Captura verificada",prompt,parent=self.root)
                if v is None:return
                fields[key]=v
            if fields["source"].upper() not in ("SINAVID","IMSS"):raise ValueError("Fuente inválida")
            if not fields["evidence"].strip():raise ValueError("Referencia obligatoria")
            self.records.append(Record(fields["source"].upper(),fields["institution"],parse_date(fields["start"]),parse_date(fields["end"]),fields["position"],fields["payroll"],amount(fields["salary"]),fields["evidence"]))
            self.refresh()
        except ValueError as exc: messagebox.showerror("Error",str(exc))
    def analyze(self):
        self.show({"movimientos":review_pairs(self.records),"cruces":cross_sources(self.records)})
    def export(self):
        p=filedialog.asksaveasfilename(defaultextension=".json",filetypes=[("JSON","*.json")])
        if not p:return
        try:
            Path(p).write_text(json.dumps({"registros":[r.serialize() for r in self.records],"movimientos":review_pairs(self.records),"cruces":cross_sources(self.records),"advertencias":self.issues},ensure_ascii=False,indent=2),encoding="utf-8")
        except OSError as exc:messagebox.showerror("Error",str(exc))

if __name__=="__main__":
    mp.freeze_support()
    root=tk.Tk(); App(root); root.mainloop()
