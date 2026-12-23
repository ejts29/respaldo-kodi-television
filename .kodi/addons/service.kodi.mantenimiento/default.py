import os
import shutil
import zipfile
import xml.etree.ElementTree as ET
import platform
import json
import time

import xbmc
import xbmcgui
import xbmcaddon
import xbmcvfs

addon = xbmcaddon.Addon()
dialog = xbmcgui.Dialog()


def format_size(size):
    try:
        value = float(size)
    except Exception:
        value = 0.0
    if value < 0:
        value = 0.0
    kb = 1024.0
    mb = 1024.0 * 1024.0
    gb = 1024.0 * 1024.0 * 1024.0
    if value < mb:
        amount = value / kb
        unit = "KB"
    elif value < gb:
        amount = value / mb
        unit = "MB"
    else:
        amount = value / gb
        unit = "GB"
    text = "{:.2f}".format(amount).rstrip("0").rstrip(".")
    if text == "":
        text = "0"
    return "{} {}".format(text, unit)


def _version_lt(v1, v2):
    """Return True if version string v1 is strictly less than v2.
    Handles Kodi-style versions like '1.2.3', '3.12.4', '0.1.120'.
    Falls back to string comparison if parsing fails.
    """
    try:
        p1 = [int(x) for x in v1.split(".")]
        p2 = [int(x) for x in v2.split(".")]
        # Compare element by element
        length = max(len(p1), len(p2))
        for i in range(length):
            a = p1[i] if i < len(p1) else 0
            b = p2[i] if i < len(p2) else 0
            if a < b:
                return True
            if a > b:
                return False
        # If all elements equal, they are the same version
        return False
    except Exception:
        # Fallback: simple string comparison
        return v1 < v2


def scan_folder(path):
    total = 0
    files = 0
    errors = 0

    if not os.path.isdir(path):
        return total, files, errors

    for root, dirs, filenames in os.walk(path, followlinks=False):
        dirs[:] = [
            d for d in dirs
            if not os.path.islink(os.path.join(root, d))
        ]

        for filename in filenames:
            filepath = os.path.join(root, filename)
            try:
                if os.path.islink(filepath):
                    continue
                total += os.path.getsize(filepath)
                files += 1
            except (OSError, PermissionError):
                errors += 1

    return total, files, errors


def run_diagnostic():
    xbmcgui.Dialog().textviewer(
        "Diagnostico de Mantenimiento Kodi",
        build_diagnostic_report()
    )


def read_manifest(path):
    try:
        root = ET.parse(path).getroot()
        addon_id = root.get("id")
        version = root.get("version")

        if not addon_id:
            return None

        dependencies = set()
        requires = root.find("requires")

        if requires is not None:
            for item in requires.findall("import"):
                dependency = item.get("addon")
                if dependency:
                    dependencies.add(dependency)

        return addon_id, version, dependencies

    except (OSError, ET.ParseError):
        return None


def run_package_diagnostic():
    addons_path = xbmcvfs.translatePath("special://home/addons")
    packages_path = os.path.join(addons_path, "packages")

    installed = {}
    dependencies = set()
    errors = 0

    try:
        for name in os.listdir(addons_path):
            folder = os.path.join(addons_path, name)

            if not os.path.isdir(folder) or os.path.islink(folder):
                continue

            manifest = os.path.join(folder, "addon.xml")

            if not os.path.isfile(manifest):
                continue

            result = read_manifest(manifest)

            if result:
                addon_id, version, imports = result
                installed[addon_id] = version
                dependencies.update(imports)
            else:
                errors += 1

    except OSError:
        dialog.ok("Mantenimiento Kodi", "No se pudo leer la carpeta de complementos.")
        return

    packages = []
    total_size = 0
    same_count = 0
    different_count = 0
    missing_count = 0

    if os.path.isdir(packages_path):
        for filename in os.listdir(packages_path):
            if not filename.lower().endswith(".zip"):
                continue

            filepath = os.path.join(packages_path, filename)

            if not os.path.isfile(filepath):
                continue

            try:
                size = os.path.getsize(filepath)
                total_size += size

                with zipfile.ZipFile(filepath, "r") as archive:
                    entries = [
                        entry for entry in archive.infolist()
                        if not entry.is_dir()
                        and entry.filename.rstrip("/").split("/")[-1] == "addon.xml"
                    ]

                    if not entries:
                        packages.append(
                            (filename, "Sin manifiesto", "-", size)
                        )
                        errors += 1
                        continue

                    entry = min(entries, key=lambda item: len(item.filename))
                    with archive.open(entry) as stream:
                        root = ET.parse(stream).getroot()

                    addon_id = root.get("id")
                    zip_version = root.get("version")

                    if not addon_id:
                        packages.append(
                            (filename, "ID no identificado", "-", size)
                        )
                        errors += 1
                        continue

                    if addon_id in installed:
                        installed_version = installed[addon_id]

                        if zip_version == installed_version:
                            status = "Misma version"
                            same_count += 1
                        else:
                            status = "Version distinta (respaldo)"
                            different_count += 1

                    elif addon_id in dependencies:
                        installed_version = "No instalada"
                        status = "Dependencia declarada"
                        missing_count += 1

                    else:
                        installed_version = "No instalada"
                        status = "No instalado; revisar"
                        missing_count += 1

                    packages.append((
                        addon_id,
                        status,
                        "{} / {}".format(zip_version, installed_version),
                        size
                    ))

            except (OSError, zipfile.BadZipFile, ET.ParseError, KeyError):
                errors += 1
                packages.append(
                    (filename, "Error de lectura", "-", 0)
                )

    report = [
        "AUDITORIA DE PAQUETES KODI",
        "",
        "RESUMEN",
        "Paquetes ZIP: {}".format(len(packages)),
        "Espacio ocupado: {}".format(format_size(total_size)),
        "Versiones coincidentes: {}".format(same_count),
        "Versiones diferentes: {}".format(different_count),
        "Complementos no instalados: {}".format(missing_count),
        "Errores de lectura: {}".format(errors),
        "",
        "DETALLE DE PAQUETES"
    ]

    for addon_id, status, versions, size in sorted(packages):
        report.append(
            "{} | {}".format(addon_id, status)
        )
        report.append(
            "Versiones: {} | {}".format(
                versions, format_size(size)
            )
        )

    report.extend([
        "",
        "CRITERIO DE SEGURIDAD",
        "Version distinta no significa que sea seguro borrar.",
        "Los paquetes se conservan como posibles respaldos.",
        "Las dependencias declaradas se identifican.",
        "No se ha eliminado ni modificado ningun archivo."
    ])

    xbmcgui.Dialog().textviewer(
        "Auditoria de Paquetes Kodi",
        "\n".join(report)
    )



def run_maintenance_preview():
    progress = xbmcgui.DialogProgress()
    progress.create(
        "Mantenimiento Kodi",
        "Preparando revision de almacenamiento..."
    )

    ubicaciones = [
        ("Paquetes ZIP", "special://home/addons/packages"),
        ("Temporales", "special://home/addons/temp"),
        ("Miniaturas", "special://userdata/Thumbnails"),
        ("Datos de complementos", "special://userdata/addon_data")
    ]

    report = [
        "ANALISIS GENERAL DE MANTENIMIENTO",
        "",
        "Modo: solo lectura",
        "No se eliminara ni modificara ningun archivo.",
        ""
    ]

    total_general = 0
    archivos_general = 0
    errores_general = 0
    cancelado = False

    try:
        for indice, (nombre, ruta_especial) in enumerate(ubicaciones):
            porcentaje = int((indice / len(ubicaciones)) * 100)

            progress.update(
                porcentaje,
                "Revisando {} ({}/{})".format(
                    nombre, indice + 1, len(ubicaciones)
                )
            )

            if progress.iscanceled():
                cancelado = True
                break

            ruta = xbmcvfs.translatePath(ruta_especial)

            try:
                espacio, archivos, errores = scan_folder(ruta)
            except Exception as exc:
                espacio, archivos, errores = 0, 0, 1
                report.extend([
                    nombre,
                    "Error: {}".format(exc),
                    ""
                ])
                errores_general += errores
                continue

            total_general += espacio
            archivos_general += archivos
            errores_general += errores

            report.extend([
                nombre.upper(),
                "Archivos: {}".format(archivos),
                "Espacio ocupado: {}".format(format_size(espacio)),
                "Errores: {}".format(errores),
                ""
            ])

        if cancelado:
            report.extend([
                "ANALISIS INTERRUMPIDO",
                "El usuario cancelo la revision.",
                ""
            ])

        report.extend([
            "RESUMEN GENERAL",
            "Archivos revisados: {}".format(archivos_general),
            "Espacio contabilizado: {}".format(
                format_size(total_general)
            ),
            "Errores: {}".format(errores_general),
            "",
            "No se han ejecutado operaciones de limpieza.",
            "Los datos internos, bases de datos y caches se conservan.",
            "Los resultados requieren clasificacion antes de cualquier limpieza."
        ])

        if not cancelado:
            progress.update(100, "Revision completada.")

    except Exception as exc:
        report.extend([
            "",
            "ERROR GENERAL",
            str(exc)
        ])

    finally:
        progress.close()

    xbmcgui.Dialog().textviewer(
        "Resultado del Mantenimiento Kodi",
        "\n".join(report)
    )

def get_memory_info():
    try:
        if os.name == "nt":
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)
                ]

            estado = MEMORYSTATUSEX()
            estado.dwLength = ctypes.sizeof(MEMORYSTATUSEX)

            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(
                ctypes.byref(estado)
            ):
                raise RuntimeError("Consulta de memoria no disponible.")

            total = int(estado.ullTotalPhys)
            disponible = int(estado.ullAvailPhys)

        else:
            memoria = {}

            with open("/proc/meminfo", "r", encoding="utf-8") as archivo_mem:
                for linea in archivo_mem:
                    partes = linea.split()
                    if len(partes) >= 2:
                        memoria[partes[0].rstrip(":")] = int(partes[1]) * 1024

            total = memoria.get("MemTotal", 0)
            disponible = memoria.get("MemAvailable", memoria.get("MemFree", 0))

        if total <= 0:
            raise RuntimeError("Memoria total no disponible.")

        disponible = min(disponible, total)
        utilizada = total - disponible
        return {
            "total": total,
            "usada": utilizada,
            "disponible": disponible,
            "porcentaje": round(utilizada * 100 / total, 1)
        }

    except Exception as exc:
        return {"error": str(exc)}


def get_storage_info():
    ruta_home = xbmcvfs.translatePath("special://home")
    info = {"ruta": ruta_home}
    try:
        uso = shutil.disk_usage(ruta_home)
        ocupado = uso.total - uso.free
        info.update({
            "total": uso.total,
            "ocupado": ocupado,
            "libre": uso.free,
            "porcentaje": round(ocupado * 100 / uso.total, 1) if uso.total else 0
        })
    except Exception as exc:
        info["error"] = str(exc)
    return info


def get_kodi_data_info():
    ruta_home = xbmcvfs.translatePath("special://home")
    try:
        tamano, archivos, errores = scan_folder(ruta_home)
        return {
            "tamano": tamano,
            "archivos": archivos,
            "errores": errores
        }
    except Exception as exc:
        return {"error": str(exc)}


def _norm_path(path):
    try:
        return os.path.normcase(os.path.normpath(os.path.abspath(path)))
    except Exception:
        return str(path).lower()


def _is_same_or_child(path, parent):
    p = _norm_path(path)
    par = _norm_path(parent)
    return p == par or p.startswith(par + os.sep)


def _is_classified_path(path, classified_paths):
    for cpath in classified_paths:
        if _is_same_or_child(path, cpath):
            return True
    return False


