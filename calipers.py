import math
from pathlib import Path
import tkinter as tk
from tkinter import ttk

from caliper_core import (
    PLACES,
    TOOLS,
    calculate_reading,
    converted_readings,
    corrected_reading,
    load_settings,
    save_settings,
    settings_path,
    valid_place_value,
)


def build_digit_stacks(parent, values, on_change=None):
    stacks = ttk.Frame(parent)
    stacks.pack(fill="x")
    for column, (unit, title) in enumerate((("in", "Inches"), ("mm", "Metric"))):
        group = ttk.LabelFrame(stacks, text=title, padding=5)
        group.grid(row=0, column=column, sticky="nsew", padx=(0, 5 if column == 0 else 0))
        ttk.Label(group, text="Place").grid(row=0, column=0, sticky="w")
        ttk.Label(group, text="Value").grid(row=0, column=1, sticky="e")
        warnings = []
        for row, place in enumerate(PLACES, 1):
            ttk.Label(group, text=place).grid(row=row, column=0, sticky="w", padx=(0, 8))
            entry = ttk.Spinbox(
                group, from_=0, to=9 if row > 1 else 999999999,
                width=4, textvariable=values[unit][row - 1],
            )
            entry.grid(row=row, column=1, sticky="e")
            warning = ttk.Label(group, text="", foreground="red")
            warning.grid(row=row, column=2, sticky="w")
            warnings.append(warning)
        status = ttk.Label(group, text="", foreground="red", wraplength=150)
        status.grid(row=len(PLACES) + 1, column=0, columnspan=3, sticky="w")

        def refresh(unit=unit, warnings=warnings, status=status):
            valid = [valid_place_value(variable.get(), place)
                     for place, variable in enumerate(values[unit])]
            for warning, is_valid in zip(warnings, valid):
                warning.configure(text="" if is_valid else "!")
            status.configure(text="" if all(valid) else "Partial: invalid values ignored")
            if on_change:
                on_change(unit)

        for variable in values[unit]:
            variable.trace_add("write", lambda *_args, refresh=refresh: refresh())
        stacks.columnconfigure(column, weight=1)


class MeasurementPanel(ttk.Frame):
    def __init__(self, master, tool, settings, on_change):
        super().__init__(master, padding=8)
        self.tool = tool
        self.settings = settings
        self.on_change = on_change
        self.source = tk.StringVar(value="in")
        self.values = {
            unit: [tk.StringVar(value="0") for _ in PLACES]
            for unit in ("in", "mm")
        }
        self.results = {}
        self._build()
        self.update_result()

    def _build(self):
        source_row = ttk.Frame(self)
        source_row.pack(fill="x", pady=(0, 5))
        ttk.Label(source_row, text="Reading is in:").pack(side="left")
        for unit, label in (("in", "Inches"), ("mm", "Metric")):
            ttk.Radiobutton(
                source_row, text=label, value=unit, variable=self.source,
                command=self.update_result,
            ).pack(side="left", padx=(8, 0))

        build_digit_stacks(self, self.values, lambda _unit: self.update_result())

        output = ttk.LabelFrame(self, text="Corrected measurement", padding=6)
        output.pack(fill="x", pady=(8, 0))
        for row, unit in enumerate(("in", "mm")):
            label = "Inches" if unit == "in" else "Metric"
            ttk.Label(output, text=label).grid(row=row, column=0, sticky="w")
            result = ttk.Label(output, text="0", font=("TkDefaultFont", 11, "bold"))
            result.grid(row=row, column=1, sticky="e")
            output.columnconfigure(1, weight=1)
            self.results[unit] = result
        self.partial = ttk.Label(output, text="", foreground="red")
        self.partial.grid(row=2, column=0, columnspan=2, sticky="w")

    def update_result(self):
        unit = self.source.get()
        values = [variable.get() for variable in self.values[unit]]
        reading = calculate_reading(values)
        key = "offset_in" if unit == "in" else "offset_mm"
        corrected = reading + self.settings[key]
        inches, millimeters = converted_readings(corrected, unit)
        self.results["in"].configure(text=f"{inches:.4f} in")
        self.results["mm"].configure(text=f"{millimeters:.4f} mm")
        partial = (any(not valid_place_value(value, place)
                       for place, value in enumerate(values))
                   or self.settings[key + "_partial"])
        self.partial.configure(text="Partial: invalid values ignored" if partial else "")
        self.on_change()


