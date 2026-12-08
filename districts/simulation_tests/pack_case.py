# coding=utf-8
"""Write a built network model as a simulation test case: a packed IDA document (7z, like IDA's 'save packed')
named after the case, e.g. <cases>\\combined systems\\secondary_network.idm. Used by test/test_templates.py
(--write-sim-cases); standalone:

    python-qgis.bat pack_case.py <network_1.idm> <case.idm> <path IDA Districts> [<case with the footprint>]

Calculation period of an existing case (no IDA needed, the footprint stays):

    python-qgis.bat pack_case.py --period <case.idm> 2026-01-01 2027-01-01 <path IDA Districts>

IDA saves the model under the case name (save-document renames the document, its .idc files and its folder);
IDA's own 7za then packs <case>.idm, <case>.idc, <case>.#f.idc and the folder <case> into <case>.idm. IDA opens such
a file like a packed document and keeps it packed when it saves it (the simulation tests simulate a copy).
The model is written as built, without results: the simulation tests simulate it and compare the footprint with
<case>.reference.json (run them with --update-references after writing a case).

Footprint: IDA writes footprint.txt (the values the simulation tests compare) from the macro 'footprint' of the
model. The build does not create it, it is wired by hand in IDA (mean values of plant and results-macro signals).
The footprint of the case being replaced (or of the given donor case) is carried over into the new model; every
(:SYSTEM "<macro>" "<component>" ...) it reads must exist in the new model, otherwise write_case reports it as missing
(wire the footprint again in IDA). Without a footprint the case is written without one (to be added in IDA).

The IDA part runs in its own process (idaapi2.dll holds one IDA connection per process, see run_simulation.py).
"""
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

REFERENCE_SUFFIX = ".reference.json"
FOOTPRINT = "footprint"
FOOTPRINT_FILES = (FOOTPRINT + ".idm", FOOTPRINT + ".idc")
# (:SYSTEM "Energy_plant_1" "PMT2mux_7_1_6_2" |T_var|) or (:SYSTEM "Pipebundle_7" |TOut|)
SYSTEM_REF = re.compile(r'\(:SYSTEM "([^"]+)"(?: "([^"]+)")?')
FOOTPRINT_OBJECT = '((MACRO-OBJECT :N "footprint" :T DISTRICTS-MACRO :ETM 0))'
FOOTPRINT_FRAME = ('(EQUATION-FRAME :AT ((314 144)) :R (20 20) :ICON "sys:eo.ids" :SLOT ("footprint") '
                   ':NAME "footprint" :DATA MACRO-OBJECT) ')


def seven_zip(path_districts):
    for name in ("7za.exe", "7za_64.exe"):
        exe = os.path.join(path_districts, "bin", name)
        if os.path.exists(exe):
            return exe
    raise FileNotFoundError("7za.exe not found in {}".format(os.path.join(path_districts, "bin")))


def read_text(path):
    with open(path, encoding="utf-8-sig", errors="replace", newline="") as f:
        return f.read()


def write_text(path, text):
    # IDA writes its files with a BOM
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        f.write(text)


def extract_footprint(case_file, target, path_districts, timeout=1800):
    """footprint.idm/.idc of the packed case <case_file> into the folder <target>; True if the case has one"""
    if not case_file or not os.path.exists(case_file):
        return False
    case = os.path.splitext(os.path.basename(case_file))[0]
    os.makedirs(target, exist_ok=True)
    subprocess.run([seven_zip(path_districts), "e", "-y", "-o" + target, case_file]  # nosec B603
                   + ["{}\\{}".format(case, name) for name in FOOTPRINT_FILES],
                   capture_output=True, check=False, timeout=timeout)
    return all(os.path.exists(os.path.join(target, name)) for name in FOOTPRINT_FILES)


