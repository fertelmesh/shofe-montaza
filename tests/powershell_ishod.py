"""M27.1c: što Shofeova skripta RAZUMIJE iz argumenata (ne samo koje argumente dobije).

  python tests/powershell_ishod.py <put do skripte> [argumenti…]

Pokrene pravu skriptu (`runpy`, kao `python skripta.py …`), ali stane čim argparse pročita argumente: u datoteku
iz `SHOFE_ODJEK_IZLAZ` zapiše {"argv": [...], "ishod": {...}} i izađe, pa skripta ništa ne izvrši.
  ishod = {"ns": {…}}             što je argparse pročitao (nakon `ljuska`: spojeni JSON, prazan --potpis …)
          {"greska": "poruka"}    argparse / ljuska odbije naredbu (npr. tekst raspolovljen na „ ”)
          {"izlaz": kod}          skripta izašla prije čitanja argumenata
          {"bez_argparsea": …}    skripta čita sys.argv sama i pala na nepostojećem projektu (usporedi argv)
Tako `tests/powershell_proba.py` uspoređuje bash i PowerShell po onome što bi skripta stvarno napravila.

Paketi koji fale (CI posao na Windowsu nema numpy, opencv …) zamijene se praznim modulom: skripta se samo učita
do argparsea, ništa se ne računa.
"""
import argparse
import importlib.abc
import importlib.machinery
import json
import os
import runpy
import sys
import types

ZAMJENJIVI = {"numpy", "cv2", "PIL", "faster_whisper", "sherpa_onnx", "onnx_asr", "onnxruntime", "onnx", "lxml",
              "ctranslate2", "av", "soundfile", "huggingface_hub", "fontTools", "scipy", "torch"}


class _Nista:
    """Vrijednost iz zamijenjenog paketa: može se pozvati, imati atribute, nasljeđivati — ne radi ništa."""

    def __init__(self, *a, **k):
        pass

    def __call__(self, *a, **k):
        return _Nista()

    def __getattr__(self, ime):
        if ime.startswith("__") and ime.endswith("__"):
            raise AttributeError(ime)
        return _Nista()

    def __mro_entries__(self, bases):
        return (object,)

    def __iter__(self):
        return iter(())

    def __bool__(self):
        return False


class _Modul(types.ModuleType):
    def __getattr__(self, ime):
        if ime.startswith("__") and ime.endswith("__"):
            raise AttributeError(ime)
        return _Nista()


class _Zamjena(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """Zadnji u sys.meta_path: javi se samo kad pravi paket nije instaliran."""

    def find_spec(self, ime, put=None, cilj=None):
        if ime.split(".")[0] in ZAMJENJIVI:
            return importlib.machinery.ModuleSpec(ime, self, is_package=True)
        return None

    def create_module(self, spec):
        m = _Modul(spec.name)
        m.__path__ = []
        return m

    def exec_module(self, modul):
        pass


def _json(v):
    if callable(v):
        return getattr(v, "__name__", type(v).__name__)
    return str(v)


def _zapisi(izlaz, argv, ishod):
    with open(izlaz, "w", encoding="utf-8") as f:
        f.write(json.dumps({"argv": argv, "ishod": ishod}, ensure_ascii=False, default=_json))
    sys.stdout.flush()
    os._exit(0)


def _ishod(ns, visak):
    """Namespace → ishod. Podaci grafike (--varijable / --var) kako ih skripta zatim pročita (ljuska.varijable):
    ispravan JSON iz basha i oblik bez navodnika iz PowerShella 5.1 tada su isti ishod."""
    d = dict(vars(ns))
    if isinstance(d.get("varijable"), str) or d.get("var"):
        import ljuska
        try:
            d["varijable"], _ = ljuska.varijable(d.pop("varijable", None), d.pop("var", None))
        except ValueError as ex:
            return {"greska": str(ex)}
    return {"ns": d, "visak": visak}


def main():
    izlaz = os.environ["SHOFE_ODJEK_IZLAZ"]
    skripta, argv = os.path.abspath(sys.argv[1]), sys.argv[2:]
    sys.meta_path.append(_Zamjena())
    P = argparse.ArgumentParser
    izvorni_pk, izvorni_pa = P.parse_known_args, P.parse_args
    stanje = {"dubina": 0, "parse_args": False}

    def parse_args(self, args=None, namespace=None):
        if stanje["dubina"] == 0:
            stanje["parse_args"] = True
        return izvorni_pa(self, args, namespace)

    def parse_known_args(self, args=None, namespace=None):
        stanje["dubina"] += 1
        try:
            ns, visak = izvorni_pk(self, args, namespace)
        finally:
            stanje["dubina"] -= 1
        if stanje["dubina"] == 0 and not (visak and stanje["parse_args"]):
            _zapisi(izlaz, argv, _ishod(ns, visak))
        return ns, visak

    def error(self, message):
        _zapisi(izlaz, argv, {"greska": message})

    # prije uvoza skripte: ljuska.ugradi() (common.py) omota upravo ove funkcije, pa njegova provjera ide prva
    P.parse_args, P.parse_known_args, P.error = parse_args, parse_known_args, error
    sys.argv = [skripta, *argv]
    sys.path.insert(0, os.path.dirname(skripta))
    try:
        runpy.run_path(skripta, run_name="__main__")
    except SystemExit as ex:
        _zapisi(izlaz, argv, {"izlaz": ex.code if isinstance(ex.code, int) or ex.code is None else str(ex.code)})
    except Exception as ex:   # skripta bez argparsea (sys.argv ručno) radi dalje i padne na projektu X
        _zapisi(izlaz, argv, {"bez_argparsea": type(ex).__name__})
    _zapisi(izlaz, argv, {"izlaz": None})


if __name__ == "__main__":
    main()