def scan_folder_skipping(path, skip_paths):
    total = 0
    files = 0
    errors = 0
    if not os.path.isdir(path):
        return total, files, errors
    norm_skips = [_norm_path(p) for p in (skip_paths or [])]
    try:
        with os.scandir(path) as it:
            entries = list(it)
    except OSError:
        return 0, 0, 1
    for entry in entries:
        try:
            entry_path = entry.path
            norm_entry = _norm_path(entry_path)
            if any(norm_entry == s or norm_entry.startswith(s + os.sep) for s in norm_skips):
                continue
            if entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False):
                st, sf, se = scan_folder_skipping(entry_path, skip_paths)
                total += st
                files += sf
                errors += se
            elif entry.is_file(follow_symlinks=False):
                try:
                    total += os.path.getsize(entry_path)
                    files += 1
                except OSError:
                    errors += 1
        except OSError:
            errors += 1
    return total, files, errors


def build_unclassified_section():
    home = xbmcvfs.translatePath("special://home")
    userdata = xbmcvfs.translatePath("special://userdata")

    classified = [
        ("Protegidos/DB", xbmcvfs.translatePath("special://userdata/Database")),
        ("Protegidos/addon_data", xbmcvfs.translatePath("special://userdata/addon_data")),
        ("Protegidos/profiles.xml", xbmcvfs.translatePath("special://userdata/profiles.xml")),
        ("Protegidos/sources.xml", xbmcvfs.translatePath("special://userdata/sources.xml")),
        ("Protegidos/guisettings.xml", xbmcvfs.translatePath("special://userdata/guisettings.xml")),
        ("Administrados/Thumbnails", xbmcvfs.translatePath("special://userdata/Thumbnails")),
        ("Administrados/temp Kodi", xbmcvfs.translatePath("special://temp")),
        ("Candidatos/packages", xbmcvfs.translatePath("special://home/addons/packages")),
        ("Candidatos/addons temp", xbmcvfs.translatePath("special://home/addons/temp")),
    ]
    classified_paths = [p for _, p in classified]

    report = [
        "",
        "ESPACIO NO CLASIFICADO",
        "Analisis de special://home excluyendo rutas ya clasificadas (sin recontar).",
        "Ruta base: {}".format(home),
        ""
    ]

    # Collect top-level entries of home
    top_entries = []
    try:
        with os.scandir(home) as it:
            for entry in it:
                top_entries.append(entry)
    except OSError as exc:
        report.append("- No se pudo leer special://home: {}".format(exc))
        return report, 0, 0, 1

    def rel_to_home(p):
        try:
            rp = os.path.relpath(p, home)
        except Exception:
            rp = p
        return rp.replace("\\", "/")

    groups = {
        "complementos_instalados": [],  # home/addons (excluding classified subpaths)
        "recursos_sistema": [],
        "configuracion": [],
        "otros": []
    }

    total_nc = 0
    files_nc = 0
    errors_nc = 0
    overlaps = []

    # Helper to classify a top-level home item
    def group_for_home_entry(name, full_path, is_dir):
        lname = name.lower()
        if lname == "addons" and is_dir:
            return "complementos_instalados"
        if lname in ("media", "system", "skin", "skins") and is_dir:
            return "recursos_sistema"
        if (not is_dir) and lname.endswith((".xml", ".json", ".ini", ".conf", ".properties")):
            return "configuracion"
        if lname == "userdata" and is_dir:
            return "configuracion"  # container; children will be split
        return "otros"

    # Walk home top-level; for dirs that contain classified children (addons, userdata), drill down
    def analyze_path(full_path, display_name, group_key, skip_paths):
        nonlocal total_nc, files_nc, errors_nc
        norm = _norm_path(full_path)
        # if fully classified, skip
        for cp in skip_paths:
            if _norm_path(cp) == norm:
                overlaps.append("{} -> solapa con categoria existente ({})".format(display_name, cp))
                return
        if any(_norm_path(full_path).startswith(_norm_path(cp) + os.sep) for cp in skip_paths):
            # inside a classified path
            overlaps.append("{} -> dentro de ruta clasificada".format(display_name))
            return

        # if this path contains classified children, we must scan but skip them
        size, fcount, ferr = scan_folder_skipping(full_path, skip_paths)
        if size == 0 and fcount == 0 and ferr == 0:
            # could be empty or fully classified container; still report only if not fully classified
            # check if it existed
            if not os.path.exists(full_path):
                return
            # if fully classified children made it empty, skip reporting as unclassified size
            # but detect overlap note
            pass
        # detect overlap: path contains classified children?
        contains_classified = any(_is_same_or_child(cp, full_path) and _norm_path(cp) != norm for cp in skip_paths)
        note = ""
        if contains_classified:
            note = " (contiene rutas clasificadas; se excluyeron del calculo)"
        groups[group_key].append({
            "ruta": display_name,
            "tamano": size,
            "archivos": fcount,
            "errores": ferr,
            "nota": note
        })
        total_nc += size
        files_nc += fcount
        errors_nc += ferr

    # Special handling: addons (installed addons) and userdata (mixed)
    for entry in sorted(top_entries, key=lambda e: e.name.lower()):
        name = entry.name
        full = entry.path
        try:
            is_dir = entry.is_dir(follow_symlinks=False)
            is_file = entry.is_file(follow_symlinks=False)
        except OSError:
            errors_nc += 1
            groups["otros"].append({"ruta": rel_to_home(full), "tamano": 0, "archivos": 0, "errores": 1, "nota": " (no se pudo leer)"})
            continue
        if entry.is_symlink():
            continue

        lname = name.lower()
        if is_dir and lname == "addons":
            # break down addons: installed addons vs packages/temp (classified)
            try:
                with os.scandir(full) as ait:
                    addon_entries = list(ait)
            except OSError:
                errors_nc += 1
                groups["complementos_instalados"].append({"ruta": rel_to_home(full), "tamano": 0, "archivos": 0, "errores": 1, "nota": " (no se pudo leer)"})
                continue
            for ae in sorted(addon_entries, key=lambda e: e.name.lower()):
                ap = ae.path
                ar = rel_to_home(ap)
                # skip classified
                if _is_classified_path(ap, classified_paths):
                    overlaps.append("{} -> ruta ya clasificada (excluida)".format(ar))
                    continue
                try:
                    if ae.is_symlink():
                        continue
                    if ae.is_dir(follow_symlinks=False):
                        sz, fc, er = scan_folder_skipping(ap, classified_paths)
                    elif ae.is_file(follow_symlinks=False):
                        try:
                            sz, fc, er = os.path.getsize(ap), 1, 0
                        except OSError:
                            sz, fc, er = 0, 0, 1
                    else:
                        continue
                except OSError:
                    sz, fc, er = 0, 0, 1
                note = ""
                # packages/temp are classified children; if somehow container
                groups["complementos_instalados"].append({"ruta": ar, "tamano": sz, "archivos": fc, "errores": er, "nota": note})
                total_nc += sz
                files_nc += fc
                errors_nc += er
            continue

        if is_dir and lname == "userdata":
            # drill into userdata and report non-classified children
            try:
                with os.scandir(full) as uit:
                    u_entries = list(uit)
            except OSError:
                errors_nc += 1
                groups["configuracion"].append({"ruta": rel_to_home(full), "tamano": 0, "archivos": 0, "errores": 1, "nota": " (no se pudo leer)"})
                continue
            for ue in sorted(u_entries, key=lambda e: e.name.lower()):
                up = ue.path
                ur = rel_to_home(up)
                if _is_classified_path(up, classified_paths):
                    overlaps.append("{} -> ruta ya clasificada (excluida)".format(ur))
                    continue
                try:
                    if ue.is_symlink():
                        continue
                    if ue.is_dir(follow_symlinks=False):
                        sz, fc, er = scan_folder_skipping(up, classified_paths)
                        gk = "otros"
                    elif ue.is_file(follow_symlinks=False):
                        try:
                            sz, fc, er = os.path.getsize(up), 1, 0
                        except OSError:
                            sz, fc, er = 0, 0, 1
                        unl = ue.name.lower()
                        gk = "configuracion" if unl.endswith((".xml", ".json", ".ini", ".conf", ".properties", ".db", ".strm")) else "otros"
                    else:
                        continue
                except OSError:
                    sz, fc, er = 0, 0, 1
                groups[gk].append({"ruta": ur, "tamano": sz, "archivos": fc, "errores": er, "nota": ""})
                total_nc += sz
                files_nc += fc
                errors_nc += er
            continue

        # normal top-level entry
        if is_dir:
            # determine group
            if lname in ("media", "system", "skin", "skins", "fonts", "scripts", "locale"):
                gk = "recursos_sistema"
            else:
                gk = "otros"
            sz, fc, er = scan_folder_skipping(full, classified_paths)
            contains_classified = any(_is_same_or_child(cp, full) and _norm_path(cp) != _norm_path(full) for cp in classified_paths)
            note = " (contiene rutas clasificadas; excluidas)" if contains_classified else ""
            if _is_classified_path(full, classified_paths):
                overlaps.append("{} -> ruta ya clasificada (excluida)".format(rel_to_home(full)))
                continue
            groups[gk].append({"ruta": rel_to_home(full), "tamano": sz, "archivos": fc, "errores": er, "nota": note})
            total_nc += sz
            files_nc += fc
            errors_nc += er
        elif is_file:
            try:
                sz, fc, er = os.path.getsize(full), 1, 0
            except OSError:
                sz, fc, er = 0, 0, 1
            unl = name.lower()
            gk = "configuracion" if unl.endswith((".xml", ".json", ".ini", ".conf", ".properties", ".txt", ".log")) else "otros"
            groups[gk].append({"ruta": rel_to_home(full), "tamano": sz, "archivos": fc, "errores": er, "nota": ""})
            total_nc += sz
            files_nc += fc
            errors_nc += er

    # Render
    labels = [
        ("complementos_instalados", "COMPLEMENTOS INSTALADOS (en addons, excluyendo paquetes/temp clasificados)"),
        ("recursos_sistema", "RECURSOS DEL SISTEMA / KODI"),
        ("configuracion", "CONFIGURACION Y DATOS DE USUARIO (no clasificados)"),
        ("otros", "OTROS ELEMENTOS NO CLASIFICADOS"),
    ]
    for key, title in labels:
        items = groups[key]
        report.append(title)
        if not items:
            report.append("- (sin elementos)")
        else:
            # sort by size desc
            for item in sorted(items, key=lambda x: x["tamano"], reverse=True):
                report.append("- {} | {} | {} archivos | errores: {}{}".format(
                    item["ruta"], format_size(item["tamano"]), item["archivos"], item["errores"], item["nota"]))
        report.append("")

    report.append("SOLAPAMIENTOS CON CATEGORIAS EXISTENTES (excluidos del calculo)")
    # unique overlaps
    seen = set()
    uniq = []
    for o in overlaps:
        if o not in seen:
            seen.add(o); uniq.append(o)
    if uniq:
        for o in uniq[:40]:
            report.append("- {}".format(o))
        if len(uniq) > 40:
            report.append("- ... y {} mas.".format(len(uniq) - 40))
    else:
        report.append("- No se detectaron solapamientos.")

    report.extend([
        "",
        "TOTAL ESPACIO NO CLASIFICADO (calculado sin rutas clasificadas): {}".format(format_size(total_nc)),
        "Archivos no clasificados: {}".format(files_nc),
        "Errores de lectura: {}".format(errors_nc),
        "Nota: este total no incluye rutas ya clasificadas; no se recorrieron ni sumaron de nuevo."
    ])

    return report, total_nc, files_nc, errors_nc


def get_kodi_system_info():
    info = {}
    try:
        info["version"] = xbmc.getInfoLabel("System.BuildVersion") or "No disponible"
    except Exception:
        info["version"] = "No disponible"
    try:
        info["build"] = xbmc.getInfoLabel("System.BuildDate") or ""
    except Exception:
        info["build"] = ""
    try:
        info["plataforma"] = platform.platform()
    except Exception:
        info["plataforma"] = "No disponible"
    try:
        info["sistema"] = "{} {}".format(platform.system(), platform.release()).strip()
    except Exception:
        info["sistema"] = "No disponible"
    return info