class SettingsPanel(ttk.Frame):
    def __init__(self, master, tool, values, on_change):
        super().__init__(master, padding=8)
        self.tool = tool
        self.values = values
        self.on_change = on_change
        self.offset_in = tk.StringVar(value=str(values["offset_in"]))
        self.offset_mm = tk.StringVar(value=str(values["offset_mm"]))
        self.scale_position = tk.StringVar(value=values["scale_position"])
        self.jaw_fit = tk.StringVar(value=values["jaw_fit"])
        self.digits = {
            unit: [tk.StringVar(value="0") for _ in PLACES]
            for unit in ("in", "mm")
        }
        self.calculated = {"in": False, "mm": False}
        self.last_reading = {"in": None, "mm": None}
        self._writing_calculation = False
        self._build()

    def _build(self):
        probe = self.tool == "Probe"
        reading_title = "Probe retracted flush reading" if probe else "Closed-jaw reading"
        offset_title = "Probe retracted flush offset" if probe else "Closed-jaw offset"
        scale_question = (
            "Probe retracted flush with base: is the scale past zero or not yet complete?"
            if probe else
            "With the jaws closed, is the scale past zero or not yet complete?"
        )
        calculator = ttk.LabelFrame(self, text=reading_title, padding=6)
        calculator.pack(fill="x")
        build_digit_stacks(calculator, self.digits, self._calculate)

        offsets = ttk.LabelFrame(self, text=offset_title, padding=6)
        offsets.pack(fill="x", pady=(8, 0))
        ttk.Label(offsets, text="Inches").grid(row=0, column=0, sticky="w")
        ttk.Entry(offsets, textvariable=self.offset_in, width=11).grid(row=0, column=1, sticky="e")
        ttk.Label(offsets, text="Metric").grid(row=1, column=0, sticky="w")
        ttk.Entry(offsets, textvariable=self.offset_mm, width=11).grid(row=1, column=1, sticky="e")
        self.offset_warnings = {}
        for row, unit in enumerate(("in", "mm")):
            warning = ttk.Label(offsets, foreground="red")
            warning.grid(row=row, column=2, sticky="w", padx=(4, 0))
            warning.configure(text="Partial" if self.values[f"offset_{unit}_partial"] else "")
            self.offset_warnings[unit] = warning
        ttk.Label(offsets, text="Offsets may be positive or negative.").grid(
            row=2, column=0, columnspan=3, sticky="w", pady=(4, 0)
        )
        offsets.columnconfigure(1, weight=1)

        scale = ttk.LabelFrame(self, text=scale_question, padding=6)
        scale.pack(fill="x", pady=(8, 0))
        for value, label in (
            ("past_zero", "Scale passes zero"),
            ("not_reached", "Scale has not reached zero"),
        ):
            ttk.Radiobutton(
                scale, text=label, value=value, variable=self.scale_position,
                command=self._update_calculations,
            ).pack(anchor="w")

        if self.tool == "Inner":
            fit = ttk.LabelFrame(self, text="When outer jaws are closed, inner jaws", padding=6)
            fit.pack(fill="x", pady=(8, 0))
            for value, label in (("overlap", "Slide past each other"), ("gap", "Have a gap")):
                ttk.Radiobutton(
                    fit, text=label, value=value, variable=self.jaw_fit,
                    command=self._update_calculations,
                ).pack(anchor="w")

        for unit, variable in (("in", self.offset_in), ("mm", self.offset_mm)):
            variable.trace_add("write", lambda *_args, unit=unit: self._update(unit))

    def _calculate(self, unit):
        values = [variable.get() for variable in self.digits[unit]]
        reading = calculate_reading(values)
        self.values[f"offset_{unit}_partial"] = any(
            not valid_place_value(value, place) for place, value in enumerate(values)
        )
        self.last_reading[unit] = reading
        self._apply_calculation(unit, reading)

    def _apply_calculation(self, unit, reading):
        offset = corrected_reading(
            0, reading, self.scale_position.get(), self.jaw_fit.get(), self.tool,
        )
        self.calculated[unit] = True
        self._writing_calculation = True
        try:
            (self.offset_in if unit == "in" else self.offset_mm).set(f"{offset:.4f}")
        finally:
            self._writing_calculation = False

    def _update_calculations(self):
        for unit in ("in", "mm"):
            if self.calculated[unit]:
                reading = self.last_reading[unit]
                if reading is None:
                    self._calculate(unit)
                else:
                    self._apply_calculation(unit, reading)
        self._update()

    def _update(self, unit=None):
        if unit is not None and not self._writing_calculation:
            self.calculated[unit] = False
        for key, variable in (("offset_in", self.offset_in), ("offset_mm", self.offset_mm)):
            try:
                number = float(variable.get())
                if math.isfinite(number):
                    self.values[key] = number
                    if key == f"offset_{unit}" and not self._writing_calculation:
                        self.values[key + "_partial"] = False
            except ValueError:
                pass
        for offset_unit, warning in self.offset_warnings.items():
            warning.configure(
                text="Partial" if self.values[f"offset_{offset_unit}_partial"] else ""
            )
        self.values["scale_position"] = self.scale_position.get()
        self.values["jaw_fit"] = self.jaw_fit.get()
        self.on_change()


