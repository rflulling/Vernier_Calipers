import tempfile
import unittest
from pathlib import Path

try:
    import tkinter as tk
    from tkinter import ttk
    from calipers import CaliperCalculator, MeasurementPanel, SettingsPanel
except ImportError:
    tk = None


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


@unittest.skipIf(tk is None, "Tkinter is not installed")
class CalculatorGuiTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "settings.json"
        try:
            self.app = CaliperCalculator(self.path)
        except tk.TclError as error:
            self.skipTest(f"Tk display unavailable: {error}")
        self.addCleanup(lambda: self.app.destroy())
        widgets = list(descendants(self.app))
        self.readings = {
            widget.tool: widget for widget in widgets
            if isinstance(widget, MeasurementPanel)
        }
        self.settings = {
            widget.tool: widget for widget in widgets
            if isinstance(widget, SettingsPanel)
        }

    def select(self, panel, value):
        button = next(
            widget for widget in descendants(panel)
            if isinstance(widget, ttk.Radiobutton) and widget.cget("value") == value
        )
        button.invoke()

    def result(self, tool):
        panel = self.readings[tool]
        return tuple(panel.results[unit].cget("text") for unit in ("in", "mm"))

    def test_readings_and_calibration_refresh_for_each_mode(self):
        self.assertEqual(set(self.readings), {"Inner", "Outer", "Probe"})
        for tool in ("Inner", "Outer", "Probe"):
            with self.subTest(tool=tool):
                reading = self.readings[tool]
                settings = self.settings[tool]
                self.app.tool_buttons[tool].invoke()
                self.app.page_buttons[tool]["Reading"].invoke()
                entry = next(
                    widget for widget in descendants(reading)
                    if isinstance(widget, ttk.Spinbox)
                    and widget.cget("textvariable") == str(reading.values["in"][0])
                )
                self.app.update()
                entry.focus_force()
                entry.delete(0, "end")
                entry.insert(0, "1")
                entry.event_generate("<KeyRelease>")
                self.app.update()
                self.assertEqual(self.result(tool), ("1.0000 in", "25.4000 mm"))
                settings.offset_in.set("0.1")
                self.assertEqual(self.result(tool), ("1.1000 in", "27.9400 mm"))

                reading.values["mm"][0].set("25")
                reading.values["mm"][1].set("4")
                settings.offset_mm.set("0.4")
                self.select(reading, "mm")
                self.assertEqual(self.result(tool), ("1.0157 in", "25.8000 mm"))
                self.select(settings, "past_zero")
                self.assertEqual(self.result(tool), ("1.0157 in", "25.8000 mm"))

        self.select(self.settings["Inner"], "overlap")
        self.assertEqual(self.result("Inner"), ("1.0157 in", "25.8000 mm"))

    def test_calculated_offsets_follow_calibration_controls_independently(self):
        for tool in ("Inner", "Outer", "Probe"):
            with self.subTest(tool=tool):
                settings = self.settings[tool]
                settings.offset_mm.set("2")
                self.app.tool_buttons[tool].invoke()
                self.app.page_buttons[tool]["Settings"].invoke()
                self.app.update()
                entry = next(
                    widget for widget in descendants(settings)
                    if isinstance(widget, ttk.Spinbox)
                    and widget.cget("textvariable") == str(settings.digits["in"][1])
                )
                entry.focus_force()
                entry.delete(0, "end")
                entry.insert(0, "1")
                entry.event_generate("<KeyRelease>")
                self.app.update()
                expected = -0.1 if tool == "Inner" else 0.1
                self.assertAlmostEqual(float(settings.offset_in.get()), expected)
                self.assertEqual(float(settings.offset_mm.get()), 2)
                self.select(settings, "past_zero")
                self.assertAlmostEqual(float(settings.offset_in.get()), -expected)
                self.assertEqual(float(settings.offset_mm.get()), 2)
                if tool == "Inner":
                    self.select(settings, "overlap")
                    self.assertAlmostEqual(float(settings.offset_in.get()), expected)
                settings.offset_in.set("-0.3")
                self.select(settings, "not_reached")
                self.assertEqual(float(settings.offset_in.get()), -0.3)
                settings.digits["mm"][0].set("4")
                self.assertEqual(float(settings.offset_in.get()), -0.3)
                self.assertEqual(float(settings.offset_mm.get()), 4)
                settings.digits["mm"][0].set("invalid")
                self.assertEqual(float(settings.offset_mm.get()), 0)
                self.assertTrue(settings.values["offset_mm_partial"])
                self.select(settings, "past_zero")
                self.assertEqual(float(settings.offset_mm.get()), 0)

    def test_visiting_calculator_does_not_replace_manual_offset(self):
        settings = self.settings["Outer"]
        self.app.tool_buttons["Outer"].invoke()
        self.app.page_buttons["Outer"]["Settings"].invoke()
        settings.offset_in.set("0.123")
        self.app.update()
        entry = next(widget for widget in descendants(settings) if isinstance(widget, ttk.Spinbox))
        entry.focus_force()
        entry.event_generate("<FocusOut>")
        entry.event_generate("<KeyRelease>", keysym="Left")
        self.app.update()
        self.assertEqual(settings.offset_in.get(), "0.123")

    def test_closed_jaw_offset_is_below_reading(self):
        for tool, panel in self.settings.items():
            with self.subTest(tool=tool):
                self.app.tool_buttons[tool].invoke()
                self.app.page_buttons[tool]["Settings"].invoke()
                self.app.update()
                sections = {
                    child.cget("text"): child
                    for child in panel.winfo_children()
                    if isinstance(child, ttk.LabelFrame)
                }
                prefix = "Probe retracted flush" if tool == "Probe" else "Closed-jaw"
                reading = sections[f"{prefix} reading"]
                offset = sections[f"{prefix} offset"]
                self.assertGreaterEqual(offset.winfo_y(), reading.winfo_y() + reading.winfo_height())
                question = next(text for text in sections if "is the scale past zero" in text)
                if tool == "Probe":
                    self.assertIn("Probe retracted flush with base", question)
                    self.assertTrue(all("jaw" not in text.lower() for text in sections))
                else:
                    self.assertIn("jaws closed", question)

    def test_tab_order_and_size(self):
        self.app.update()
        primary = list(self.app.tool_buttons.values())
        self.assertEqual([button.cget("text") for button in primary],
                         ["Inner", "Outer", "Probe"])
        self.assertLessEqual(max(button.winfo_width() for button in primary)
                             - min(button.winfo_width() for button in primary), 1)
        self.assertTrue(primary[0].instate(["selected"]))
        self.app.tool_buttons["Outer"].invoke()
        self.app.update()
        reading = self.app.page_buttons["Outer"]["Reading"]
        settings = self.app.page_buttons["Outer"]["Settings"]
        self.assertTrue(primary[1].instate(["selected"]))
        self.assertTrue(reading.instate(["selected"]))
        settings.invoke()
        self.assertTrue(settings.instate(["selected"]))
        bar = reading.master
        self.assertEqual(reading.winfo_x(), 0)
        self.assertEqual(settings.winfo_x() + settings.winfo_width(), bar.winfo_width())
        self.assertEqual(int(bar.pack_info()["pady"][0]), round(self.app.winfo_fpixels("5m")))

    def test_invalid_input_is_marked_and_partial_offset_persists(self):
        reading = self.readings["Outer"]
        settings = self.settings["Outer"]
        reading.values["in"][0].set("12")
        reading.values["in"][1].set("10")
        reading.values["in"][2].set("3")
        self.assertEqual(self.result("Outer"), ("12.0300 in", "305.5620 mm"))
        self.assertIn("Partial", reading.partial.cget("text"))
        self.assertTrue(any(isinstance(w, ttk.Label) and w.cget("text") == "!"
                            for w in descendants(reading)))
        reading.values["in"][1].set("1")
        self.assertEqual(reading.partial.cget("text"), "")
        settings.digits["in"][0].set("2")
        settings.digits["in"][1].set("12")
        settings.digits["in"][2].set("5")
        self.assertAlmostEqual(float(settings.offset_in.get()), 2.05)
        self.assertIn("Partial", reading.partial.cget("text"))
        self.assertEqual(settings.offset_warnings["in"].cget("text"), "Partial")
        self.assertTrue(settings.values["offset_in_partial"])
        self.app._close()
        self.app = CaliperCalculator(self.path)
        reading = next(w for w in descendants(self.app)
                       if isinstance(w, MeasurementPanel) and w.tool == "Outer")
        settings = next(w for w in descendants(self.app)
                        if isinstance(w, SettingsPanel) and w.tool == "Outer")
        self.assertIn("Partial", reading.partial.cget("text"))
        self.assertEqual(settings.offset_warnings["in"].cget("text"), "Partial")
        settings.offset_in.set("")
        self.assertIn("Partial", reading.partial.cget("text"))
        settings.offset_in.set("1")
        self.assertEqual(reading.partial.cget("text"), "")
        self.assertEqual(settings.offset_warnings["in"].cget("text"), "")

    def test_spinbox_limits_decimal_places_but_allows_multiple_whole_digits(self):
        reading = self.readings["Outer"]
        self.app.tool_buttons["Outer"].invoke()
        self.app.update()
        entries = {
            entry.cget("textvariable"): entry for entry in descendants(reading)
            if isinstance(entry, ttk.Spinbox)
        }
        whole = entries[str(reading.values["in"][0])]
        decimal = entries[str(reading.values["in"][1])]
        def click_arrow(entry, up):
            x = entry.winfo_width() - 5
            y = entry.winfo_height() * (1 if up else 3) // 4
            entry.event_generate("<ButtonPress-1>", x=x, y=y)
            entry.event_generate("<ButtonRelease-1>", x=x, y=y)
            self.app.update()

        reading.values["in"][0].set("9")
        click_arrow(whole, True)
        self.assertEqual(reading.values["in"][0].get(), "10")
        reading.values["in"][1].set("9")
        click_arrow(decimal, True)
        self.assertEqual(reading.values["in"][1].get(), "9")
        reading.values["in"][1].set("0")
        click_arrow(decimal, False)
        self.assertEqual(reading.values["in"][1].get(), "0")

    def test_six_offsets_persist_without_measurement_inputs(self):
        for index, tool in enumerate(("Inner", "Outer", "Probe"), 1):
            self.settings[tool].offset_in.set(str(index / 10))
            self.settings[tool].offset_mm.set(str(-index))
            self.readings[tool].values["in"][0].set("8")
        self.app._close()
        self.app = CaliperCalculator(self.path)
        widgets = list(descendants(self.app))
        settings = {w.tool: w for w in widgets if isinstance(w, SettingsPanel)}
        readings = {w.tool: w for w in widgets if isinstance(w, MeasurementPanel)}
        for index, tool in enumerate(("Inner", "Outer", "Probe"), 1):
            self.assertEqual(float(settings[tool].offset_in.get()), index / 10)
            self.assertEqual(float(settings[tool].offset_mm.get()), -index)
            self.assertEqual(readings[tool].values["in"][0].get(), "0")