def build_general_report():
    sistema = get_kodi_system_info()
    report = [
        "INFORMACION GENERAL",
        "",
        "Consulta de solo lectura.",
        "No se modificara ningun archivo.",
        "",
        "SISTEMA / KODI",
        "Version de Kodi: {}".format(sistema.get("version", "No disponible")),
        "Plataforma: {}".format(sistema.get("plataforma", "No disponible")),
        "Sistema: {}".format(sistema.get("sistema", "No disponible")),
        "",
        "MEMORIA (GLOBAL DEL SISTEMA)"
    ]

    memoria = get_memory_info()
    if "error" in memoria:
        report.append("No se pudo consultar la memoria: {}".format(memoria["error"]))
    else:
        report.extend([
            "RAM total: {}".format(format_size(memoria["total"])),
            "RAM utilizada: {}".format(format_size(memoria["usada"])),
            "RAM disponible: {}".format(format_size(memoria["disponible"])),
            "Uso: {} %".format(memoria["porcentaje"])
        ])

    report.extend(["", "ALMACENAMIENTO (GLOBAL DEL VOLUMEN)"])
    almacenamiento = get_storage_info()
    if "error" in almacenamiento:
        report.append("No se pudo consultar el almacenamiento: {}".format(almacenamiento["error"]))
    else:
        report.extend([
            "Volumen que contiene Kodi: {}".format(almacenamiento.get("ruta", "")),
            "Capacidad total: {}".format(format_size(almacenamiento["total"])),
            "Espacio ocupado: {}".format(format_size(almacenamiento["ocupado"])),
            "Espacio libre: {}".format(format_size(almacenamiento["libre"])),
            "Uso: {} %".format(almacenamiento["porcentaje"])
        ])

    report.extend(["", "KODI (DIFERENCIADO DEL SISTEMA)"])
    datos = get_kodi_data_info()
    if "error" in datos:
        report.append("No se pudieron analizar los datos de Kodi: {}".format(datos["error"]))
    else:
        report.extend([
            "Espacio ocupado por Kodi (datos): {}".format(format_size(datos["tamano"])),
            "Archivos contabilizados: {}".format(datos["archivos"]),
            "Errores de lectura: {}".format(datos["errores"]),
            "",
            "Nota: el espacio de Kodi esta contenido dentro del volumen del sistema.",
            "No se suma por separado al total del disco.",
            "Espacio recuperable: pendiente de clasificacion tecnica (no mostrado)."
        ])

    return "\n".join(report)


def run_general_info():
    xbmcgui.Dialog().textviewer(
        "Informacion general",
        build_general_report()
    )


MANAGED_ADDON_IDS = {
    "plugin.video.alfa",
    "plugin.video.balandro",
    "plugin.video.jacktook",
    "plugin.video.elementum",
    "plugin.video.torrest",
    "script.elementum.jackett",
    "script.module.tmdbhelper",
    "plugin.video.themoviedb.helper"
}


def get_installed_addons_inventory():
    addons_path = xbmcvfs.translatePath("special://home/addons")
    installed = {}
    dependencies = set()
    errors = 0
    try:
        for name in os.listdir(addons_path):
            folder = os.path.join(addons_path, name)
            if not os.path.isdir(folder) or os.path.islink(folder):
                continue
            manifest = os.path.join(folder, "addon.xml")
            if not os.path.isfile(manifest):
                continue
            result = read_manifest(manifest)
            if result:
                addon_id, version, imports = result
                installed[addon_id] = {"version": version, "dependencies": imports}
                dependencies.update(imports)
            else:
                errors += 1
    except OSError:
        errors += 1
    return installed, dependencies, errors


def is_playback_active():
    try:
        return bool(xbmc.getCondVisibility("Player.HasMedia"))
    except Exception:
        return False


def classify_package_file(filename, filepath, installed, dependencies):
    size = 0
    try:
        size = os.path.getsize(filepath)
    except OSError:
        return {
            "name": filename,
            "size": 0,
            "category": "revision",
            "reason": "No se pudo leer el tamano del paquete. Se conserva.",
            "error": True,
            "delete_safe": False
        }

    try:
        with zipfile.ZipFile(filepath, "r") as archive:
            entries = [
                entry for entry in archive.infolist()
                if not entry.is_dir()
                and entry.filename.rstrip("/").split("/")[-1] == "addon.xml"
            ]
            if not entries:
                return {
                    "name": filename,
                    "size": size,
                    "category": "revision",
                    "reason": "ZIP sin addon.xml identificable; no se puede demostrar seguridad. Se conserva.",
                    "error": True,
                    "delete_safe": False
                }
            entry = min(entries, key=lambda item: len(item.filename))
            with archive.open(entry) as stream:
                root = ET.parse(stream).getroot()
        addon_id = root.get("id")
        zip_version = root.get("version") or ""
    except (OSError, zipfile.BadZipFile, ET.ParseError, KeyError):
        return {
            "name": filename,
            "size": size,
            "category": "revision",
            "reason": "Error al leer el paquete/ZIP dañado; se excluye de limpieza. Se conserva.",
            "error": True,
            "delete_safe": False
        }

    if not addon_id:
        return {
            "name": filename,
            "size": size,
            "category": "revision",
            "reason": "ID no identificado; se excluye de limpieza. Se conserva.",
            "error": True,
            "delete_safe": False
        }

    if addon_id in installed:
        installed_entry = installed.get(addon_id, "")
        if isinstance(installed_entry, dict):
            installed_version = installed_entry.get("version", "") or ""
        else:
            installed_version = str(installed_entry or "")
        if zip_version and installed_version and zip_version == installed_version:
            return {
                "name": filename,
                "size": size,
                "category": "recuperable",
                "reason": "Misma version instalada ({}). Cache de instalacion; eliminable solo con autorizacion.".format(zip_version),
                "error": False,
                "addon_id": addon_id,
                "zip_version": zip_version,
                "installed_version": installed_version,
                "delete_safe": True
            }
        if zip_version and installed_version and _version_lt(zip_version, installed_version):
            return {
                "name": filename,
                "size": size,
                "category": "recuperable",
                "reason": "Version antigua: ZIP {} anterior a instalada {}; eliminable con autorizacion.".format(zip_version, installed_version),
                "error": False,
                "addon_id": addon_id,
                "zip_version": zip_version,
                "installed_version": installed_version,
                "delete_safe": True
            }
        if zip_version and installed_version and _version_lt(installed_version, zip_version):
            return {
                "name": filename,
                "size": size,
                "category": "revision",
                "reason": "Version del paquete ({}) superior a instalada ({}); se conserva.".format(zip_version, installed_version),
                "error": False,
                "addon_id": addon_id,
                "zip_version": zip_version,
                "installed_version": installed_version,
                "delete_safe": False
            }
        return {
            "name": filename,
            "size": size,
            "category": "revision",
            "reason": "No se pudo comparar versiones con certeza (paquete {} / instalada {}); se conserva.".format(zip_version or "?", installed_version or "?"),
            "error": False,
            "addon_id": addon_id,
            "zip_version": zip_version,
            "installed_version": installed_version,
            "delete_safe": False
        }

    if addon_id in dependencies:
        return {
            "name": filename,
            "size": size,
            "category": "revision",
            "reason": "Complemento no instalado pero declarado como dependencia requerida; se conserva.",
            "error": False,
            "addon_id": addon_id,
            "zip_version": zip_version,
            "delete_safe": False
        }

    return {
        "name": filename,
        "size": size,
        "category": "recuperable",
        "reason": "Complemento no instalado y no requerido como dependencia; candidato de limpieza con autorizacion.",
        "error": False,
        "addon_id": addon_id,
        "zip_version": zip_version,
        "delete_safe": True
    }


REPORT_DIR_SPECIAL = "special://profile/addon_data/service.kodi.mantenimiento/"
REPORT_PREFIX = "informe_mantenimiento_"
REPORT_SUFFIX = ".txt"


def _report_dir():
    base = xbmcvfs.translatePath(REPORT_DIR_SPECIAL)
    os.makedirs(base, exist_ok=True)
    return base


def rotate_maintenance_reports(keep=3):
    base = _report_dir()
    try:
        files = []
        for name in os.listdir(base):
            lname = name.lower()
            if lname.startswith(REPORT_PREFIX) and lname.endswith(REPORT_SUFFIX):
                full = os.path.join(base, name)
                if os.path.isfile(full):
                    files.append(full)
        files.sort(key=lambda p: os.path.getmtime(p), reverse=True)
        for old_path in files[keep:]:
            try:
                os.remove(old_path)
                xbmc.log("[Mantenimiento Kodi] Informe antiguo eliminado: {}".format(old_path), xbmc.LOGINFO)
            except Exception as exc:
                xbmc.log("[Mantenimiento Kodi] No se pudo eliminar informe antiguo '{}': {}".format(old_path, exc), xbmc.LOGERROR)
    except Exception as exc:
        xbmc.log("[Mantenimiento Kodi] Error en rotacion de informes: {}".format(exc), xbmc.LOGERROR)


def export_maintenance_report(text):
    """Guarda informe solo para sesion de mantenimiento completada correctamente. Max 3."""
    if not text or not str(text).strip():
        xbmc.log("[Mantenimiento Kodi] Informe vacio: no se guarda.", xbmc.LOGWARNING)
        return None
    base = _report_dir()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = os.path.join(base, "{}{}{}".format(REPORT_PREFIX, stamp, REPORT_SUFFIX))
    try:
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        if not os.path.isfile(path) or os.path.getsize(path) <= 0:
            xbmc.log("[Mantenimiento Kodi] Informe no verificado tras escritura: {}".format(path), xbmc.LOGERROR)
            return None
        xbmc.log("[Mantenimiento Kodi] Informe exportado: {}".format(path), xbmc.LOGINFO)
        rotate_maintenance_reports(keep=3)
        return path
    except Exception as exc:
        xbmc.log("[Mantenimiento Kodi] Error exportando informe '{}': {}".format(path, exc), xbmc.LOGERROR)
        return None


