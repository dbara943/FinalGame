"""Most Steamworks dla Island Defenders (opcjonalna integracja Steam).

Zasada nadrzedna: gra MUSI dzialac w pelni bez Steam. Jesli pakiet
`steamworks` (SteamworksPy) jest niedostepny, Steam nie dziala albo
inicjalizacja sie nie powiedzie, kazda funkcja tego modulu jest
bezpiecznym no-opem i nigdy nie rzuca wyjatku do gry.

API name osiagniecia na Steam == lokalne id z achievements.ACHIEVEMENTS (1:1).

Uzycie:
    import steam_bridge
    steam_bridge.init()                    # leniwie, raz; moze przyjac app_id
    steam_bridge.unlock("first_blood")     # SetAchievement + StoreStats
    steam_bridge.fetch_unlocked([...ids])  # zbior odblokowanych po stronie Steam
    steam_bridge.run_callbacks()           # pompowanie callbackow Steam

App ID: gra nie ma jeszcze App ID (Steamworks nieoplacone). Gdy powstanie,
buildy Steam beda inicjalizowane przez Steam z wlascicielem konta; do testow
developerskich wystarczy plik steam_appid.txt w katalogu gry (Steam API samo
go czyta) - patrz steam_appid.txt.example. Plik ten NIE trafia do buildow
release.

Wspierane ksztalty API pakietu `steamworks` (wykrywane automatycznie):
  A) pakiet PyPI `steamworks` (klasa STEAMWORKS, .initialize(), .UserStats),
  B) SteamworksPy 2x2Games (statyczne klasy Steam / SteamUserStats).
"""

import os

_state = {
    "tried": False,       # czy probowano juz inicjalizacji (robimy to raz)
    "available": False,   # czy Steam dziala i mozna wolac API
    "adapter": None,      # aktywny adapter API albo None
    "app_id": None,
}


def _game_dir():
    return os.path.dirname(os.path.abspath(__file__))


def _read_appid_file():
    """Czyta App ID z steam_appid.txt (tylko testy developerskie)."""
    try:
        path = os.path.join(_game_dir(), "steam_appid.txt")
        if os.path.exists(path):
            with open(path) as f:
                txt = f.read().strip()
            return int(txt) if txt.isdigit() else None
    except Exception:
        pass
    return None


# ---------------------------------------------------------------------------
# Adaptery API (duck-typing; kazde wolanie owieniete w try/except przez most)
# ---------------------------------------------------------------------------

class _AdapterInstance:
    """Ksztalt A: pakiet `steamworks` z klasa STEAMWORKS (instancja)."""

    def __init__(self, instance):
        self._inst = instance
        stats = getattr(instance, "UserStats", None)
        if stats is None:
            stats = getattr(instance, "user_stats", None)
        self._stats = stats

    def initialize(self):
        result = self._inst.initialize()
        return True if result is None else bool(result)

    def request_current_stats(self):
        fn = getattr(self._stats, "RequestCurrentStats", None)
        if fn is not None:
            fn()

    def set_achievement(self, api_name):
        self._stats.SetAchievement(api_name)

    def get_achievement(self, api_name):
        return bool(self._stats.GetAchievement(api_name))

    def store_stats(self):
        self._stats.StoreStats()

    def run_callbacks(self):
        fn = getattr(self._inst, "run_callbacks", None)
        if fn is not None:
            fn()


class _AdapterStatic:
    """Ksztalt B: SteamworksPy (statyczne klasy Steam / SteamUserStats)."""

    def __init__(self, module):
        self._steam = module.Steam
        self._stats = module.SteamUserStats

    def initialize(self):
        try:
            result = self._steam.Init()
        except TypeError:
            result = self._steam.Init(_game_dir())
        loaded = getattr(self._steam, "isSteamLoaded", None)
        if callable(loaded):
            return bool(loaded())
        return True if result is None else bool(result)

    def request_current_stats(self):
        fn = getattr(self._stats, "RequestCurrentStats", None)
        if fn is not None:
            fn()

    def set_achievement(self, api_name):
        self._stats.SetAchievement(api_name)

    def get_achievement(self, api_name):
        return bool(self._stats.GetAchievement(api_name))

    def store_stats(self):
        self._stats.StoreStats()

    def run_callbacks(self):
        fn = getattr(self._steam, "RunCallbacks", None)
        if fn is not None:
            fn()


