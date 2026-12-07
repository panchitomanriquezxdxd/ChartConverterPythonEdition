[app]
title = Chart Converter
package.name = chartconverter
package.domain = me.panchitomanriquez

source.dir = .
source.include_exts = py,png,jpg,kv,atlas
version = 1.0.0

requirements = python3==3.11.5,hostpython3==3.11.5,kivy==2.3.0

icon.filename = %(source.dir)s/icon.png
orientation = portrait
fullscreen = 0

# Permisos para leer charts y guardar el pack en Descargas
android.permissions = READ_EXTERNAL_STORAGE,WRITE_EXTERNAL_STORAGE,MANAGE_EXTERNAL_STORAGE

android.api = 33
android.minapi = 21
android.ndk = 25b
# APK universal: un solo APK con ambas arquitecturas
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True
# python-for-android estable (el master usa Python 3.14 y rompe el pip del venv)
p4a.branch = v2024.01.21
android.allow_backup = True

[buildozer]
log_level = 2
warn_on_root = 1