def analyze_for_cleaning():
    """Analisis real de solo lectura. No borra nada. Devuelve estructura para GUI/informe."""
    protected_items = []
    managed_items = []
    review_items = []
    recoverable_items = []
    error_items = []
    package_details = []
    cancelado = False

    kodi_datos = get_kodi_data_info()
    espacio_kodi = kodi_datos.get("tamano", 0) if "error" not in kodi_datos else 0
    kodi_files = kodi_datos.get("archivos", 0) if "error" not in kodi_datos else 0
    kodi_errors = kodi_datos.get("errores", 0) if "error" not in kodi_datos else 0
    if "error" in kodi_datos:
        error_items.append("Datos de Kodi: {}".format(kodi_datos["error"]))

    playback_active = is_playback_active()
    if playback_active:
        protected_items.append({"nombre": "Reproduccion/proceso activo detectado", "ruta": "", "tamano": 0, "archivos": 0, "errores": 0,
                                "motivo": "Protegido: no se analiza para borrado durante reproduccion.", "categoria": "protegido"})

    installed, dependencies, inv_errors = get_installed_addons_inventory()
    if inv_errors:
        error_items.append("Inventario de complementos: {} error(es) de lectura.".format(inv_errors))

    protected_defs = [
        ("Bases de datos y ajustes de usuario (Database)", "special://userdata/Database", "Protegido: bases de datos, biblioteca y ajustes de usuario."),
        ("Datos de complementos (addon_data)", "special://userdata/addon_data", "Protegido: datos, cuentas, configuraciones y actividad de complementos."),
        ("Perfiles (profiles.xml)", "special://userdata/profiles.xml", "Protegido: perfiles/configuracion."),
        ("Fuentes (sources.xml)", "special://userdata/sources.xml", "Protegido: configuracion de medios/fuentes."),
        ("Ajustes de interfaz (guisettings.xml)", "special://userdata/guisettings.xml", "Protegido: configuracion de Kodi."),
    ]
    for nombre, ruta_especial, motivo in protected_defs:
        ruta = xbmcvfs.translatePath(ruta_especial)
        if os.path.isdir(ruta):
            tamano, archivos, errores = scan_folder(ruta)
        elif os.path.isfile(ruta):
            try:
                tamano = os.path.getsize(ruta); archivos = 1; errores = 0
            except OSError:
                tamano, archivos, errores = 0, 0, 1
        else:
            tamano, archivos, errores = 0, 0, 0
        protected_items.append({"nombre": nombre, "ruta": ruta, "tamano": tamano, "archivos": archivos, "errores": errores, "motivo": motivo, "categoria": "protegido"})
        if errores:
            error_items.append("{}: {} error(es) de lectura.".format(nombre, errores))

    managed_defs = [
        ("Miniaturas (Thumbnails)", "special://userdata/Thumbnails", "Administrado por Kodi: miniaturas/cache de interfaz. No se elimina directamente ni se duplica mantenimiento interno."),
        ("Cache/temporales de Kodi (special://temp)", "special://temp", "Administrado por Kodi: cache/temporales internos; puede contener archivos en uso."),
    ]
    for nombre, ruta_especial, motivo in managed_defs:
        ruta = xbmcvfs.translatePath(ruta_especial)
        tamano, archivos, errores = scan_folder(ruta)
        managed_items.append({"nombre": nombre, "ruta": ruta, "tamano": tamano, "archivos": archivos, "errores": errores, "motivo": motivo, "categoria": "administrado"})
        if errores:
            error_items.append("{}: {} error(es) de lectura.".format(nombre, errores))

    addon_data_path = xbmcvfs.translatePath("special://userdata/addon_data")
    managed_addon_found = []
    if os.path.isdir(addon_data_path):
        try:
            for name in os.listdir(addon_data_path):
                if name in MANAGED_ADDON_IDS:
                    child = os.path.join(addon_data_path, name)
                    if os.path.isdir(child) and not os.path.islink(child):
                        c_size, c_files, c_err = scan_folder(child)
                        managed_addon_found.append((name, child, c_size, c_files, c_err))
        except OSError as exc:
            error_items.append("addon_data (complementos administrados): {}".format(exc))
    if managed_addon_found:
        managed_items.append({"nombre": "Datos/cache internos de complementos (dentro de addon_data protegido)", "ruta": addon_data_path, "tamano": 0,
                              "archivos": sum(x[3] for x in managed_addon_found), "errores": sum(x[4] for x in managed_addon_found),
                              "motivo": "Administrado por complemento (Alfa/Balandro/Jacktook/Elementum/TMDb Helper). No se duplica ni se invoca su limpieza. Tamano ya incluido en Protegidos.", "categoria": "administrado"})
        for name, child, c_size, c_files, c_err in managed_addon_found:
            managed_items.append({"nombre": "  - {} (referencia, incluido en addon_data)".format(name), "ruta": child, "tamano": 0, "archivos": c_files, "errores": c_err,
                                  "motivo": "Tamano referencia: {}. Gestion interna del complemento; excluido (no suma al total).".format(format_size(c_size)), "categoria": "administrado", "tamano_referencia": c_size})
            if c_err:
                error_items.append("addon_data/{}: {} error(es) de lectura.".format(name, c_err))

    packages_path = xbmcvfs.translatePath("special://home/addons/packages")
    package_total = 0
    package_files = 0
    package_errors = 0
    recoverable_from_packages = []
    if os.path.isdir(packages_path):
        try:
            for filename in os.listdir(packages_path):
                filepath = os.path.join(packages_path, filename)
                if not os.path.isfile(filepath) or os.path.islink(filepath):
                    continue
                package_files += 1
                if filename.lower().endswith(".zip"):
                    item = classify_package_file(filename, filepath, installed, dependencies)
                else:
                    try:
                        fsize = os.path.getsize(filepath)
                    except OSError:
                        fsize = 0
                    item = {"name": filename, "size": fsize, "category": "revision", "reason": "Archivo no ZIP en carpeta de paquetes; no demostrado como seguro.", "error": False}
                package_total += item.get("size", 0)
                if item.get("error"):
                    package_errors += 1
                    error_items.append("Paquete {}: {}".format(item["name"], item["reason"]))
                # If the package is marked as safe to delete (old version), add to recoverable
                if item.get("delete_safe"):
                    recoverable_from_packages.append(item)
                else:
                    package_details.append(item)
        except OSError as exc:
            error_items.append("Paquetes: {}".format(exc))
    # Add package candidates classified as safe by rule to recoverable_items
    for item in recoverable_from_packages:
        recoverable_items.append({
            "nombre": "Paquete: {}".format(item.get("name", "?")),
            "ruta": os.path.join(packages_path, item.get("name", "")),
            "tamano": item.get("size", 0),
            "archivos": 1,
            "errores": 1 if item.get("error") else 0,
            "motivo": item.get("reason", ""),
            "categoria": "recuperable",
            "name": item.get("name", ""),
            "size": item.get("size", 0),
            "delete_safe": True,
            "addon_id": item.get("addon_id", ""),
            "zip_version": item.get("zip_version", ""),
            "installed_version": item.get("installed_version", "")
        })
    review_items.append({"nombre": "Paquetes en addons/packages", "ruta": packages_path, "tamano": package_total, "archivos": package_files, "errores": package_errors,
                         "motivo": "Candidato a revision manual: comprobar version/dependencia/respaldo antes de cualquier accion. Sin borrado automatico.", "categoria": "revision"})

    temp_path = xbmcvfs.translatePath("special://home/addons/temp")
    t_size, t_files, t_errors = scan_folder(temp_path)
    motivo_temp = "Candidato a revision manual: temporales de instalacion/actualizacion; no se borran automaticamente."
    if playback_active:
        motivo_temp += " Reproduccion activa detectada: excluir de cualquier accion."
    if t_errors:
        motivo_temp += " Contiene errores de lectura."
        error_items.append("Temporales addons/temp: {} error(es) de lectura.".format(t_errors))
    review_items.append({"nombre": "Temporales (addons/temp)", "ruta": temp_path, "tamano": t_size, "archivos": t_files, "errores": t_errors, "motivo": motivo_temp, "categoria": "revision"})

    # no recoverable items without demonstrated evidence
    protected_total = sum(i["tamano"] for i in protected_items)
    managed_total = sum(i["tamano"] for i in managed_items)
    review_total = sum(i["tamano"] for i in review_items)
    recoverable_total = sum(i["tamano"] for i in recoverable_items)
    clasificado_total = protected_total + managed_total + review_total + recoverable_total

    # overlap check (same as before)
    classified_paths = [
        xbmcvfs.translatePath("special://userdata/Database"),
        xbmcvfs.translatePath("special://userdata/addon_data"),
        xbmcvfs.translatePath("special://userdata/profiles.xml"),
        xbmcvfs.translatePath("special://userdata/sources.xml"),
        xbmcvfs.translatePath("special://userdata/guisettings.xml"),
        xbmcvfs.translatePath("special://userdata/Thumbnails"),
        xbmcvfs.translatePath("special://temp"),
        xbmcvfs.translatePath("special://home/addons/packages"),
        xbmcvfs.translatePath("special://home/addons/temp"),
    ]
    overlap_warnings = []
    norm_seen = {}
    for p in classified_paths:
        n = _norm_path(p)
        norm_seen.setdefault(n, []).append(p)
    # simple overlap detection
    norms = list(norm_seen.keys())
    for i in range(len(norms)):
        for j in range(i+1, len(norms)):
            a,b = norms[i], norms[j]
            if a == b or a.startswith(b+os.sep) or b.startswith(a+os.sep):
                overlap_warnings.append("{} <-> {}".format(norm_seen[a][0], norm_seen[b][0]))

    unclassified_lines, unc_total, unc_files, unc_errors = ([], 0, 0, 0)
    try:
        unclassified_lines, unc_total, unc_files, unc_errors = build_unclassified_section()
    except Exception as exc:
        unclassified_lines = ["", "ESPACIO NO CLASIFICADO", "- No se pudo analizar: {}".format(exc)]
        error_items.append("No clasificado: {}".format(exc))

    return {
        "espacio_kodi": espacio_kodi,
        "kodi_files": kodi_files,
        "kodi_errors": kodi_errors,
        "protected_items": protected_items,
        "managed_items": managed_items,
        "review_items": review_items,
        "recoverable_items": recoverable_items,
        "package_details": package_details,
        "error_items": error_items,
        "protected_total": protected_total,
        "managed_total": managed_total,
        "review_total": review_total,
        "recoverable_total": recoverable_total,
        "clasificado_total": clasificado_total,
        "unclassified_lines": unclassified_lines,
        "unclassified_total": unc_total,
        "unclassified_files": unc_files,
        "unclassified_errors": unc_errors,
        "overlap_warnings": overlap_warnings,
        "playback_active": playback_active,
        "cancelado": cancelado,
    }


def format_analysis_report(result, final=False, execution=None):
    execution = execution or {}
    report = [
        "REVISION DE LIMPIEZA (ANALISIS REAL, SIN BORRADO)",
        "",
        "No se ha eliminado ni modificado ningun archivo." if not execution else "Resultado de sesion de mantenimiento.",
        "No se muestra espacio liberado porque no se ejecuta limpieza." if not execution else "Solo se muestran operaciones autorizadas ejecutadas (si hubo).",
        "No se invocan rutinas internas de limpieza de complementos.",
        "",
        "RESUMEN (CATEGORIAS)",
        "1) Protegidos (no tocar): {}".format(format_size(result["protected_total"])),
        "2) Administrados por Kodi/complementos (no borrar directo): {}".format(format_size(result["managed_total"])),
        "3) Candidatos a revision manual: {}".format(format_size(result["review_total"])),
        "4) Potencialmente recuperables (demostrado): {}".format(format_size(result["recoverable_total"])),
        "",
        "Total clasificado (suma categorias, sin duplicados): {}".format(format_size(result["clasificado_total"])),
        "Espacio ocupado por Kodi (datos, total en disco): {}".format(format_size(result["espacio_kodi"])),
        "Diferencia no clasificada (Kodi - clasificado): {}".format(format_size(max(result["espacio_kodi"] - result["clasificado_total"], 0))),
        "Nota: Kodi puede contener ubicaciones aun no clasificadas; no se fuerza coincidencia.",
        "Errores / no analizables: {}".format(len(result["error_items"])),
        "Reproduccion activa: {}".format("Si (se excluye borrado)" if result.get("playback_active") else "No detectada"),
        "Comprobacion de duplicados entre categorias: {}".format("OK (sin solapes detectados)" if not result.get("overlap_warnings") else "AVISO: posibles solapes detectados"),
        ""
    ]
    if result.get("overlap_warnings"):
        report.append("AVISOS DE CONTABILIZACION (revision interna)")
        for w in result["overlap_warnings"][:10]:
            report.append("- {}".format(w))
        report.append("")

    def emit_items(title, items):
        report.append(title)
        for it in items:
            report.append("- {}: {} | {} archivos | errores: {}".format(it["nombre"], format_size(it["tamano"]), it.get("archivos",0), it.get("errores",0)))
            if it.get("ruta"):
                report.append("  Ruta: {}".format(it["ruta"]))
            report.append("  {}".format(it.get("motivo","")))

    emit_items("CATEGORIA 1 - PROTEGIDOS (NO TOCAR)", result["protected_items"])
    report.append("")
    emit_items("CATEGORIA 2 - ADMINISTRADOS POR KODI O COMPLEMENTOS (NO DUPLICAR MANTENIMIENTO)", result["managed_items"])
    report.append("")
    emit_items("CATEGORIA 3 - CANDIDATOS A REVISION MANUAL (NO BORRADOS)", result["review_items"])

    if result.get("package_details"):
        report.append("  Detalle de paquetes (auditoria):")
        for item in sorted(result["package_details"], key=lambda x: x.get("name", "").lower()):
            report.append("  - {} | {} | {}".format(item.get("name", "?"), format_size(item.get("size", 0)), item.get("reason", "")))

    report.append("")
    emit_items("CATEGORIA 4 - POTENCIALMENTE RECUPERABLES (SOLO SI ESTA DEMOSTRADO)", result["recoverable_items"])
    if not result["recoverable_items"]:
        report.append("- Ninguno (0 KB). No se demostro con evidencia suficiente la seguridad de eliminacion.")
        report.append("  Paquetes/temporales permanecen en revision manual por respaldo, dependencia o posible uso.")

    report.extend(["", "ERRORES Y ELEMENTOS NO ANALIZABLES"])
    if result["error_items"]:
        seen = set()
        for err in result["error_items"]:
            if err in seen: continue
            seen.add(err)
            report.append("- {}".format(err))
            if len(seen) >= 30:
                remaining = len([e for e in result["error_items"] if e not in seen])
                if remaining > 0:
                    report.append("- ... y {} errores mas.".format(remaining))
                break
    else:
        report.append("- Sin errores de lectura detectados.")

    report.extend(result.get("unclassified_lines") or [])

    if execution:
        report.extend(["", "RESULTADO DE EJECUCION"])
        report.append("Espacio realmente liberado: {}".format(format_size(execution.get("liberado", 0))))
        report.append("Operaciones completadas: {}".format(execution.get("completadas", 0)))
        report.append("Operaciones pendientes: {}".format(execution.get("pendientes", 0)))
        report.append("Errores: {}".format(len(execution.get("errores", []))))
        for e in execution.get("errores", []):
            report.append("- {}".format(e))
        report.append("Estado final: {}".format(execution.get("estado_final", "")))

    report.extend([
        "",
        "NOTAS DE CLASIFICACION Y CALCULO",
        "- Miniaturas (Thumbnails): ADMINISTRADAS por Kodi (nunca candidato a borrado directo).",
        "- addon_data y Database/ajustes/perfiles/fuentes: PROTEGIDOS.",
        "- Paquetes ZIP: CANDIDATOS a revision manual (sin borrado automatico).",
        "- Los tamanos de complementos dentro de addon_data son solo referencia informativa (no suman al total de Administrados; ya estan en Protegidos).",
        "- Totales por categoria = suma de elementos fisicos de esa categoria; no se suman referencias informativas.",
        "- 'Espacio ocupado por Kodi' es el total en disco; 'Total clasificado' es la suma de categorias clasificadas (pueden diferir si hay ubicaciones no clasificadas).",
        "- 'ESPACIO NO CLASIFICADO' lista rutas dentro de special://home excluyendo rutas ya clasificadas, sin recontar ni marcar como recuperables.",
        "- No se marcan recuperables sin evidencia demostrada; si hay duda, se excluye.",
        "",
        "IMPORTANTE",
        "No se elimina nada sin autorizacion del usuario. Esta fase de analisis no borra nada."
    ])
    return "\n".join(report)


