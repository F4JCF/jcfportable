[app]
title = JCF Portable
package.name = jcfportable
package.domain = io.github.f4jcf
source.dir = .
source.include_exts = py,png,json,csv,txt,html
source.exclude_dirs = bin,.buildozer,jcfportable/ui,jcfportable/assets/manuel
source.exclude_patterns = jcfportable.keystore,buildozer.spec
version.filename = %(source.dir)s/jcfportable/__init__.py
version.regex = VERSION = "(.*)"
requirements = python3,kivy,requests==2.32.3,urllib3==2.2.3,idna==3.10,charset-normalizer==3.3.2,certifi==2024.8.30,pyjnius,android,sqlite3,openssl
icon.filename = %(source.dir)s/icon.png
presplash.filename = %(source.dir)s/icon.png
android.presplash_color = #05132a
orientation = portrait, landscape
fullscreen = 0
android.permissions = INTERNET, ACCESS_NETWORK_STATE, WRITE_EXTERNAL_STORAGE
android.api = 34
android.minapi = 24
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True
android.allow_backup = True
android.release_artifact = apk

[buildozer]
log_level = 2
warn_on_root = 0