def _build_adapter(module):
    cls = getattr(module, "STEAMWORKS", None)
    if cls is not None:
        return _AdapterInstance(cls())
    if hasattr(module, "Steam") and hasattr(module, "SteamUserStats"):
        return _AdapterStatic(module)
    return None


# ---------------------------------------------------------------------------
# API publiczne mostu (nigdy nie rzuca)
# ---------------------------------------------------------------------------

def init(app_id=None):
    """Leniwa, jednorazowa inicjalizacja Steam. Zwraca True jesli Steam dziala.

    app_id: opcjonalnie jawne App ID; bez niego uzywany jest steam_appid.txt
    z katalogu gry (tryb developerski), a w buildzie Steam samo srodowisko
    Steam dostarcza wlasciwe App ID.
    """
    if _state["tried"]:
        return _state["available"]
    _state["tried"] = True
    try:
        if app_id is None:
            app_id = _read_appid_file()
        _state["app_id"] = app_id
        if app_id is not None:
            # SteamAPI respektuje te zmienne przy inicjalizacji (dev/testy).
            os.environ.setdefault("SteamAppId", str(app_id))
            os.environ.setdefault("SteamGameId", str(app_id))
        import steamworks  # import leniwy: brak pakietu = brak Steam, nie blad
        adapter = _build_adapter(steamworks)
        if adapter is None:
            return False
        if not adapter.initialize():
            return False
        try:
            adapter.request_current_stats()
        except Exception:
            pass
        _state["adapter"] = adapter
        _state["available"] = True
    except Exception:
        _state["adapter"] = None
        _state["available"] = False
    return _state["available"]


def is_available():
    """Czy Steam jest zainicjalizowany i dostepny w tej sesji."""
    return bool(_state["available"] and _state["adapter"] is not None)


def unlock(api_name):
    """Odblokowuje osiagniecie na Steam (SetAchievement + StoreStats).

    No-op bez Steam. Zwraca True tylko gdy faktycznie wyslano do Steam.
    """
    try:
        if not is_available() and not init():
            return False
        _state["adapter"].set_achievement(api_name)
        _state["adapter"].store_stats()
        return True
    except Exception:
        return False


def fetch_unlocked(api_names=None):
    """Zbior API names odblokowanych na Steam sposrod `api_names`.

    GetAchievement dziala per-nazwa, wiec bez listy kandydatow zwraca pusty
    zbior. Uwaga: statystyki Steam docieraja asynchronicznie (callback
    UserStatsReceived), wiec tuz po starcie wynik moze byc jeszcze pusty -
    synchronizacja w achievements.py jest przez to best-effort i powtarzana
    przy kazdym utworzeniu managera; lokalne odblokowania sa zawsze
    mirrorowane na Steam, wiec nic nie ginie.
    """
    try:
        if not api_names:
            return set()
        if not is_available() and not init():
            return set()
        adapter = _state["adapter"]
        try:
            adapter.request_current_stats()
        except Exception:
            pass
        return {name for name in api_names if adapter.get_achievement(name)}
    except Exception:
        return set()


def run_callbacks():
    """Pompuje kolejke callbackow Steam (SteamAPI_RunCallbacks).

    Podlaczone pod AchievementManager.check(), ktore game.py wola co 60
    tickow - to wystarcza dla osiagniec/statystyk. No-op bez Steam.
    """
    try:
        if is_available():
            _state["adapter"].run_callbacks()
    except Exception:
        pass


def shutdown():
    """Resetuje stan mostu (glownie do testow). Nie wola Steam Shutdown,
    bo zadne z obslugiwanych API nie wymaga tego do poprawnego zamkniecia gry.
    """
    _state["tried"] = False
    _state["available"] = False
    _state["adapter"] = None
    _state["app_id"] = None