def build_cleaning_review():
    progress = xbmcgui.DialogProgress()
    progress.create("Mantenimiento Kodi", "Analizando y clasificando elementos (solo lectura)...")
    try:
        result = analyze_for_cleaning()
        if progress.iscanceled():
            result["cancelado"] = True
        progress.update(100, "Analisis completado.")
    except Exception as exc:
        progress.close()
        return "REVISION DE LIMPIEZA (ANALISIS REAL, SIN BORRADO)\n\nERROR GENERAL\n{}\nNo se realizo ninguna limpieza.".format(exc)
    finally:
        try:
            progress.close()
        except Exception:
            pass
    return format_analysis_report(result)


def _items_for_category(result, category_key):
    mapping = {
        "protegidos": result.get("protected_items", []),
        "administrados": result.get("managed_items", []),
        "revision": result.get("review_items", []),
        "recuperables": result.get("recoverable_items", []),
        "no_clasificados": [],
        "errores": [],
    }
    return mapping.get(category_key, [])


def _category_summary_lines(result):
    return [
        ("Protegidos", "protegidos", result.get("protected_total", 0)),
        ("Administrados por Kodi/complementos", "administrados", result.get("managed_total", 0)),
        ("Candidatos a revision manual", "revision", result.get("review_total", 0)),
        ("Potencialmente recuperables (demostrado)", "recuperables", result.get("recoverable_total", 0)),
        ("No clasificados (dentro de special://home)", "no_clasificados", max(result.get("espacio_kodi",0)-result.get("clasificado_total",0),0)),
        ("Errores / no analizables", "errores", 0),
    ]


def format_category_details(result, category_key):
    items = _items_for_category(result, category_key)
    lines = []
    if category_key == "no_clasificados":
        lines.append("ELEMENTOS NO CLASIFICADOS")
        lines.append("")
        lines.append("Total no clasificado medido: {}".format(format_size(result.get("unclassified_total", 0))))
        lines.append("Archivos: {} | Errores: {}".format(result.get("unclassified_files", 0), result.get("unclassified_errors", 0)))
        lines.append("")
        # reuse unclassified lines but skip header
        ul = result.get("unclassified_lines") or []
        # include only content lines after header
        skip_prefixes = ("ESPACIO NO CLASIFICADO", "Analisis de special://home", "Ruta base:")
        for l in ul:
            if l in skip_prefixes or l.startswith("Analisis de special://home") or l.startswith("Ruta base:"):
                continue
            lines.append(l)
        return "\n".join(lines).strip()
    if category_key == "errores":
        lines.append("ERRORES / NO ANALIZABLES")
        lines.append("")
        if result.get("error_items"):
            for e in result["error_items"]:
                lines.append("- {}".format(e))
        else:
            lines.append("- Sin errores de lectura detectados.")
        return "\n".join(lines)

    title_map = {
        "protegidos": "ARCHIVOS PROTEGIDOS",
        "administrados": "DATOS ADMINISTRADOS POR KODI/COMPLEMENTOS",
        "revision": "CANDIDATOS A REVISION MANUAL",
        "recuperables": "POTENCIALMENTE RECUPERABLES (DEMOSTRADO)",
    }
    lines.append(title_map.get(category_key, "DETALLES"))
    lines.append("")
    if not items:
        if category_key == "recuperables":
            lines.append("No hay elementos recuperables demostrados.")
            lines.append("No se habilita limpieza automatica ni borrado.")
        else:
            lines.append("No hay elementos en esta categoria.")
        return "\n".join(lines)
    for it in items:
        lines.append("Nombre: {}".format(it.get("nombre","")))
        lines.append("Ruta: {}".format(it.get("ruta","")))
        lines.append("Tamano: {}".format(format_size(it.get("tamano",0))))
        if it.get("tamano_referencia"):
            lines.append("Tamano referencia (no sumado): {}".format(format_size(it.get("tamano_referencia",0))))
        lines.append("Archivos: {}".format(it.get("archivos",0)))
        lines.append("Errores de lectura: {}".format(it.get("errores",0)))
        lines.append("Motivo: {}".format(it.get("motivo","")))
        lines.append("")
    if category_key == "revision" and result.get("package_details"):
        lines.append("PAQUETES (detalle)")
        for item in sorted(result.get("package_details", []), key=lambda x: x.get("name","").lower()):
            lines.append("- {} | {} | {}".format(item.get("name","?"), format_size(item.get("size",0)), item.get("reason","")))
    return "\n".join(lines).strip()


