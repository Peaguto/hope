[app]
# marca da Hope (a bolinha do pop-up)
icon.filename = %(source.dir)s/marca/icone.png
icon.adaptive_foreground.filename = %(source.dir)s/marca/icone_frente.png
icon.adaptive_background.filename = %(source.dir)s/marca/icone_fundo.png
presplash.filename = %(source.dir)s/marca/abertura.png
android.presplash_color = #14161F
title = Hope
package.name = hope
package.domain = br.pessoal
source.dir = .
source.include_exts = py,png,ttf,txt,json
source.exclude_dirs = __pycache__,bin,.buildozer,java,libs,res,marca
version = 1.1.1
requirements = python3,kivy==2.3.1,filetype,pyjnius,android,certifi
orientation = portrait
fullscreen = 0

# serviço Python acordado pelo leitor de notificações (anota o gasto na hora)
services = Captura:servico_captura.py,Cerebro:servico_cerebro.py

# INTERNET: IA da NVIDIA e Picovoice · RECORD_AUDIO: voz e "Ei Hope" · SET_ALARM: despertador/timer
# QUERY_ALL_PACKAGES: achar apps pelo nome · SYSTEM_ALERT_WINDOW: abrir a Hope por cima de outros apps
# FOREGROUND_SERVICE(_MICROPHONE): "Ei Hope" ouvindo com o app fechado
android.permissions = INTERNET,ACCESS_NETWORK_STATE,RECORD_AUDIO,com.android.alarm.permission.SET_ALARM,QUERY_ALL_PACKAGES,POST_NOTIFICATIONS,FOREGROUND_SERVICE,FOREGROUND_SERVICE_MICROPHONE,SYSTEM_ALERT_WINDOW,WAKE_LOCK,REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,WRITE_EXTERNAL_STORAGE,VIBRATE,RECEIVE_BOOT_COMPLETED,USE_EXACT_ALARM,READ_CONTACTS,ACCESS_FINE_LOCATION,ACCESS_COARSE_LOCATION,ACCESS_BACKGROUND_LOCATION

# código nativo (leitor de notificações, Ei Hope, assistente padrão)
android.add_src = java
# serviço de acessibilidade (res/xml/hope_olhos.xml) e o texto dele
android.add_resources = res
android.gradle_dependencies = ai.picovoice:porcupine-android:4.0.2,com.alphacephei:vosk-android:0.3.75,org.jetbrains.kotlin:kotlin-stdlib:1.9.24,org.apache.commons:commons-compress:1.27.1,com.google.mediapipe:tasks-genai:0.10.21
# voz neural no celular (sherpa-onnx). O AAR é baixado no build (ver .github/workflows/apk.yml)
android.add_aars = libs/sherpa-onnx.aar
# o modelo de Gradle do p4a não procura AARs na pasta libs sem isto
android.add_gradle_repositories = flatDir { dirs 'libs' }
android.manifest.intent_filters = manifesto_extra.xml
# uma única tela: o "Ei Hope" traz a Hope existente para frente em vez de abrir outra
android.manifest.launch_mode = singleTask

android.api = 33
android.minapi = 24
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True
android.allow_backup = False
p4a.branch = v2024.01.21
android.ndk = 25b
android.release_artifact = apk
android.debug_artifact = apk

[buildozer]
log_level = 2
warn_on_root = 0
