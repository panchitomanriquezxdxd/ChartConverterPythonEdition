#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Interfaz Kivy para Android / iOS de Chart Converter.

Reutiliza el núcleo de chart_converter.py (solo librería estándar); el workflow
copia ese archivo junto a este main.py antes de compilar.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from kivy.app import App
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.checkbox import CheckBox
from kivy.uix.filechooser import FileChooserListView
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView
from kivy.uix.spinner import Spinner
from kivy.uix.textinput import TextInput
from kivy.utils import platform

import chart_converter as cc

DIR_NORMAL = "Normal: Otros -> V Slice"
DIR_INVERSE = "Inversa: V Slice -> Otros"


def _row(height=44):
    return BoxLayout(size_hint_y=None, height=dp(height), spacing=dp(8))


class ConverterApp(App):
    title = "Chart Converter"

    def build(self):
        self._ask_permissions()
        root = BoxLayout(orientation="vertical", padding=dp(10), spacing=dp(8))

        self.direction = Spinner(text=DIR_NORMAL, values=(DIR_NORMAL, DIR_INVERSE),
                                 size_hint_y=None, height=dp(48))
        self.direction.bind(text=self._on_direction)
        root.add_widget(self.direction)

        self.mode = Spinner(size_hint_y=None, height=dp(48))
        root.add_widget(self.mode)
        self._fill_modes()

        root.add_widget(Label(text="Archivos (una ruta por linea):", size_hint_y=None,
                              height=dp(24), halign="left"))
        self.paths = TextInput(multiline=True, size_hint_y=0.3)
        root.add_widget(self.paths)

        row = _row(48)
        pick = Button(text="Elegir archivos...")
        pick.bind(on_release=self._open_picker)
        clear = Button(text="Limpiar")
        clear.bind(on_release=lambda *_: setattr(self.paths, "text", ""))
        row.add_widget(pick)
        row.add_widget(clear)
        root.add_widget(row)

        row = _row()
        self.camera = CheckBox(active=True, size_hint_x=None, width=dp(40))
        self.zoom = CheckBox(active=True, size_hint_x=None, width=dp(40))
        row.add_widget(self.camera)
        row.add_widget(Label(text="Camara"))
        row.add_widget(self.zoom)
        row.add_widget(Label(text="Zoom"))
        root.add_widget(row)

        go = Button(text="CONVERTIR", size_hint_y=None, height=dp(56), bold=True)
        go.bind(on_release=self.convert)
        root.add_widget(go)

        scroll = ScrollView()
        self.log_label = Label(text="Listo. Elige tus charts y pulsa CONVERTIR.",
                               size_hint_y=None, halign="left", valign="top")
        self.log_label.bind(
            width=lambda w, v: setattr(w, "text_size", (v, None)),
            texture_size=lambda w, v: setattr(w, "height", v[1]),
        )
        scroll.add_widget(self.log_label)
        root.add_widget(scroll)
        return root

    # ---------------------------------------------------------------- helpers
    def _ask_permissions(self):
        if platform != "android":
            return
        try:
            from android.permissions import Permission, request_permissions
            request_permissions([Permission.READ_EXTERNAL_STORAGE, Permission.WRITE_EXTERNAL_STORAGE])
        except Exception:
            pass

    def _labels(self):
        return cc.INVERSE_LABELS if self.direction.text == DIR_INVERSE else cc.FORWARD_LABELS

    def _fill_modes(self):
        labels = self._labels()
        self.mode.values = list(labels.values())
        self.mode.text = self.mode.values[0]

    def _on_direction(self, *_):
        self._fill_modes()

    def _mode_key(self):
        for key, label in self._labels().items():
            if label == self.mode.text:
                return key
        return next(iter(self._labels()))

    def _exts(self):
        if self.direction.text == DIR_INVERSE:
            return (".json", ".fnfc", ".zip")
        return (".fnmm",) if self._mode_key() == "funkinmaker" else (".json",)

    def log(self, msg):
        self.log_label.text += "\n" + msg

    # ---------------------------------------------------------------- selector de archivos
    def _open_picker(self, *_):
        start = "/storage/emulated/0" if platform == "android" else os.path.expanduser("~")
        if not os.path.isdir(start):
            start = self.user_data_dir
        chooser = FileChooserListView(path=start, multiselect=True)
        content = BoxLayout(orientation="vertical", spacing=dp(6))
        content.add_widget(chooser)
        ok = Button(text="Aceptar", size_hint_y=None, height=dp(48))
        content.add_widget(ok)
        popup = Popup(title="Selecciona archivos o una carpeta", content=content, size_hint=(0.95, 0.9))

        def accept(*_):
            chosen = chooser.selection or [chooser.path]
            current = [p for p in self.paths.text.splitlines() if p.strip()]
            self.paths.text = "\n".join(current + [c for c in chosen if c not in current])
            popup.dismiss()

        ok.bind(on_release=accept)
        popup.open()

    # ---------------------------------------------------------------- conversión
    def _out_dir(self, first_path):
        if platform == "android":
            return "/storage/emulated/0/Download/ChartConverter_out"
        return cc.default_out_dir(first_path)

    def convert(self, *_):
        inverse = self.direction.text == DIR_INVERSE
        mode = self._mode_key()
        paths = cc.expand_paths(self.paths.text.splitlines(), self._exts())
        if not paths:
            self.log("No hay archivos validos (se esperaban %s)." % "/".join(self._exts()))
            return
        cam, zm = self.camera.active, self.zoom.active
        try:
            if inverse:
                res = cc.run_inverse(paths, mode, cam, zm)
                name = "%s_%s_Pack" % (res["songKey"], cc.INVERSE_SUFFIX[mode])
            else:
                res = cc.run_forward(paths, mode, cam, zm)
                name = "%s_VSlice_Pack" % res["songKey"]
            out = self._out_dir(paths[0])
            try:
                created = cc.write_pack(out, name, res["files"])
            except OSError:
                out = os.path.join(self.user_data_dir, "ChartConverter_out")
                self.log("Sin permiso para escribir en Descargas; se guarda en la carpeta de la app.")
                created = cc.write_pack(out, name, res["files"])
        except (cc.ConvertError, OSError) as e:
            self.log("ERROR: %s" % e)
            return
        except Exception as e:  # no cerrar la app por un error inesperado
            self.log("ERROR inesperado: %s" % e)
            return
        for w in res["warnings"]:
            self.log("AVISO: " + w)
        self.log("Listo. Archivos creados:")
        for c in created:
            self.log("  - " + c)


if __name__ == "__main__":
    ConverterApp().run()