def macro_file(model_dir, name):
    """<model_dir>\\<name>.idm, case-insensitive (Energy_plant_1 -> energy_plant_1.idm)"""
    wanted = (name + ".idm").lower()
    for entry in os.listdir(model_dir):
        if entry.lower() == wanted:
            return os.path.join(model_dir, entry)
    return None


def has_object(text, name):
    return ':N "{}"'.format(name) in text or ":N |{}|".format(name) in text


def missing_references(document, footprint_idm):
    """the (:SYSTEM ...) objects the footprint reads that the model <document> (.idm, its folder next to it) lacks"""
    model_dir = os.path.splitext(document)[0]
    top = None
    missing = []
    for macro, component in sorted(set(SYSTEM_REF.findall(read_text(footprint_idm)))):
        if component:
            path = macro_file(model_dir, macro)
            if path is None:
                missing.append("{} (no macro {})".format("/".join((macro, component)), macro))
            elif not has_object(read_text(path), component):
                missing.append("{}/{}".format(macro, component))
        else:
            top = read_text(document) if top is None else top
            if not has_object(top, macro):
                missing.append(macro)
    return missing


def add_footprint(document, source):
    """copy footprint.idm/.idc of the folder <source> into the model <document> and add the macro object to it"""
    model_dir = os.path.splitext(document)[0]
    for name in FOOTPRINT_FILES:
        shutil.copyfile(os.path.join(source, name), os.path.join(model_dir, name))

    text = read_text(document)
    if '(MACRO-OBJECT :N "footprint"' not in text:
        nl = "\r\n" if "\r\n" in text else "\n"
        match = re.search(r"^\(CONNECTIONS", text, re.MULTILINE)
        at = match.start() if match else len(text.rstrip()) + 1
        text = text[:at].rstrip("\r\n") + nl + FOOTPRINT_OBJECT + nl + text[at:]
        write_text(document, text)

    form = os.path.splitext(document)[0] + ".idc"
    if os.path.exists(form):
        text = read_text(form)
        if ':SLOT ("footprint")' not in text:
            nl = "\r\n" if "\r\n" in text else "\n"
            header = text.find(nl, text.find("(DOCUMENT-HEADER"))
            at = header + len(nl) if header >= 0 else len(text)
            write_text(form, text[:at] + FOOTPRINT_FRAME + nl + text[at:])


NTP_EPOCH = datetime.datetime(1900, 1, 1)
# FROM-TIME and TO-TIME of the calculation phase (FROM-TIME may carry more, e.g. ':IE 3.9762144E9')
CALCULATION_PHASE = re.compile(r"(\(\(SIMULATION_PHASE :N CALCULATION-PHASE\)(?:(?!\(\(SIMULATION_PHASE).)*?)"
                               r"\(:PAR :N FROM-TIME :V [^)]*\)(.*?)\(:PAR :N TO-TIME :V [^)]*\)", re.DOTALL)


def ntp_seconds(day):
    """'2026-01-01' -> seconds since 1900-01-01, IDA's time of FROM-TIME/TO-TIME"""
    return int((datetime.datetime.strptime(day, "%Y-%m-%d") - NTP_EPOCH).total_seconds())


def set_calculation_period(text, start, end):
    """the model text <text> with the calculation phase from <start> to <end> ('YYYY-MM-DD'); the start-up phase
    (one periodic day before the calculation) and the other settings are kept"""
    new, count = CALCULATION_PHASE.subn(lambda m: "{}(:PAR :N FROM-TIME :V {}){}(:PAR :N TO-TIME :V {})".format(
        m.group(1), ntp_seconds(start), m.group(2), ntp_seconds(end)), text, count=1)
    if not count:
        raise ValueError("no CALCULATION-PHASE with FROM-TIME and TO-TIME in the model")
    return new


