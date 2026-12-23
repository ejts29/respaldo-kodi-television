import os
import time
import xbmc
import xbmcgui
import xbmcaddon
import xbmcvfs

addon = xbmcaddon.Addon("service.kodi.mantenimiento")
monitor = xbmc.Monitor()

perfil = xbmcvfs.translatePath(addon.getAddonInfo("profile"))
os.makedirs(perfil, exist_ok=True)

estado = os.path.join(perfil, "proximo_recordatorio.txt")
configuracion = os.path.join(perfil, "configuracion_recordatorio.txt")


def guardar_proximo(timestamp):
    try:
        with open(estado, "w", encoding="utf-8") as archivo:
            archivo.write(str(int(timestamp)))
    except Exception as exc:
        xbmc.log(
            "[Mantenimiento Kodi] Error guardando recordatorio: " + str(exc),
            xbmc.LOGERROR
        )


def leer_proximo():
    try:
        with open(estado, "r", encoding="utf-8") as archivo:
            return int(archivo.read().strip())
    except Exception:
        return None


def guardar_config(valor):
    try:
        with open(configuracion, "w", encoding="utf-8") as archivo:
            archivo.write(valor)
    except Exception as exc:
        xbmc.log(
            "[Mantenimiento Kodi] Error guardando configuracion: " + str(exc),
            xbmc.LOGERROR
        )


def leer_config():
    try:
        with open(configuracion, "r", encoding="utf-8") as archivo:
            return archivo.read().strip()
    except Exception:
        return None


xbmc.log(
    "[Mantenimiento Kodi] Servicio de recordatorios iniciado.",
    xbmc.LOGINFO
)

while not monitor.abortRequested():

    try:
        activo = addon.getSettingBool("recordatorio_activo")
        intervalo = addon.getSettingInt("intervalo_dias")
        intervalo = max(1, min(30, intervalo))

        if not activo:
            for archivo in (estado, configuracion):
                if os.path.isfile(archivo):
                    os.remove(archivo)

        else:
            ahora = int(time.time())
            config_actual = "true|{}".format(intervalo)
            config_anterior = leer_config()

            if config_anterior != config_actual:
                guardar_proximo(ahora + intervalo * 86400)
                guardar_config(config_actual)

            else:
                proximo = leer_proximo()

                if proximo is None:
                    guardar_proximo(ahora + intervalo * 86400)

                elif ahora >= proximo:
                    respuesta = xbmcgui.Dialog().yesno(
                        "Mantenimiento Kodi",
                        "Es momento de revisar el mantenimiento de Kodi.\n\n"
                        "No se eliminaran datos automaticamente.",
                        nolabel="Recordarme manana",
                        yeslabel="Revisar ahora"
                    )

                    if respuesta:
                        guardar_proximo(ahora + intervalo * 86400)
                        xbmc.executebuiltin(
                            "RunScript(special://home/addons/"
                            "service.kodi.mantenimiento/default.py)"
                        )
                    else:
                        guardar_proximo(ahora + 86400)

    except Exception as exc:
        xbmc.log(
            "[Mantenimiento Kodi] Error en recordatorio: " + str(exc),
            xbmc.LOGERROR
        )

    if monitor.waitForAbort(60):
        break