class CaliperCalculator(tk.Tk):
    def __init__(self, path=None):
        super().__init__()
        self.path = Path(path) if path else settings_path()
        self.settings = load_settings(self.path)
        self.title("Vernier Calipers")
        self.resizable(False, False)
        self.attributes("-topmost", True)
        self.protocol("WM_DELETE_WINDOW", self._close)
        self._build()

    def _build(self):
        style = ttk.Style(self)
        style.configure("Primary.Toolbutton", font=("TkDefaultFont", 10), anchor="center")
        primary_bar = ttk.Frame(self)
        primary_bar.pack(fill="x")
        pages = ttk.Frame(self)
        pages.pack(fill="both", expand=True)
        self.selected_tool = tk.StringVar(value=TOOLS[0])
        self.selected_pages = {}
        self.tool_pages = {}
        self.tool_buttons = {}
        self.page_buttons = {}
        gap = round(self.winfo_fpixels("5m"))
        for column, tool in enumerate(TOOLS):
            page = ttk.Frame(pages)
            page.grid(row=0, column=0, sticky="nsew")
            self.tool_pages[tool] = page
            primary_bar.columnconfigure(column, weight=1, uniform="tools")
            button = ttk.Radiobutton(
                primary_bar, text=tool, value=tool, variable=self.selected_tool,
                style="Primary.Toolbutton", command=page.tkraise,
            )
            button.grid(row=0, column=column, sticky="ew")
            self.tool_buttons[tool] = button
            sub_bar = ttk.Frame(page)
            sub_bar.pack(fill="x", pady=(gap, 0))
            sub_bar.columnconfigure(1, weight=1)
            content = ttk.Frame(page)
            content.pack(fill="both", expand=True)
            content.columnconfigure(0, weight=1)
            content.rowconfigure(0, weight=1)
            reading = MeasurementPanel(
                content, tool, self.settings[tool], self._save,
            )
            preferences = SettingsPanel(
                content, tool, self.settings[tool], reading.update_result,
            )
            selected_page = tk.StringVar(value="Reading")
            self.selected_pages[tool] = selected_page
            self.page_buttons[tool] = {}
            for column, (label, panel) in ((0, ("Reading", reading)),
                                           (2, ("Settings", preferences))):
                panel.grid(row=0, column=0, sticky="nsew")
                button = ttk.Radiobutton(
                    sub_bar, text=label, value=label, variable=selected_page,
                    style="Toolbutton", command=panel.tkraise,
                )
                button.grid(row=0, column=column, sticky="ew")
                self.page_buttons[tool][label] = button
            reading.tkraise()
        pages.columnconfigure(0, weight=1)
        pages.rowconfigure(0, weight=1)
        self.tool_pages[TOOLS[0]].tkraise()

    def _save(self):
        try:
            save_settings(self.path, self.settings)
        except OSError:
            pass

    def _close(self):
        self._save()
        self.destroy()


if __name__ == "__main__":
    CaliperCalculator().mainloop()