def set_case_period(case_file, start, end, path_districts, timeout=1800):
    """set the calculation period of the packed case <case_file> (without IDA; the footprint and everything else
    stay as they are). The reference values no longer fit: they are kept as <case>.reference.json.bak.
    Returns the backup or None."""
    case_file = os.path.abspath(case_file)
    case = os.path.splitext(os.path.basename(case_file))[0]
    work = tempfile.mkdtemp(prefix="districts_case_")
    try:
        unpacked = os.path.join(work, "case")
        subprocess.run([seven_zip(path_districts), "x", "-y", "-o" + unpacked, case_file],  # nosec B603
                       capture_output=True, check=True, timeout=timeout)
        document = os.path.join(unpacked, case + ".idm")
        write_text(document, set_calculation_period(read_text(document), start, end))
        packed = os.path.join(work, case + ".idm")
        members = sorted(os.listdir(unpacked))
        subprocess.run([seven_zip(path_districts), "a", "-t7z", "-bd", packed] + members, cwd=unpacked,  # nosec B603
                       capture_output=True, check=True, timeout=timeout)
        backup = None
        reference = case_file[:-4] + REFERENCE_SUFFIX
        if os.path.exists(reference):
            backup = reference + ".bak"
            os.replace(reference, backup)
        shutil.copyfile(packed, case_file + ".part")
        os.replace(case_file + ".part", case_file)
        return backup
    finally:
        shutil.rmtree(work, ignore_errors=True)


def write_case(model, case_file, path_districts, footprint_from=None, period=None, timeout=3600):
    """Pack the built model <model> (network_<n>.idm of a version) as <case_file>.

    footprint_from: packed case whose footprint is used if <case_file> does not exist yet or has none.
    period: ('YYYY-MM-DD', 'YYYY-MM-DD') calculation period of the case; None: as built.
    The reference values of an earlier case of this name no longer fit the new model: they are kept as
    <case>.reference.json.bak.
    Returns {'backup': path or None, 'footprint': case the footprint comes from or None,
    'missing': footprint references the new model lacks}."""
    case_file = os.path.abspath(case_file)
    case = os.path.splitext(os.path.basename(case_file))[0]
    info: dict = {"backup": None, "footprint": None, "missing": []}
    work = tempfile.mkdtemp(prefix="districts_case_")
    try:
        # the footprint before the case is overwritten
        footprint_dir = os.path.join(work, "_footprint")
        for source in (case_file, footprint_from):
            if source and extract_footprint(source, footprint_dir, path_districts, timeout):
                info["footprint"] = source
                break

        saved = os.path.join(work, "model")
        os.makedirs(saved)
        result_file = os.path.join(work, "result.json")
        log_file = os.path.join(work, "pack.log")
        cmd = [sys.executable, os.path.abspath(__file__), "--save-as", model, os.path.join(saved, case + ".idm"),
               path_districts, result_file]
        with open(log_file, "w") as log:
            subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, timeout=timeout, check=False)  # nosec B603
        result = {}
        if os.path.exists(result_file):
            with open(result_file) as f:
                result = json.load(f)
        if not result.get("saved"):
            with open(log_file, errors="replace") as log:
                raise RuntimeError("IDA did not save {} as {}: {}\n{}".format(
                    model, case, "\n".join(result.get("errors", [])), log.read()[-3000:]))

        document = os.path.join(saved, case + ".idm")
        if period:
            write_text(document, set_calculation_period(read_text(document), *period))
        if info["footprint"]:
            add_footprint(document, footprint_dir)
            info["missing"] = missing_references(document, os.path.join(footprint_dir, FOOTPRINT + ".idm"))

        packed = os.path.join(work, "packed", case + ".idm")
        os.makedirs(os.path.dirname(packed))
        members = [m for m in (case + ".idm", case + ".idc", case + ".#f.idc", case) if os.path.exists(os.path.join(saved, m))]
        subprocess.run([seven_zip(path_districts), "a", "-t7z", "-bd", packed] + members, cwd=saved,  # nosec B603
                       capture_output=True, check=True, timeout=timeout)

        os.makedirs(os.path.dirname(case_file), exist_ok=True)
        reference = case_file[:-4] + REFERENCE_SUFFIX
        if os.path.exists(reference):
            info["backup"] = reference + ".bak"
            os.replace(reference, info["backup"])
        shutil.copyfile(packed, case_file + ".part")
        os.replace(case_file + ".part", case_file)
        return info
    finally:
        shutil.rmtree(work, ignore_errors=True)