class CleaningWindow(xbmcgui.WindowXMLDialog):
    def __init__(self, *args, **kwargs):
        super(CleaningWindow, self).__init__()
        self.result = None
        self.mode = "result"
        self.report_saved = False
        self.execution = None

    def onInit(self):
        if self.result is None:
            self._run_analysis()
        self._render_result()

        # Guardar revision completada cuando no hay limpieza necesaria.
        if (
            self.result
            and not self.result.get("cancelado", False)
            and not self.result.get("error_items")
            and not self._has_safe_candidates()
            and not self.report_saved
        ):
            execution = {
                "liberado": 0,
                "completadas": 0,
                "pendientes": 0,
                "errores": [],
                "estado_final": "Revision completada; no se requirio limpieza."
            }
            self._save_report(execution)

    def _run_analysis(self):
        progress = xbmcgui.DialogProgress()
        progress.create("Revisando Kodi", "Iniciando analisis completo de mantenimiento...")
        try:
            progress.update(10, "Comprobando memoria y almacenamiento...")
            if progress.iscanceled():
                self.result = self._empty_result("Analisis cancelado por el usuario.")
                return
            progress.update(35, "Analizando datos de Kodi...")
            self.result = analyze_for_cleaning()
            progress.update(80, "Clasificando elementos de forma segura...")
            if progress.iscanceled():
                self.result["cancelado"] = True
            progress.update(100, "Revision completada.")
        except Exception as exc:
            self.result = self._empty_result("Error de analisis: {}".format(exc))
        finally:
            try:
                progress.close()
            except Exception:
                pass

    def _empty_result(self, error_msg):
        return {
            "espacio_kodi":0,"kodi_files":0,"kodi_errors":0,"protected_items":[],"managed_items":[],
            "review_items":[],"recoverable_items":[],"package_details":[],
            "error_items":[error_msg],"protected_total":0,"managed_total":0,
            "review_total":0,"recoverable_total":0,"clasificado_total":0,
            "unclassified_lines":["","ESPACIO NO CLASIFICADO","- No disponible"],"unclassified_total":0,
            "unclassified_files":0,"unclassified_errors":0,"overlap_warnings":[],"playback_active":False
        }

    def _safety_block_reason(self):
        r = self.result or {}
        if r.get("cancelado", False):
            return "Analisis cancelado por el usuario; limpieza bloqueada."
        if r.get("playback_active", False):
            return "Reproduccion activa detectada; limpieza bloqueada."
        try:
            if xbmc.Player().isPlaying():
                return "Reproduccion activa detectada; limpieza bloqueada."
        except Exception:
            pass
        if r.get("error_items"):
            return "Existen errores de lectura o inventario incompleto; limpieza bloqueada."
        if r.get("unclassified_errors", 0) > 0:
            return "Existen errores en el analisis no clasificado; limpieza bloqueada."
        if r.get("overlap_warnings"):
            return "Se detectaron solapes entre categorias; limpieza bloqueada."
        return None

    def _has_safe_candidates(self):
        r = self.result or {}
        if self._safety_block_reason() is not None:
            return False
        items = [it for it in r.get("recoverable_items", []) if it.get("delete_safe")]
        return r.get("recoverable_total", 0) > 0 and len(items) > 0

    def _render_result(self):
        r = self.result or self._empty_result("No se pudo completar la revision.")
        has = self._has_safe_candidates()
        safe_set_label(self, 10, "Revision completada")
        safe_set_label(self, 11, "Estado general")
        safe_set_label(self, 101, "Espacio que se puede recuperar: {}".format(format_size(r.get("recoverable_total", 0))))

        if has:
            safe_set_label(self, 102, "Kodi necesita limpieza")
            safe_set_label(self, 103, "Se encontraron elementos seguros para eliminar.")
            safe_set_label(self, 104, "Solo se eliminara lo autorizado por usted. Los datos de Kodi y complementos protegidos no se tocaran.")
            try:
                self.getControl(401).setVisible(True)
                self.getControl(401).setEnabled(True)
                self.getControl(401).setLabel("LIMPIAR AHORA")
            except Exception:
                pass
            try:
                self.getControl(402).setLabel("VOLVER AL INICIO")
                self.setFocusId(401)
            except Exception:
                pass
        else:
            safe_set_label(self, 102, "Kodi no necesita limpieza")
            safe_set_label(self, 103, "No hay archivos seguros para eliminar.")
            err_count = len(r.get("error_items", [])) + r.get("unclassified_errors", 0)
            if err_count:
                safe_set_label(self, 104, "Se han protegido los datos de Kodi y de tus complementos. Hubo {} aviso(s) de lectura; no se ha borrado nada.".format(err_count))
            else:
                safe_set_label(self, 104, "Se han protegido los datos de Kodi y de tus complementos. No se ha borrado nada.")
            try:
                self.getControl(401).setVisible(False)
                self.getControl(401).setEnabled(False)
            except Exception:
                pass
            try:
                self.getControl(402).setLabel("VOLVER AL INICIO")
                self.setFocusId(402)
            except Exception:
                pass

    def _save_report(self, execution):
        if self.report_saved:
            return
        text = format_analysis_report(self.result, final=True, execution=execution)
        path = export_maintenance_report(text)
        self.report_saved = bool(path)

    @staticmethod
    def _get_package_path(filename):
        """Return the real absolute path for a package ZIP in addons/packages, or None if unsafe."""
        try:
            if not filename or os.path.basename(filename) != filename:
                return None
            addons_packages = xbmcvfs.translatePath("special://home/addons/packages")
            auth_path = os.path.realpath(addons_packages)
            abs_path = os.path.realpath(os.path.join(auth_path, filename))
            if not abs_path.startswith(auth_path + os.sep):
                xbmc.log("[Mantenimiento Kodi] Ruta fuera de carpeta autorizada: {}".format(abs_path), xbmc.LOGWARNING)
                return None
            return abs_path
        except Exception:
            return None

    def _execute_authorized_cleaning(self):
        r = self.result or {}
        block_reason = self._safety_block_reason()
        if block_reason:
            return {
                "liberado": 0,
                "completadas": 0,
                "pendientes": 0,
                "omitidos": 0,
                "errores": [block_reason],
                "estado_final": block_reason
            }
        items = [it for it in r.get("recoverable_items", []) if it.get("delete_safe")]
        if not items:
            return {
                "liberado": 0,
                "completadas": 0,
                "pendientes": 0,
                "omitidos": 0,
                "errores": [],
                "estado_final": "No hay limpieza disponible. No se elimino ningun archivo."
            }
        liberado = 0
        completadas = 0
        omitidos = 0
        pendientes = len(items)
        errores = []
        monitor = xbmc.Monitor()
        packages_dir = os.path.realpath(xbmcvfs.translatePath("special://home/addons/packages"))
        for item in items:
            if monitor.abortRequested():
                errores.append("Operacion cancelada por cierre de Kodi.")
                break
            try:
                if xbmc.Player().isPlaying():
                    errores.append("Reproduccion iniciada; limpieza detenida por seguridad.")
                    break
            except Exception:
                pass
            zip_name = item.get("name", "")
            if not zip_name or os.path.basename(zip_name) != zip_name or not zip_name.lower().endswith(".zip"):
                errores.append("Nombre invalido/no ZIP; omitido por seguridad: {}".format(zip_name))
                omitidos += 1
                pendientes -= 1
                continue
            abs_path = self._get_package_path(zip_name)
            if abs_path is None:
                errores.append("Ruta fuera de carpeta autorizada: {}".format(zip_name))
                omitidos += 1
                pendientes -= 1
                continue
            if not os.path.isfile(abs_path) or os.path.islink(abs_path):
                errores.append("Archivo ya no existe/no es archivo regular; omitido: {}".format(zip_name))
                omitidos += 1
                pendientes -= 1
                continue
            try:
                # Revalidacion inmediata antes de borrar: debe seguir siendo ZIP autorizado en packages.
                real_now = os.path.realpath(abs_path)
                if os.path.dirname(real_now) != packages_dir:
                    errores.append("Ruta real no autorizada al momento de borrar: {}".format(zip_name))
                    omitidos += 1
                    pendientes -= 1
                    continue
                actual_size = os.path.getsize(abs_path)
                expected = int(item.get("size", actual_size) or actual_size)
                # Si cambio mucho el tamano, aun permitimos borrado solo si sigue siendo el mismo nombre en packages (autorizado).
                os.remove(abs_path)
                if os.path.exists(abs_path):
                    errores.append("No se pudo confirmar eliminacion: {}".format(zip_name))
                    pendientes -= 1
                else:
                    completadas += 1
                    liberado += actual_size
                    pendientes -= 1
                    xbmc.log("[Mantenimiento Kodi] Paquete eliminado autorizado: {} ({} bytes)".format(zip_name, actual_size), xbmc.LOGINFO)
            except OSError as e:
                errores.append("Error al eliminar '{}': {}".format(zip_name, e))
                pendientes -= 1
        success = (len(errores) == 0 and pendientes == 0 and omitidos == 0)
        return {
            "liberado": liberado,
            "completadas": completadas,
            "pendientes": max(0, pendientes),
            "omitidos": omitidos,
            "errores": errores,
            "estado_final": "Limpieza completada." if success else "Limpieza finalizada con advertencias/errores."
        }

    def _show_final_screen(self, execution):
        self.execution = execution
        r = self.result or {}
        errors = execution.get("errores", [])
        completed = execution.get("completadas", 0)
        pending = execution.get("pendientes", 0)
        omitted = execution.get("omitidos", 0)
        liberated = execution.get("liberado", 0)
        success = (completed > 0 and not errors and pending == 0 and omitted == 0)

        safe_set_label(self, 10, "Resultado de la limpieza")
        safe_set_label(self, 11, "Operacion finalizada")
        safe_set_label(self, 101, "Espacio realmente liberado: {}".format(format_size(liberated)))
        if success:
            safe_set_label(self, 102, "¡Kodi optimizado!")
            safe_set_label(self, 103, "Operaciones autorizadas completadas. Eliminados: {}.".format(completed))
            safe_set_label(self, 104, "Estado: completado. Omitidos: 0. Errores: 0.")
        else:
            if not r.get("recoverable_items"):
                safe_set_label(self, 102, "Kodi no necesita limpieza")
                safe_set_label(self, 103, "No hay archivos seguros para eliminar.")
                safe_set_label(self, 104, "No se elimino ningun archivo.")
            else:
                safe_set_label(self, 102, "Limpieza finalizada con incidencias")
                safe_set_label(self, 103, "Eliminados: {}. Omitidos: {}. Pendientes: {}.".format(completed, omitted, pending))
                detail = "Errores: {}.".format(len(errors))
                if errors:
                    detail += " " + errors[0]
                safe_set_label(self, 104, detail)

        try:
            self.getControl(401).setVisible(False)
            self.getControl(401).setEnabled(False)
        except Exception:
            pass
        try:
            self.getControl(402).setLabel("VOLVER AL INICIO")
            self.setFocusId(402)
        except Exception:
            pass

        # save report only on correctly completed maintenance session
        if success or (not r.get("recoverable_items") and not errors):
            self._save_report(execution)

    def onAction(self, action):
        if action.getId() in (9, 10, 92, 216, 247, 257, 275, 61467, 61448):
            self.close()

    def onClick(self, control_id):
        if control_id == 402:
            self.close()
            return
        if control_id == 401:
            if not self._has_safe_candidates():
                self._show_final_screen({
                    "liberado": 0, "completadas": 0, "pendientes": 0, "omitidos": 0, "errores": [],
                    "estado_final": "No hay limpieza disponible. No se elimino ningun archivo."
                })
                return
            candidates = [it for it in (self.result or {}).get("recoverable_items", []) if it.get("delete_safe")]
            preview_lines = [
                "VISTA PREVIA DE LIMPIEZA (SOLO PAQUETES EN addons/packages)",
                "",
                "Se eliminaran unicamente los elementos autorizados listados abajo.",
                "No se tocara addon_data, addons instalados, ajustes, BD ni thumbnails.",
                "",
                "Candidatos: {}".format(len(candidates)),
                "Espacio estimado a recuperar: {}".format(format_size((self.result or {}).get("recoverable_total", 0))),
                ""
            ]
            for it in candidates:
                preview_lines.append("- {} | {} | {}".format(it.get("name", it.get("nombre", "?")), format_size(it.get("size", it.get("tamano", 0))), it.get("motivo", "")))
            preview_lines.append("")
            preview_lines.append("Confirme para ejecutar la limpieza real. Cancelar no borra nada.")
            xbmcgui.Dialog().textviewer("Mantenimiento Kodi - Vista previa", "\n".join(preview_lines))
            confirmar = dialog.yesno(
                "Mantenimiento Kodi",
                "Se eliminaran SOLO los paquetes autorizados mostrados en la vista previa.\n\n"
                "Candidatos: {}\nEspacio estimado a recuperar: {}\n\n¿Autoriza la limpieza real?".format(
                    len(candidates), format_size((self.result or {}).get("recoverable_total", 0))),
                nolabel="Cancelar",
                yeslabel="Autorizar"
            )
            if not confirmar:
                return
            # execute with real progress (no simulation)
            progress = xbmcgui.DialogProgress()
            progress.create("Limpiando Kodi", "Preparando operaciones autorizadas...")
            try:
                progress.update(0, "Ejecutando operaciones autorizadas...")
                execution = self._execute_authorized_cleaning()
                if progress.iscanceled():
                    execution["errores"] = list(execution.get("errores", [])) + ["Operacion cancelada por el usuario."]
                    execution["estado_final"] = "Cancelado por el usuario."
                progress.update(100, "Operacion finalizada.")
            finally:
                try:
                    progress.close()
                except Exception:
                    pass
            self._show_final_screen(execution)
            return


def run_cleaning_flow():
    w = CleaningWindow("clean.xml", addon.getAddonInfo("path"), "Default", "720p")
    w.doModal()
    del w


def show_main_summary():
    memoria = get_memory_info()
    almacenamiento = get_storage_info()
    datos = get_kodi_data_info()
    partes = []
    if "error" in memoria:
        partes.append("Memoria: no disponible")
    else:
        partes.append("Memoria: {}/{} ({}%)".format(
            format_size(memoria["usada"]),
            format_size(memoria["total"]),
            memoria["porcentaje"]))
    if "error" in almacenamiento:
        partes.append("Almacenamiento: no disponible")
    else:
        partes.append("Almacenamiento: {}/{} libre {}".format(
            format_size(almacenamiento["ocupado"]),
            format_size(almacenamiento["total"]),
            format_size(almacenamiento["libre"])))
    if "error" in datos:
        partes.append("Kodi: no disponible")
    else:
        partes.append("Kodi ocupa: {}".format(format_size(datos["tamano"])))
    return " | ".join(partes)

def get_main_summary_lines():
    memoria = get_memory_info()
    almacenamiento = get_storage_info()
    datos = get_kodi_data_info()
    resumen = {"memoria": memoria, "almacenamiento": almacenamiento, "kodi": datos}
    return resumen


def safe_set_text(window, control_id, text):
    try:
        control = window.getControl(control_id)
        control.setText(text)
    except Exception:
        try:
            window.getControl(control_id).setLabel(text)
        except Exception:
            pass


def safe_set_label(window, control_id, text):
    try:
        window.getControl(control_id).setLabel(text)
    except Exception:
        pass


