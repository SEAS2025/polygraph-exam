#!/usr/bin/env python3
"""Polygraph exam software using ZYTO Hand Cradle GSR."""

from __future__ import annotations

import json
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import matplotlib

matplotlib.use("TkAgg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from analysis import analyze_session
from cradle_reader import (
    CONTACT_LABELS,
    CradleReader,
    SimulatedCradleReader,
    find_ftdi_port,
    list_serial_ports,
)
from exam_engine import (
    TEMPLATES,
    ExamEngine,
    ExamPhase,
    template_quick_screen,
)
from models import ExamSession, Question, QuestionType, QUESTION_TYPE_LABELS

# UI palette
BG = "#0f1419"
PANEL = "#1a2332"
ACCENT = "#3d8bfd"
TEXT = "#e8eef5"
MUTED = "#8b9cb3"
SUCCESS = "#3dd68c"
WARNING = "#f5a623"
DANGER = "#f5555d"


class PolygraphApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Polygraph Exam — ZYTO Hand Cradle GSR")
        self.geometry("1280x820")
        self.minsize(1024, 700)
        self.configure(bg=BG)

        self.reader = None
        self.engine = ExamEngine(on_phase_change=self._on_phase_change)
        self._tick_job = None
        self._question_rows: list[tuple[tk.Entry, ttk.Combobox]] = []

        self._style()
        self._build_ui()
        self._refresh_ports()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _style(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(".", background=BG, foreground=TEXT, fieldbackground=PANEL)
        style.configure("TFrame", background=BG)
        style.configure("Panel.TFrame", background=PANEL)
        style.configure("TLabel", background=BG, foreground=TEXT, font=("Segoe UI", 10))
        style.configure("Header.TLabel", font=("Segoe UI", 16, "bold"), foreground=TEXT, background=BG)
        style.configure("Sub.TLabel", foreground=MUTED, background=BG)
        style.configure("TButton", font=("Segoe UI", 10))
        style.configure("Accent.TButton", font=("Segoe UI", 10, "bold"))
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", padding=(14, 8), font=("Segoe UI", 10))
        style.map("TNotebook.Tab", background=[("selected", PANEL)], foreground=[("selected", TEXT)])
        style.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=TEXT, rowheight=26)
        style.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"))

    def _build_ui(self):
        header = ttk.Frame(self)
        header.pack(fill=tk.X, padx=16, pady=(12, 4))
        ttk.Label(header, text="Polygraph Examination System", style="Header.TLabel").pack(side=tk.LEFT)
        self.status_var = tk.StringVar(value="Not connected")
        ttk.Label(header, textvariable=self.status_var, style="Sub.TLabel").pack(side=tk.RIGHT)

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=12, pady=8)

        self._build_setup_tab()
        self._build_questions_tab()
        self._build_exam_tab()
        self._build_analysis_tab()

        footer = ttk.Frame(self)
        footer.pack(fill=tk.X, padx=16, pady=(0, 12))
        self.gsr_var = tk.StringVar(value="GSR: —")
        ttk.Label(footer, textvariable=self.gsr_var, style="Sub.TLabel").pack(side=tk.LEFT)
        ttk.Label(
            footer,
            text="GSR-only screening aid — not a validated polygraph instrument",
            style="Sub.TLabel",
        ).pack(side=tk.RIGHT)

    def _build_setup_tab(self):
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="1. Setup")

        left = ttk.Frame(tab, style="Panel.TFrame", padding=20)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 6), pady=8)

        ttk.Label(left, text="Subject Information", font=("Segoe UI", 12, "bold"), background=PANEL).pack(anchor=tk.W)
        form = ttk.Frame(left, style="Panel.TFrame")
        form.pack(fill=tk.X, pady=12)

        self.subject_var = tk.StringVar()
        self.case_var = tk.StringVar()
        self.examiner_var = tk.StringVar()
        self.notes_var = tk.StringVar()

        for row, (label, var) in enumerate([
            ("Subject name", self.subject_var),
            ("Case / file number", self.case_var),
            ("Examiner", self.examiner_var),
            ("Notes", self.notes_var),
        ]):
            ttk.Label(form, text=label, background=PANEL).grid(row=row, column=0, sticky=tk.W, pady=6, padx=(0, 12))
            ttk.Entry(form, textvariable=var, width=42).grid(row=row, column=1, sticky=tk.EW, pady=6)
        form.columnconfigure(1, weight=1)

        ttk.Separator(left).pack(fill=tk.X, pady=16)
        ttk.Label(left, text="Hand Cradle Connection", font=("Segoe UI", 12, "bold"), background=PANEL).pack(anchor=tk.W)

        conn = ttk.Frame(left, style="Panel.TFrame")
        conn.pack(fill=tk.X, pady=12)
        ttk.Label(conn, text="Serial port", background=PANEL).grid(row=0, column=0, sticky=tk.W, padx=(0, 12))
        self.port_var = tk.StringVar()
        self.port_combo = ttk.Combobox(conn, textvariable=self.port_var, width=18, state="readonly")
        self.port_combo.grid(row=0, column=1, sticky=tk.W)
        ttk.Button(conn, text="Refresh", command=self._refresh_ports).grid(row=0, column=2, padx=8)
        self.sim_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(conn, text="Demo mode (no hardware)", variable=self.sim_var, style="TCheckbutton").grid(
            row=1, column=1, columnspan=2, sticky=tk.W, pady=8
        )

        btns = ttk.Frame(left, style="Panel.TFrame")
        btns.pack(fill=tk.X, pady=8)
        ttk.Button(btns, text="Connect", command=self._connect).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(btns, text="Disconnect", command=self._disconnect).pack(side=tk.LEFT)

        right = ttk.Frame(tab, style="Panel.TFrame", padding=20)
        right.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(6, 0), pady=8)
        ttk.Label(right, text="Pre-Exam Checklist", font=("Segoe UI", 12, "bold"), background=PANEL).pack(anchor=tk.W)
        checklist = (
            "1. Close the official ZYTO application (only one program per COM port).\n"
            "2. Connect the Hand Cradle via USB (FTDI 0403:6001).\n"
            "3. Seat the subject comfortably; fingers on contacts 1 and 5.\n"
            "4. Explain the exam procedure and obtain consent.\n"
            "5. Configure questions on the Questions tab.\n"
            "6. Run a 30-second baseline, then start the chart collection."
        )
        ttk.Label(right, text=checklist, background=PANEL, justify=tk.LEFT, wraplength=420).pack(anchor=tk.W, pady=12)

    def _build_questions_tab(self):
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="2. Questions")

        top = ttk.Frame(tab)
        top.pack(fill=tk.X, padx=8, pady=8)
        ttk.Label(top, text="Template:").pack(side=tk.LEFT)
        self.template_var = tk.StringVar(value=list(TEMPLATES.keys())[0])
        ttk.Combobox(
            top,
            textvariable=self.template_var,
            values=list(TEMPLATES.keys()),
            state="readonly",
            width=36,
        ).pack(side=tk.LEFT, padx=8)
        ttk.Button(top, text="Load template", command=self._load_template).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Add question", command=self._add_question_row).pack(side=tk.LEFT, padx=16)
        ttk.Button(top, text="Clear all", command=self._clear_questions).pack(side=tk.LEFT)

        self.incident_var = tk.StringVar(value="the incident under investigation")
        inc = ttk.Frame(tab)
        inc.pack(fill=tk.X, padx=8)
        ttk.Label(inc, text="Incident phrase for templates:").pack(side=tk.LEFT)
        ttk.Entry(inc, textvariable=self.incident_var, width=50).pack(side=tk.LEFT, padx=8)

        canvas_frame = ttk.Frame(tab)
        canvas_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        self.q_canvas = tk.Canvas(canvas_frame, bg=PANEL, highlightthickness=0)
        scrollbar = ttk.Scrollbar(canvas_frame, orient=tk.VERTICAL, command=self.q_canvas.yview)
        self.q_inner = ttk.Frame(self.q_canvas, style="Panel.TFrame")
        self.q_inner.bind("<Configure>", lambda e: self.q_canvas.configure(scrollregion=self.q_canvas.bbox("all")))
        self.q_canvas.create_window((0, 0), window=self.q_inner, anchor=tk.NW)
        self.q_canvas.configure(yscrollcommand=scrollbar.set)
        self.q_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        hdr = ttk.Frame(self.q_inner, style="Panel.TFrame")
        hdr.pack(fill=tk.X, padx=4, pady=4)
        ttk.Label(hdr, text="#", width=3, background=PANEL).pack(side=tk.LEFT)
        ttk.Label(hdr, text="Type", width=14, background=PANEL).pack(side=tk.LEFT)
        ttk.Label(hdr, text="Question text", background=PANEL).pack(side=tk.LEFT, padx=8)

        self._load_template()

    def _build_exam_tab(self):
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="3. Exam")

        top = ttk.Frame(tab)
        top.pack(fill=tk.X, padx=8, pady=8)
        ttk.Button(top, text="Start baseline (30s)", command=self._start_baseline).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Start questions", command=self._start_questions).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Skip wait", command=self._skip_wait).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Stop exam", command=self._stop_exam).pack(side=tk.LEFT, padx=4)

        self.phase_var = tk.StringVar(value="Phase: idle")
        self.prompt_var = tk.StringVar(value="Connect the Hand Cradle and configure questions to begin.")
        ttk.Label(tab, textvariable=self.phase_var, font=("Segoe UI", 11, "bold")).pack(anchor=tk.W, padx=12)
        self.prompt_label = ttk.Label(
            tab,
            textvariable=self.prompt_var,
            font=("Segoe UI", 14),
            wraplength=1100,
            justify=tk.CENTER,
        )
        self.prompt_label.pack(fill=tk.X, padx=16, pady=12)

        self.fig = Figure(figsize=(10, 4), facecolor=PANEL)
        self.ax = self.fig.add_subplot(111)
        self._style_chart()
        self.line, = self.ax.plot([], [], color=ACCENT, linewidth=2)
        self.baseline_line = self.ax.axvline(0, color=WARNING, linestyle="--", alpha=0.8, visible=False)
        self.question_line = self.ax.axvline(0, color=DANGER, linestyle="-", alpha=0.9, visible=False)
        self.canvas = FigureCanvasTkAgg(self.fig, master=tab)
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        self.marker_legend = ttk.Label(
            tab,
            text="Chart markers:  orange dashed = question asked   |   red = response window",
            style="Sub.TLabel",
        )
        self.marker_legend.pack(pady=(0, 8))

    def _build_analysis_tab(self):
        tab = ttk.Frame(self.notebook)
        self.notebook.add(tab, text="4. Analysis")

        top = ttk.Frame(tab)
        top.pack(fill=tk.X, padx=8, pady=8)
        ttk.Button(top, text="Run analysis", command=self._run_analysis).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Export JSON", command=self._export_json).pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Export report", command=self._export_report).pack(side=tk.LEFT, padx=4)

        self.conclusion_var = tk.StringVar(value="Complete an exam to view analysis.")
        ttk.Label(tab, textvariable=self.conclusion_var, wraplength=1100, font=("Segoe UI", 11)).pack(
            anchor=tk.W, padx=12, pady=8
        )

        cols = ("type", "question", "baseline", "peak", "delta", "score", "flag")
        self.results_tree = ttk.Treeview(tab, columns=cols, show="headings", height=12)
        for c, w in zip(cols, (80, 420, 90, 90, 90, 70, 100)):
            self.results_tree.heading(c, text=c.title())
            self.results_tree.column(c, width=w, anchor=tk.W if c == "question" else tk.CENTER)
        self.results_tree.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        self.bar_fig = Figure(figsize=(10, 2.8), facecolor=PANEL)
        self.bar_ax = self.bar_fig.add_subplot(111)
        self.bar_canvas = FigureCanvasTkAgg(self.bar_fig, master=tab)
        self.bar_canvas.get_tk_widget().pack(fill=tk.X, padx=8, pady=8)

    def _style_chart(self):
        self.ax.set_facecolor("#111820")
        self.ax.tick_params(colors=MUTED)
        self.ax.set_xlabel("Time (s)", color=MUTED)
        self.ax.set_ylabel("GSR (kΩ)", color=MUTED)
        self.ax.grid(True, alpha=0.25, color=MUTED)
        for spine in self.ax.spines.values():
            spine.set_color(MUTED)

    def _refresh_ports(self):
        ports = list_serial_ports()
        self.port_combo["values"] = ports
        if ports:
            try:
                auto = find_ftdi_port()
                self.port_var.set(auto)
            except RuntimeError:
                self.port_var.set(ports[0])

    def _connect(self):
        if self.reader:
            messagebox.showinfo("Connected", "Already connected.")
            return
        try:
            if self.sim_var.get():
                self.reader = SimulatedCradleReader()
            else:
                port = self.port_var.get() or find_ftdi_port()
                self.reader = CradleReader(port)
            self.reader.start()
            self.engine._sim_reader = isinstance(self.reader, SimulatedCradleReader)
            self.engine.session.port = getattr(self.reader, "port", "SIMULATED")
            self.engine.session.simulated = isinstance(self.reader, SimulatedCradleReader)
            self.status_var.set(f"Connected: {self.engine.session.port}")
            self._start_tick()
        except Exception as exc:
            messagebox.showerror("Connection failed", str(exc))

    def _disconnect(self):
        self._stop_tick()
        if self.reader:
            self.reader.stop()
            self.reader = None
        self.status_var.set("Not connected")

    def _start_tick(self):
        self._stop_tick()
        self._tick()

    def _stop_tick(self):
        if self._tick_job:
            self.after_cancel(self._tick_job)
            self._tick_job = None

    def _tick(self):
        if self.reader:
            gsr = self.reader.primary_gsr()
            if gsr is not None:
                self.gsr_var.set(f"GSR: {gsr / 1000:.3f} kΩ  |  samples: {self.reader.sample_count}")
            if self.reader.error:
                self.status_var.set(f"Error: {self.reader.error}")
            msg = self.engine.tick(self.reader)
            if msg and self.engine.phase not in (ExamPhase.IDLE, ExamPhase.COMPLETE):
                self.phase_var.set(f"Phase: {self.engine.phase.value}")
            self._update_chart()
        self._tick_job = self.after(100, self._tick)

    def _update_chart(self):
        if not self.reader:
            return
        samples = self.reader.snapshot_since(max(0, self.reader.elapsed() - 90))
        if not samples:
            return
        xs = [t for t, _ in samples]
        ys = [v / 1000 for _, v in samples]
        self.line.set_data(xs, ys)
        self.ax.set_xlim(max(0, xs[-1] - 90), xs[-1] + 1)
        if ys:
            pad = max(0.5, (max(ys) - min(ys)) * 0.15)
            self.ax.set_ylim(min(ys) - pad, max(ys) + pad)

        q = self.engine.current_question()
        if self.engine.phase in (ExamPhase.QUESTION, ExamPhase.RESPONSE) and q:
            self.question_line.set_xdata([self.engine._question_asked_at, self.engine._question_asked_at])
            self.question_line.set_visible(True)
        else:
            self.question_line.set_visible(False)
        self.baseline_line.set_visible(self.engine.phase == ExamPhase.BASELINE)
        self.canvas.draw_idle()

    def _on_phase_change(self, phase: ExamPhase, message: str):
        self.phase_var.set(f"Phase: {phase.value}")
        self.prompt_var.set(message)
        if phase == ExamPhase.COMPLETE:
            self.notebook.select(3)
            self._run_analysis()

    def _sync_session_meta(self):
        s = self.engine.session
        s.subject_name = self.subject_var.get().strip()
        s.case_number = self.case_var.get().strip()
        s.examiner = self.examiner_var.get().strip()
        s.notes = self.notes_var.get().strip()
        s.questions = self._collect_questions()

    def _start_baseline(self):
        if not self.reader:
            messagebox.showwarning("Not connected", "Connect the Hand Cradle or enable demo mode first.")
            return
        self._sync_session_meta()
        if not self.engine.session.questions:
            messagebox.showwarning("No questions", "Add or load questions before starting.")
            return
        self.notebook.select(2)
        self.engine.start_baseline()

    def _start_questions(self):
        if not self.reader:
            messagebox.showwarning("Not connected", "Connect the Hand Cradle or enable demo mode first.")
            return
        self._sync_session_meta()
        if not self.engine.session.questions:
            messagebox.showwarning("No questions", "Add or load questions before starting.")
            return
        self.notebook.select(2)
        try:
            self.engine.start_questions()
        except ValueError as exc:
            messagebox.showerror("Cannot start", str(exc))

    def _skip_wait(self):
        self.engine.skip_wait()

    def _stop_exam(self):
        self.engine.phase = ExamPhase.IDLE
        self.phase_var.set("Phase: stopped")
        self.prompt_var.set("Exam stopped by examiner.")

    def _load_template(self):
        self._clear_questions()
        name = self.template_var.get()
        factory = TEMPLATES.get(name, template_quick_screen)
        incident = self.incident_var.get().strip() or "the incident under investigation"
        for q in factory(incident):
            self._add_question_row(q.text, q.qtype.value)

    def _clear_questions(self):
        for w in self.q_inner.winfo_children()[1:]:
            w.destroy()
        self._question_rows.clear()

    def _add_question_row(self, text: str = "", qtype: str = QuestionType.IRRELEVANT.value):
        row = ttk.Frame(self.q_inner, style="Panel.TFrame")
        row.pack(fill=tk.X, padx=4, pady=3)
        idx = len(self._question_rows) + 1
        ttk.Label(row, text=str(idx), width=3, background=PANEL).pack(side=tk.LEFT)
        type_combo = ttk.Combobox(
            row,
            values=[t.value for t in QuestionType],
            width=14,
            state="readonly",
        )
        type_combo.set(qtype or QuestionType.IRRELEVANT.value)
        type_combo.pack(side=tk.LEFT)
        entry = ttk.Entry(row, width=90)
        entry.insert(0, text)
        entry.pack(side=tk.LEFT, padx=8, fill=tk.X, expand=True)
        ttk.Button(row, text="✕", width=3, command=lambda r=row: self._remove_question_row(r)).pack(side=tk.RIGHT)
        self._question_rows.append((entry, type_combo))

    def _remove_question_row(self, row):
        for i, (entry, combo) in enumerate(self._question_rows):
            if entry.master == row:
                self._question_rows.pop(i)
                break
        row.destroy()

    def _collect_questions(self) -> list[Question]:
        questions = []
        for entry, combo in self._question_rows:
            text = entry.get().strip()
            if not text:
                continue
            try:
                qtype = QuestionType(combo.get())
            except ValueError:
                qtype = QuestionType.IRRELEVANT
            questions.append(Question(text=text, qtype=qtype))
        return questions

    def _run_analysis(self):
        session = self.engine.session
        if not session.responses:
            messagebox.showinfo("No data", "No question responses recorded yet.")
            return
        session.result = analyze_session(session)
        result = session.result

        for item in self.results_tree.get_children():
            self.results_tree.delete(item)

        for resp in session.responses:
            m = resp.metrics
            if m is None:
                continue
            flag = ""
            if resp.question.qtype == QuestionType.RELEVANT and m.response_score >= 1.35:
                flag = "ELEVATED"
            self.results_tree.insert(
                "",
                tk.END,
                values=(
                    QUESTION_TYPE_LABELS[resp.question.qtype],
                    resp.question.text[:60],
                    f"{m.baseline_ohms/1000:.2f}k",
                    f"{m.peak_ohms/1000:.2f}k",
                    f"{m.peak_delta_ohms:+.0f}Ω",
                    f"{m.response_score:.2f}",
                    flag,
                ),
            )

        self.conclusion_var.set(
            f"Overall score: {result.overall_score:.2f}  |  Confidence: {result.confidence}\n"
            f"Conclusion: {result.conclusion}"
        )
        self._draw_bar_chart(session)

    def _draw_bar_chart(self, session: ExamSession):
        self.bar_ax.clear()
        labels, deltas, colors = [], [], []
        color_map = {
            QuestionType.IRRELEVANT: MUTED,
            QuestionType.CONTROL: ACCENT,
            QuestionType.RELEVANT: DANGER,
            QuestionType.SYMPTOMATIC: WARNING,
        }
        for i, resp in enumerate(session.responses):
            if resp.metrics is None:
                continue
            labels.append(f"Q{i+1}")
            deltas.append(resp.metrics.peak_delta_ohms)
            colors.append(color_map.get(resp.question.qtype, ACCENT))
        if not deltas:
            self.bar_canvas.draw_idle()
            return
        self.bar_ax.bar(labels, deltas, color=colors)
        self.bar_ax.set_facecolor("#111820")
        self.bar_ax.set_ylabel("Peak Δ (Ω)", color=MUTED)
        self.bar_ax.tick_params(colors=MUTED)
        self.bar_ax.set_title("Peak GSR change per question", color=TEXT)
        self.bar_fig.tight_layout()
        self.bar_canvas.draw_idle()

    def _export_json(self):
        session = self.engine.session
        if not session.responses:
            messagebox.showinfo("No data", "Nothing to export.")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("JSON", "*.json")],
            initialfile=f"polygraph_{session.case_number or 'exam'}.json",
        )
        if not path:
            return
        Path(path).write_text(json.dumps(session.to_dict(), indent=2), encoding="utf-8")
        messagebox.showinfo("Exported", f"Saved to {path}")

    def _export_report(self):
        session = self.engine.session
        if not session.responses:
            messagebox.showinfo("No data", "Nothing to export.")
            return
        if session.result is None:
            session.result = analyze_session(session)
        lines = [
            "POLYGRAPH EXAMINATION REPORT (GSR)",
            "=" * 50,
            f"Subject:     {session.subject_name}",
            f"Case:        {session.case_number}",
            f"Examiner:    {session.examiner}",
            f"Started:     {session.started_at}",
            f"Completed:   {session.completed_at}",
            f"Device:      {session.port} {'(simulated)' if session.simulated else ''}",
            "",
            "DISCLAIMER: GSR-only screening software. Not a validated polygraph.",
            "",
            "RESULTS",
            "-" * 50,
        ]
        for i, resp in enumerate(session.responses, 1):
            m = resp.metrics
            if m is None:
                continue
            lines.append(f"\nQ{i} [{resp.question.qtype.value}] {resp.question.text}")
            lines.append(f"   Baseline: {m.baseline_ohms/1000:.3f} kΩ  Peak: {m.peak_ohms/1000:.3f} kΩ")
            lines.append(f"   Delta: {m.peak_delta_ohms:+.0f} Ω ({m.peak_delta_pct:+.1f}%)  Score: {m.response_score:.2f}")

        r = session.result
        lines.extend([
            "",
            "OVERALL ASSESSMENT",
            "-" * 50,
            f"Overall score: {r.overall_score:.2f}",
            f"Confidence:    {r.confidence}",
            f"Conclusion:    {r.conclusion}",
        ])
        if r.significant_responses:
            lines.append("\nElevated relevant responses:")
            for q in r.significant_responses:
                lines.append(f"  • {q}")

        path = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("Text report", "*.txt")],
            initialfile=f"polygraph_report_{session.case_number or 'exam'}.txt",
        )
        if not path:
            return
        Path(path).write_text("\n".join(lines), encoding="utf-8")
        messagebox.showinfo("Exported", f"Saved to {path}")

    def _on_close(self):
        self._disconnect()
        self.destroy()


def main():
    app = PolygraphApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
