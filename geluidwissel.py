"""Merkt het als in Windows een andere standaard-geluidsuitgang gekozen wordt (bijv. een
bluetooth-koptelefoon die verbonden wordt terwijl EasyDX al draait).

EasyDX opent de geluidsuitgang één keer bij het starten. Andere programma's schakelen vanzelf mee
als je een koptelefoon verbindt, EasyDX deed dat niet (vraag in de Facebookgroep, 22 dec 2026).
Nu kijkt de audio-bewaker elke 3 s naar de standaarduitgang van Windows; is die veranderd, dan gaat
het geluid mee.

Alleen Windows: via de Windows-audio-API (MMDevice, met ctypes, geen extra pakketten).
Lukt dat niet (ander systeem, oude Windows), dan geeft standaard_id() None en verandert er niets.
"""
import ctypes
import sys

_E_RENDER, _E_CONSOLE = 0, 0                    # afspelen, rol 'standaard'
_CLSCTX_ALL = 23
_CLSID = "{BCDE0395-E52F-467C-8E3D-C4579291692E}"   # MMDeviceEnumerator
_IID = "{A95664D2-9614-4F35-A746-DE8DB63617E6}"     # IMMDeviceEnumerator

_klaar = set()                                  # threads waarin COM al gestart is


class _GUID(ctypes.Structure):
    _fields_ = [("a", ctypes.c_ulong), ("b", ctypes.c_ushort), ("c", ctypes.c_ushort),
                ("d", ctypes.c_ubyte * 8)]


def _methode(obj, nr, *argtypes):
    """Functie nr uit de vtable van een COM-object (eerste argument = het object zelf)."""
    vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    proto = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *argtypes)
    return proto(vtbl[nr])


def _los(obj):
    if obj:
        try:
            ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(
                ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0][2])(obj)   # Release
        except Exception:  # noqa: BLE001
            pass


def standaard_id():
    """Kenmerk (tekst) van de standaard-geluidsuitgang van Windows, of None."""
    if sys.platform != "win32":
        return None
    import threading
    ole32 = ctypes.OleDLL("ole32")
    tid = threading.get_ident()
    if tid not in _klaar:
        try:
            ole32.CoInitializeEx(None, 0)       # COINIT_MULTITHREADED
        except OSError:
            pass                                # al gestart in deze thread: ook goed
        _klaar.add(tid)
    clsid, iid = _GUID(), _GUID()
    ole32.CLSIDFromString(ctypes.c_wchar_p(_CLSID), ctypes.byref(clsid))
    ole32.CLSIDFromString(ctypes.c_wchar_p(_IID), ctypes.byref(iid))
    enum, dev, pid = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_wchar_p()
    try:
        ole32.CoCreateInstance(ctypes.byref(clsid), None, _CLSCTX_ALL, ctypes.byref(iid), ctypes.byref(enum))
        # IMMDeviceEnumerator::GetDefaultAudioEndpoint (nr 4)
        _methode(enum, 4, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))(
            enum, _E_RENDER, _E_CONSOLE, ctypes.byref(dev))
        # IMMDevice::GetId (nr 5)
        _methode(dev, 5, ctypes.POINTER(ctypes.c_wchar_p))(dev, ctypes.byref(pid))
        uit = pid.value
        ctypes.windll.ole32.CoTaskMemFree(pid)      # (geeft niets terug: niet via OleDLL)
        return uit
    except OSError:
        return None                             # bijv. geen enkele uitgang aangesloten
    finally:
        _los(dev)
        _los(enum)


def herstart_geluidslaag():
    """Laat de geluidsbibliotheek (PortAudio) de apparaten opnieuw opzoeken, zodat een net
    verbonden koptelefoon ook in de lijst staat. Alle open geluidsstromen moeten al dicht zijn."""
    try:
        import sounddevice as sd
        if hasattr(sd, "_terminate") and hasattr(sd, "_initialize"):
            sd._terminate()
            sd._initialize()
    except Exception as e:  # noqa: BLE001
        print("Geluid opnieuw opzoeken:", e)