class MainWindow(xbmcgui.WindowXMLDialog):
    def __init__(self, *args, **kwargs):
        super(MainWindow, self).__init__()

    def onInit(self):
        self._load_summary()

    def _load_summary(self):
        resumen = get_main_summary_lines()
        memoria = resumen["memoria"]
        almacenamiento = resumen["almacenamiento"]
        datos = resumen["kodi"]

        if "error" in memoria:
            safe_set_label(self, 102, "Utilizada: no disponible")
            safe_set_label(self, 103, "Disponible: --")
            safe_set_label(self, 101, "Total: --")
            safe_set_label(self, 104, "Uso: {}".format(memoria["error"]))
        else:
            safe_set_label(self, 102, "Utilizada: {}".format(format_size(memoria["usada"])))
            safe_set_label(self, 103, "Disponible: {}".format(format_size(memoria["disponible"])))
            safe_set_label(self, 101, "Total: {}".format(format_size(memoria["total"])))
            safe_set_label(self, 104, "Uso: {} %".format(memoria["porcentaje"]))

        if "error" in almacenamiento:
            safe_set_label(self, 112, "Ocupado: no disponible")
            safe_set_label(self, 113, "Libre: --")
            safe_set_label(self, 111, "Capacidad: --")
            safe_set_label(self, 114, "Uso: {}".format(almacenamiento["error"]))
        else:
            safe_set_label(self, 112, "Ocupado: {}".format(format_size(almacenamiento["ocupado"])))
            safe_set_label(self, 113, "Libre: {}".format(format_size(almacenamiento["libre"])))
            safe_set_label(self, 111, "Capacidad: {}".format(format_size(almacenamiento["total"])))
            safe_set_label(self, 114, "Uso: {} %".format(almacenamiento["porcentaje"]))

        if "error" in datos:
            safe_set_label(self, 121, "Espacio ocupado: no disponible")
            safe_set_label(self, 123, "Espacio necesario: pendiente")
            safe_set_label(self, 124, "Espacio recuperable: pendiente")
            safe_set_label(self, 122, "Error: {}".format(datos["error"]))
        else:
            safe_set_label(self, 121, "Espacio ocupado: {} ({} archivos)".format(format_size(datos["tamano"]), datos["archivos"]))
            safe_set_label(self, 123, "Espacio necesario: pendiente (configuracion/pruebas incompletas)")
            safe_set_label(self, 124, "Espacio recuperable: pendiente (sin candidatos demostrados)")
            safe_set_label(self, 122, "Consumo de Kodi separado de recursos globales del sistema")

    def onAction(self, action):
        if action.getId() in (9, 10, 92, 216, 247, 257, 275, 61467, 61448):
            self.close()

    def onClick(self, control_id):
        if control_id == 100:
            run_cleaning_flow()
            self._load_summary()
        elif control_id == 200:
            open_section_window("Informacion general", "Sistema, memoria, almacenamiento y espacio de Kodi.", [
                ("Ver resumen general", build_general_report),
                ("Actualizar resumen", build_general_report),
            ])
            self._load_summary()
        elif control_id == 201:
            open_section_window("Complementos y paquetes", "Inventario y paquetes (solo lectura).", [
                ("Inventario de complementos instalados", build_installed_addons_report),
                ("Auditoria de paquetes ZIP", build_package_report),
                ("Ver datos de complementos (addon_data)", build_addon_data_report),
            ])
        elif control_id == 202:
            open_section_window("Archivos y almacenamiento", "Volumen, espacio de Kodi y desglose (solo lectura).", [
                ("Ver resumen de almacenamiento", build_storage_report),
                ("Ver detalle general (sistema + Kodi)", build_general_report),
                ("Revision de limpieza (solo lectura)", build_cleaning_review),
            ])
            self._load_summary()
        elif control_id == 203:
            open_section_window("Configuracion y recordatorios", "Ajustes y recordatorios del complemento.", [
                ("Abrir ajustes del complemento", open_settings_action),
                ("Ver estado de recordatorios", build_reminder_status_report),
            ], action_mode=True)
            self._load_summary()
        elif control_id == 204:
            open_section_window("Diagnostico", "Revision de carpetas/archivos de Kodi (solo lectura).", [
                ("Diagnostico de almacenamiento", build_diagnostic_report),
                ("Analisis general de mantenimiento", build_maintenance_preview_report),
                ("Ver errores de lectura", build_diagnostic_errors_report),
            ])
            self._load_summary()


class SectionWindow(xbmcgui.WindowXMLDialog):
    def __init__(self, *args, **kwargs):
        super(SectionWindow, self).__init__()
        self.title = kwargs.get("title", "Seccion")
        self.subtitle = kwargs.get("subtitle", "")
        self.options = kwargs.get("options", [])
        self.action_mode = kwargs.get("action_mode", False)

    def onInit(self):
        safe_set_label(self, 10, self.title)
        safe_set_label(self, 11, self.subtitle)
        self.list_control = self.getControl(300)
        self.list_control.reset()
        for label, _ in self.options:
            item = xbmcgui.ListItem(label=label)
            self.list_control.addItem(item)
        safe_set_text(self, 301, "Seleccione una opcion para ver el resultado aqui.")
        try:
            self.setFocusId(300)
        except Exception:
            pass

    def onAction(self, action):
        if action.getId() in (9, 10, 92, 216, 247, 257, 275, 61467, 61448):
            self.close()

    def onClick(self, control_id):
        if control_id == 400:
            self.close()
            return
        if control_id == 300:
            pos = self.list_control.getSelectedPosition()
            if pos < 0 or pos >= len(self.options):
                return
            label, func = self.options[pos]
            try:
                if self.action_mode:
                    result = func()
                    if isinstance(result, str) and result.strip():
                        safe_set_text(self, 301, result)
                    else:
                        safe_set_text(self, 301, "Accion ejecutada: {}".format(label))
                else:
                    safe_set_text(self, 301, "Cargando...\n\n{}".format(label))
                    result = func()
                    if not isinstance(result, str):
                        result = str(result)
                    safe_set_text(self, 301, result)
            except Exception as exc:
                safe_set_text(self, 301, "Error al ejecutar la opcion:\n{}".format(exc))


def open_section_window(title, subtitle, options, action_mode=False):
    w = SectionWindow("section.xml", addon.getAddonInfo("path"), "Default", "720p",
                      title=title, subtitle=subtitle, options=options, action_mode=action_mode)
    w.doModal()
    del w


def build_diagnostic_report():
    locations = [
        ("Paquetes de complementos", "special://home/addons/packages"),
        ("Temporales de complementos", "special://home/addons/temp"),
        ("Miniaturas", "special://userdata/Thumbnails"),
        ("Datos de complementos", "special://userdata/addon_data")
    ]

    results = []
    total_size = 0
    total_files = 0
    total_errors = 0
    addon_details = []

    for label, special_path in locations:
        path = xbmcvfs.translatePath(special_path)
        size, files, errors = scan_folder(path)
        results.append((label, path, size, files, errors))
        total_size += size
        total_files += files
        total_errors += errors
        if label == "Datos de complementos" and os.path.isdir(path):
            try:
                for name in os.listdir(path):
                    child = os.path.join(path, name)
                    if os.path.isdir(child) and not os.path.islink(child):
                        child_size, child_files, child_errors = scan_folder(child)
                        addon_details.append((name, child_size, child_files))
                        total_errors += child_errors
            except OSError:
                total_errors += 1

    addon_details.sort(key=lambda item: item[1], reverse=True)
    report = [
        "DIAGNOSTICO DE KODI (SOLO LECTURA)",
        "",
        "REVISION DE CARPETAS Y ARCHIVOS",
        "Ubicaciones analizadas: {}".format(len(results)),
        "Espacio total detectado: {}".format(format_size(total_size)),
        "Archivos revisados: {}".format(total_files),
        "Errores de lectura: {}".format(total_errors),
        "",
        "DESGLOSE"
    ]
    for label, path, size, files, errors in results:
        report.append("{}:".format(label))
        report.append("  Ruta: {}".format(path))
        report.append("  Tamano: {} | Archivos: {} | Errores: {}".format(format_size(size), files, errors))

    report.extend(["", "DATOS DE COMPLEMENTOS (TOP 15 POR TAMANO)"])
    if addon_details:
        for name, size, files in addon_details[:15]:
            report.append("- {} | {} | {} archivos".format(name, format_size(size), files))
    else:
        report.append("- No se encontraron datos de complementos.")
    report.extend([
        "",
        "IMPORTANTE",
        "Solo lectura: no se elimina, mueve ni modifica ningun archivo."
    ])
    return "\n".join(report)


def build_diagnostic_errors_report():
    locations = [
        ("Paquetes de complementos", "special://home/addons/packages"),
        ("Temporales de complementos", "special://home/addons/temp"),
        ("Miniaturas", "special://userdata/Thumbnails"),
        ("Datos de complementos", "special://userdata/addon_data")
    ]
    report = [
        "DIAGNOSTICO - ERRORES DE LECTURA",
        "",
        "Solo lectura. Se listan ubicaciones con errores de acceso/lectura.",
        ""
    ]
    any_error = False
    for label, special_path in locations:
        path = xbmcvfs.translatePath(special_path)
        size, files, errors = scan_folder(path)
        if errors > 0:
            any_error = True
            report.append("- {}: {} errores ({} archivos leidos, {})".format(
                label, errors, files, format_size(size)))
            report.append("  Ruta: {}".format(path))
    if not any_error:
        report.append("No se detectaron errores de lectura en las ubicaciones analizadas.")
    return "\n".join(report)


def build_package_report():
    addons_path = xbmcvfs.translatePath("special://home/addons")
    packages_path = os.path.join(addons_path, "packages")
    installed = {}
    dependencies = set()
    errors = 0
    try:
        for name in os.listdir(addons_path):
            folder = os.path.join(addons_path, name)
            if not os.path.isdir(folder) or os.path.islink(folder):
                continue
            manifest = os.path.join(folder, "addon.xml")
            if not os.path.isfile(manifest):
                continue
            result = read_manifest(manifest)
            if result:
                addon_id, version, imports = result
                installed[addon_id] = version
                dependencies.update(imports)
            else:
                errors += 1
    except OSError:
        return "No se pudo leer la carpeta de complementos."

    packages = []
    total_size = 0
    same_count = 0
    different_count = 0
    missing_count = 0

    if os.path.isdir(packages_path):
        for filename in os.listdir(packages_path):
            if not filename.lower().endswith(".zip"):
                continue
            filepath = os.path.join(packages_path, filename)
            if not os.path.isfile(filepath):
                continue
            try:
                size = os.path.getsize(filepath)
                total_size += size
                with zipfile.ZipFile(filepath, "r") as archive:
                    entries = [
                        entry for entry in archive.infolist()
                        if not entry.is_dir()
                        and entry.filename.rstrip("/").split("/")[-1] == "addon.xml"
                    ]
                    if not entries:
                        packages.append((filename, "Sin manifiesto", "-", size))
                        errors += 1
                        continue
                    entry = min(entries, key=lambda item: len(item.filename))
                    with archive.open(entry) as stream:
                        root = ET.parse(stream).getroot()
                addon_id = root.get("id")
                zip_version = root.get("version")
                if not addon_id:
                    packages.append((filename, "ID no identificado", "-", size))
                    errors += 1
                    continue
                if addon_id in installed:
                    installed_version = installed[addon_id]
                    if zip_version == installed_version:
                        status = "Misma version"
                        same_count += 1
                    else:
                        status = "Version distinta (respaldo)"
                        different_count += 1
                elif addon_id in dependencies:
                    installed_version = "No instalada"
                    status = "Dependencia declarada"
                    missing_count += 1
                else:
                    installed_version = "No instalada"
                    status = "No instalado; revisar"
                    missing_count += 1
                packages.append((addon_id, status, "{} / {}".format(zip_version, installed_version), size))
            except (OSError, zipfile.BadZipFile, ET.ParseError, KeyError):
                errors += 1
                packages.append((filename, "Error de lectura", "-", 0))

    report = [
        "AUDITORIA DE PAQUETES KODI",
        "",
        "RESUMEN",
        "Paquetes ZIP: {}".format(len(packages)),
        "Espacio ocupado: {}".format(format_size(total_size)),
        "Versiones coincidentes: {}".format(same_count),
        "Versiones diferentes: {}".format(different_count),
        "Complementos no instalados: {}".format(missing_count),
        "Errores de lectura: {}".format(errors),
        "",
        "DETALLE DE PAQUETES"
    ]
    for addon_id, status, versions, size in sorted(packages):
        report.append("{} | {}".format(addon_id, status))
        report.append("Versiones: {} | {}".format(versions, format_size(size)))
    report.extend([
        "",
        "CRITERIO DE SEGURIDAD",
        "Version distinta no significa que sea seguro borrar.",
        "Los paquetes se conservan como posibles respaldos.",
        "No se ha eliminado ni modificado ningun archivo."
    ])
    return "\n".join(report)