ERROR_DIALOG = "IDA ESBO Error reporting"


def error_dialog_texts(pid):
    """texts of IDA's error dialogs of the process <pid> (hidden IDA: nobody can close them, the API call waits)"""
    import win32gui
    import win32process
    texts = []

    def window(h, _):
        if win32process.GetWindowThreadProcessId(h)[1] == pid and win32gui.GetWindowText(h) == ERROR_DIALOG:
            children = []

            def child(c, _):
                children.append(win32gui.GetWindowText(c))
                return True
            win32gui.EnumChildWindows(h, child, None)
            texts.append(next((t for t in children if t.startswith("Error")), ERROR_DIALOG))
        return True
    win32gui.EnumWindows(window, None)
    return texts


def watch_error_dialogs(util, result, interval=2.0):
    """thread: an error dialog of the hidden IDA ends it (the waiting API call then returns) and is reported"""
    import threading
    import win32process

    def watch():
        while not util.process_ended():
            try:
                texts = error_dialog_texts(int(util.pid))
            except Exception:
                texts = []
            for _ in range(10):  # the dialog's message is filled in after its window appears
                if not texts or not all(t == ERROR_DIALOG for t in texts):
                    break
                time.sleep(interval)
                texts = error_dialog_texts(int(util.pid)) or texts
            if texts:
                result["errors"].append("IDA Districts: {}".format("; ".join(texts)))
                win32process.TerminateProcess(util.process_handle, 1)
                return
            time.sleep(interval)
    threading.Thread(target=watch, daemon=True).start()


def save_as(model, target, path_districts, result_file):
    """IDA part (own process): open <model> and save it as <target> (unpacked, renamed)"""
    result: dict = {"saved": False, "errors": []}
    start = time.time()
    util, doc = None, {}
    try:
        plugin_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        sys.path.insert(0, os.path.dirname(plugin_dir))
        from qgis.core import QgsApplication
        app = QgsApplication([], False)
        app.initQgis()
        from districts.utility_functions.util import Util_api

        util = Util_api(plugin_dir, {"pathDistricts": os.path.join(path_districts, "")}, hidden=True)
        watch_error_dialogs(util, result)
        doc = util.open_document(model)
        script = '((save-document [@ :SYSTEM] "{}" nil))'.format(target.replace("\\", "\\\\"))
        util.call_ida_api_function(util.ida_lib.runIDAScript, doc, script.encode("utf-8"))
        result["saved"] = os.path.exists(target)
    except Exception:
        result["errors"].append(traceback.format_exc())
    finally:
        if util is not None:
            try:
                util.exit_ida(doc)
            except Exception:
                result["errors"].append(traceback.format_exc())
    result["duration_s"] = round(time.time() - start, 1)
    with open(result_file, "w") as f:
        json.dump(result, f, indent=1)


if __name__ == "__main__":
    if sys.argv[1] == "--save-as":
        save_as(*sys.argv[2:6])
    elif sys.argv[1] == "--period":
        # --period <case.idm> <from YYYY-MM-DD> <to YYYY-MM-DD> <path IDA Districts>
        backup = set_case_period(*sys.argv[2:6])
        print("period of {} set to {} - {} (old reference values: {})".format(*sys.argv[2:5], backup), flush=True)
    else:
        info = write_case(*sys.argv[1:5])
        print("written: {}\n{}".format(sys.argv[2], json.dumps(info, indent=1)), flush=True)
    os._exit(0)