def build_maintenance_preview_report():
    ubicaciones = [
        ("Paquetes ZIP", "special://home/addons/packages"),
        ("Temporales", "special://home/addons/temp"),
        ("Miniaturas", "special://userdata/Thumbnails"),
        ("Datos de complementos", "special://userdata/addon_data")
    ]
    report = [
        "ANALISIS GENERAL DE MANTENIMIENTO",
        "",
        "Modo: solo lectura",
        "No se eliminara ni modificara ningun archivo.",
        ""
    ]
    total_general = 0
    archivos_general = 0
    errores_general = 0
    for nombre, ruta_especial in ubicaciones:
        ruta = xbmcvfs.translatePath(ruta_especial)
        try:
            espacio, archivos, errores = scan_folder(ruta)
        except Exception as exc:
            espacio, archivos, errores = 0, 0, 1
            report.extend([nombre, "Error: {}".format(exc), ""])
            errores_general += errores
            continue
        total_general += espacio
        archivos_general += archivos
        errores_general += errores
        report.extend([
            nombre.upper(),
            "Ruta: {}".format(ruta),
            "Archivos: {}".format(archivos),
            "Espacio ocupado: {}".format(format_size(espacio)),
            "Errores: {}".format(errores),
            ""
        ])
    report.extend([
        "RESUMEN GENERAL",
        "Archivos revisados: {}".format(archivos_general),
        "Espacio contabilizado: {}".format(format_size(total_general)),
        "Errores: {}".format(errores_general),
        "",
        "No se han ejecutado operaciones de limpieza.",
        "Los datos internos, bases de datos y caches se conservan."
    ])
    return "\n".join(report)


def build_storage_report():
    almacenamiento = get_storage_info()
    datos = get_kodi_data_info()
    report = [
        "ALMACENAMIENTO",
        "",
        "Solo lectura. No se modifica ningun archivo.",
        ""
    ]
    if "error" in almacenamiento:
        report.append("Volumen: no disponible ({})".format(almacenamiento["error"]))
    else:
        report.extend([
            "VOLUMEN (GLOBAL DEL SISTEMA)",
            "Ruta: {}".format(almacenamiento.get("ruta", "")),
            "Capacidad total: {}".format(format_size(almacenamiento["total"])),
            "Espacio ocupado: {}".format(format_size(almacenamiento["ocupado"])),
            "Espacio libre: {}".format(format_size(almacenamiento["libre"])),
            "Uso: {} %".format(almacenamiento["porcentaje"]),
            ""
        ])

    report.append("ESPACIO OCUPADO POR KODI (DIFERENCIADO)")
    if "error" in datos:
        report.append("No disponible: {}".format(datos["error"]))
    else:
        report.extend([
            "Espacio ocupado por Kodi (datos): {}".format(format_size(datos["tamano"])),
            "Archivos contabilizados: {}".format(datos["archivos"]),
            "Errores de lectura: {}".format(datos["errores"]),
            "Nota: incluido dentro del volumen; no se suma aparte.",
            ""
        ])

    report.append("DESGLOSE DE UBICACIONES ANALIZADAS")
    ubicaciones = [
        ("Paquetes ZIP", "special://home/addons/packages"),
        ("Temporales", "special://home/addons/temp"),
        ("Miniaturas", "special://userdata/Thumbnails"),
        ("Datos de complementos", "special://userdata/addon_data"),
        ("Base de datos de usuario", "special://userdata/Database")
    ]
    total = 0
    total_files = 0
    total_errors = 0
    for nombre, ruta_especial in ubicaciones:
        ruta = xbmcvfs.translatePath(ruta_especial)
        size, files, errors = scan_folder(ruta)
        total += size
        total_files += files
        total_errors += errors
        report.append("- {}: {} | {} archivos | errores: {}".format(nombre, format_size(size), files, errors))

    report.extend([
        "",
        "RESUMEN DESGLOSE",
        "Total analizado: {}".format(format_size(total)),
        "Archivos: {}".format(total_files),
        "Errores de lectura: {}".format(total_errors),
        "",
        "Espacio recuperable: pendiente de clasificacion tecnica segura.",
        "No se muestra ni se libera espacio en esta fase."
    ])
    return "\n".join(report)


def build_addon_data_report():
    ruta = xbmcvfs.translatePath("special://userdata/addon_data")
    tamano, archivos, errores = scan_folder(ruta)
    lineas = [
        "DATOS DE COMPLEMENTOS (ADDON_DATA)",
        "",
        "Ruta: {}".format(ruta),
        "Espacio ocupado: {}".format(format_size(tamano)),
        "Archivos: {}".format(archivos),
        "Errores de lectura: {}".format(errores),
        "",
        "DETALLE POR COMPLEMENTO (TOP 20)"
    ]
    detalles = []
    if os.path.isdir(ruta):
        try:
            for name in os.listdir(ruta):
                child = os.path.join(ruta, name)
                if os.path.isdir(child) and not os.path.islink(child):
                    c_size, c_files, c_err = scan_folder(child)
                    detalles.append((name, c_size, c_files, c_err))
                    errores += c_err
        except OSError:
            lineas.append("- No se pudo listar addon_data.")
    detalles.sort(key=lambda x: x[1], reverse=True)
    if detalles:
        for name, c_size, c_files, c_err in detalles[:20]:
            lineas.append("- {} | {} | {} archivos | errores: {}".format(
                name, format_size(c_size), c_files, c_err))
    else:
        lineas.append("- No se encontraron carpetas de datos.")
    lineas.extend(["", "Solo lectura. No se modifica ni elimina nada."])
    return "\n".join(lineas)


def build_installed_addons_report():
    addons_path = xbmcvfs.translatePath("special://home/addons")
    items = []
    errors = 0
    try:
        for name in os.listdir(addons_path):
            folder = os.path.join(addons_path, name)
            if not os.path.isdir(folder) or os.path.islink(folder):
                continue
            manifest = os.path.join(folder, "addon.xml")
            if not os.path.isfile(manifest):
                continue
            try:
                root = ET.parse(manifest).getroot()
                addon_id = root.get("id") or name
                version = root.get("version") or "-"
                addon_name = addon_id
                name_node = root.find("name")
                if name_node is not None and (name_node.text or "").strip():
                    addon_name = name_node.text.strip()
                else:
                    meta = root.find("extension[@point='xbmc.addon.metadata']")
                    if meta is not None:
                        n2 = meta.find("name")
                        if n2 is not None and (n2.text or "").strip():
                            addon_name = n2.text.strip()
                items.append((addon_name, addon_id, version))
            except (OSError, ET.ParseError):
                errors += 1
    except OSError:
        return "No se pudo leer la carpeta de complementos instalados."

    enabled = None
    disabled = None
    enabled_set = set()
    disabled_set = set()
    try:
        payload = {
            "jsonrpc": "2.0",
            "method": "Addons.GetAddons",
            "params": {"properties": ["name", "version", "enabled"]},
            "id": 1
        }
        response = xbmc.executeJSONRPC(json.dumps(payload))
        data = json.loads(response)
        addons = (data.get("result") or {}).get("addons") or []
        for item in addons:
            aid = item.get("addonid")
            if not aid:
                continue
            if item.get("enabled"):
                enabled_set.add(aid)
            else:
                disabled_set.add(aid)
        enabled = len(enabled_set)
        disabled = len(disabled_set)
    except Exception:
        pass

    report = [
        "COMPLEMENTOS INSTALADOS",
        "",
        "Inventario de solo lectura (no modifica ni actualiza complementos).",
        "Carpeta: {}".format(addons_path),
        "Detectados (carpetas con addon.xml): {}".format(len(items)),
    ]
    if enabled is not None:
        report.append("Estado (JSON-RPC): habilitados {} | deshabilitados {}".format(enabled, disabled))
    else:
        report.append("Estado habilitado/deshabilitado: no disponible por JSON-RPC en este contexto.")
    report.append("Errores de lectura de manifiestos: {}".format(errors))
    report.extend(["", "LISTA (nombre | id | version | estado)"])

    items.sort(key=lambda x: (x[0].lower(), x[1].lower()))
    for addon_name, addon_id, version in items:
        if addon_id in enabled_set:
            estado = "Habilitado"
        elif addon_id in disabled_set:
            estado = "Deshabilitado"
        else:
            estado = "Estado no disponible"
        report.append("- {} | {} | {} | {}".format(addon_name, addon_id, version, estado))

    report.extend(["", "No se ha modificado ningun complemento."])
    return "\n".join(report)


def open_settings_action():
    addon.openSettings()
    return build_reminder_status_report()


def build_reminder_status_report():
    try:
        activo = addon.getSettingBool("recordatorio_activo")
    except Exception:
        activo = addon.getSetting("recordatorio_activo") == "true"
    intervalo = addon.getSetting("intervalo_dias") or "7"
    estado = "Activados" if activo else "Desactivados"
    return "Recordatorios: {}\nIntervalo: {} dias\n\nLos cambios se realizan desde Ajustes del complemento.".format(
        estado, intervalo
    )



def menu_informacion_general():
    while True:
        opcion = dialog.select(
            "Informacion general",
            [
                "Ver resumen general (sistema, RAM, almacenamiento y Kodi)",
                "Actualizar y ver resumen",
                "Volver"
            ]
        )
        if opcion == 0:
            run_general_info()
        elif opcion == 1:
            run_general_info()
        else:
            break


def menu_diagnostico():
    while True:
        opcion = dialog.select(
            "Diagnostico",
            [
                "Diagnostico de almacenamiento",
                "Analisis general de mantenimiento (solo lectura)",
                "Ver errores de lectura",
                "Volver"
            ]
        )
        if opcion == 0:
            run_diagnostic()
        elif opcion == 1:
            run_maintenance_preview()
        elif opcion == 2:
            xbmcgui.Dialog().textviewer("Diagnostico - Errores", build_diagnostic_errors_report())
        else:
            break


def menu_complementos():
    while True:
        opcion = dialog.select(
            "Complementos",
            [
                "Inventario de complementos instalados",
                "Auditoria de paquetes ZIP",
                "Ver datos de complementos (addon_data)",
                "Volver"
            ]
        )
        if opcion == 0:
            xbmcgui.Dialog().textviewer("Complementos instalados", build_installed_addons_report())
        elif opcion == 1:
            run_package_diagnostic()
        elif opcion == 2:
            xbmcgui.Dialog().textviewer("Datos de complementos", build_addon_data_report())
        else:
            break


def menu_almacenamiento():
    while True:
        opcion = dialog.select(
            "Almacenamiento",
            [
                "Ver resumen de almacenamiento",
                "Ver detalle general (sistema + Kodi)",
                "Revision de limpieza (solo lectura)",
                "Volver"
            ]
        )
        if opcion == 0:
            xbmcgui.Dialog().textviewer("Almacenamiento", build_storage_report())
        elif opcion == 1:
            run_general_info()
        elif opcion == 2:
            resultado = build_cleaning_review()
            xbmcgui.Dialog().textviewer("Revision de limpieza", resultado)
        else:
            break


def menu_configuracion():
    while True:
        opcion = dialog.select(
            "Configuracion",
            [
                "Abrir ajustes del complemento",
                "Ver estado de recordatorios",
                "Volver"
            ]
        )
        if opcion == 0:
            addon.openSettings()
        elif opcion == 1:
            xbmcgui.Dialog().ok("Configuracion", build_reminder_status_report())
        else:
            break


def main_menu():
    while True:
        resumen = show_main_summary()
        opcion = dialog.select(
            "Mantenimiento Kodi",
            [
                "[B]LIMPIAR[/B] - Revision segura",
                "Resumen: " + resumen,
                "Informacion general",
                "Diagnostico",
                "Complementos",
                "Almacenamiento",
                "Configuracion",
                "Salir"
            ],
            preselect=0
        )

        if opcion == 0:
            run_cleaning_flow()
        elif opcion == 1:
            xbmcgui.Dialog().ok("Mantenimiento Kodi", resumen)
        elif opcion == 2:
            menu_informacion_general()
        elif opcion == 3:
            menu_diagnostico()
        elif opcion == 4:
            menu_complementos()
        elif opcion == 5:
            menu_almacenamiento()
        elif opcion == 6:
            menu_configuracion()
        else:
            break


def open_gui():
    try:
        w = MainWindow("main.xml", addon.getAddonInfo("path"), "Default", "720p")
        w.doModal()
        del w
    except Exception as exc:
        xbmc.log("[Mantenimiento Kodi] Error cargando GUI, usando modo clasico: {}".format(exc), xbmc.LOGERROR)
        main_menu()


if __name__ == "__main__":
    open_gui()
