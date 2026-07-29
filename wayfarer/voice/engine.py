"""Speech output, on top of the Windows voices Qt exposes.

Qt offers two Windows backends and they see different voices: ``winrt`` lists the
handful Windows ships with, ``sapi`` lists everything registered with the old desktop
speech API - which on a modern machine includes the natural neural voices, since those
are published to SAPI by an enumerator rather than by a registry key of their own. Both
backends are enumerated together so the commander picks a voice by name and does not
have to care which one it came from.

Two things about the SAPI list have to be worked around, and both of them are why a
natural voice used to be selectable and then silently not speak:

* ``availableLocales()`` can return the same locale name more than once, one entry per
  group of voices the backend found, and the order is not stable between runs. Handing
  it a ``QLocale`` rebuilt from a stored string therefore lands on whichever group
  happens to be first, and the voice is looked for in the wrong list.
* The enumerator publishes every voice under the system locale regardless of the
  language it actually speaks, so the locale attached to a voice says nothing about it.

So a voice is always found by walking the backend's own locale objects and checking
what each one contains, and the language shown in the settings window comes from the
voice roster below rather than from what the backend claims.

Lines are queued rather than spoken over the top of each other, because arriving in a
system fires several announcements at once. An urgent line clears the queue instead of
waiting its turn.
"""

from __future__ import annotations

import logging
import re
from collections import deque
from dataclasses import dataclass

from PySide6.QtCore import QLocale, QObject, QTimer

log = logging.getLogger(__name__)

try:
    from PySide6.QtTextToSpeech import QTextToSpeech, QVoice
except ImportError:                                   # pragma: no cover - no Addons
    QTextToSpeech = None
    QVoice = None
    log.warning("PySide6 speech module is missing; announcements will be silent")

# Qt's test backend. It accepts everything and says nothing, which is not useful here.
_HIDDEN_ENGINES = frozenset({"mock"})

# How often to check that a line the engine accepted is actually being spoken. Without
# this a backend that silently drops an utterance would wedge the queue for good.
WATCHDOG_MS = 500

# Neural voices are named after a person and marked either "Online" (streamed) or
# nothing at all (installed locally); the old concatenative ones all end in "Desktop".
_LEGACY_SUFFIX = "desktop"
_ONLINE_SUFFIX = "online"

# What each natural voice actually speaks. The names are Microsoft's own roster and the
# language never moves once a voice ships, so this is stable data; anything not listed
# falls back to the locale the backend reports, which is right for the built-in voices.
_VOICE_LANGUAGES: dict[str, str] = {}


def _register(locale: str, *names: str) -> None:
    for name in names:
        _VOICE_LANGUAGES[name.lower()] = locale


_register(
    "en_US",
    "Ana", "Andrew", "Aria", "Ava", "Brian", "Christopher", "David", "Emma", "Eric",
    "Guy", "Jenny", "Mark", "Michelle", "Roger", "Steffan", "Zira",
)
_register("en_GB", "Libby", "Maisie", "Ryan", "Sonia", "Thomas")
_register("en_AU", "Natasha", "William")
_register("en_IE", "Connor", "Emily")
_register("it_IT", "Cosimo", "Diego", "Elsa", "Giuseppe", "Isabella")
_register("fr_FR", "Denise", "Henri", "Remy", "Vivienne")
_register("de_DE", "Amala", "Conrad", "Florian", "Katja", "Killian", "Seraphina")
_register("es_ES", "Alvaro", "Elvira", "Ximena")
_register("pt_BR", "Antonio", "Francisca", "Thalita")
_register("ja_JP", "Keita", "Nanami")

# A multilingual voice reads whatever language the text is in, so it is always a safe
# pick no matter what the rest of the machine is set to.
_MULTILINGUAL = "multilingual"

_voice_cache: list["VoiceInfo"] | None = None


@dataclass(frozen=True)
class VoiceInfo:
    """One installed voice, as offered in the settings window."""

    key: str          # what gets stored in settings: "engine/locale/voice name"
    engine: str
    name: str
    locale: str       # what this voice really speaks, not what the backend claimed
    language: str
    gender: str
    natural: bool = False       # neural: the ones worth using
    legacy: bool = False        # the old "Desktop" voices
    multilingual: bool = False

    @property
    def is_english(self) -> bool:
        return self.multilingual or self.locale.lower().startswith("en")

    @property
    def label(self) -> str:
        quality = "natural" if self.natural else ("legacy" if self.legacy else "basic")
        details = ", ".join(p for p in (quality, self.gender.lower()) if p)
        language = self.language or self.locale
        return f"{self.name} - {language}  ({details})"

    @property
    def rank(self) -> tuple:
        """Sort key: the voices most worth hearing, in the language we speak, first."""
        quality = 0 if self.natural else (2 if self.legacy else 1)
        return (quality, not self.is_english, not self.multilingual, self.name)


def speech_available() -> bool:
    return QTextToSpeech is not None


def available_voices(refresh: bool = False) -> list[VoiceInfo]:
    """Every voice installed on this machine, across both Windows backends.

    ``availableVoices()`` only ever reports the voices for the engine's *current*
    locale, so every locale the engine offers is walked in turn - on a non-English
    Windows the English voices are sitting right there and would otherwise never show
    up, and the natural voices are all filed under one locale group of their own.

    Enumerating means building one engine per backend, which is slow enough to be worth
    caching; ``refresh`` picks up voices installed while Wayfarer was running.
    """
    global _voice_cache
    if _voice_cache is not None and not refresh:
        return _voice_cache
    if QTextToSpeech is None:
        _voice_cache = []
        return _voice_cache

    found: list[VoiceInfo] = []
    for engine_name in QTextToSpeech.availableEngines():
        if engine_name in _HIDDEN_ENGINES:
            continue
        try:
            engine = QTextToSpeech(engine_name)
            locales = engine.availableLocales()
        except Exception:                             # noqa: BLE001 - backend specific
            log.debug("could not enumerate the %s voices", engine_name, exc_info=True)
            continue
        for locale in locales:
            try:
                engine.setLocale(locale)
                voices = engine.availableVoices()
            except Exception:                         # noqa: BLE001 - backend specific
                continue
            for voice in voices:
                found.append(_describe(engine_name, locale, voice))

    found.sort(key=lambda info: info.rank)

    # The same voice can turn up under both backends and under several locale groups;
    # the sort above has already put the best copy of each first.
    unique: list[VoiceInfo] = []
    by_name: set[str] = set()
    for info in found:
        if info.name in by_name:
            continue
        by_name.add(info.name)
        unique.append(info)

    _voice_cache = unique
    return unique


def _describe(engine_name: str, locale: QLocale, voice) -> VoiceInfo:
    """Work out what a voice is, given how little the backend will admit to."""
    name = voice.name()
    words = re.split(r"[\s_-]+", name.lower())
    legacy = _LEGACY_SUFFIX in words
    online = _ONLINE_SUFFIX in words
    multilingual = _MULTILINGUAL in name.lower()

    # Everything the enumerator publishes is neural; the built-in Windows voices are
    # not, and neither are the Desktop ones. "Online" is the giveaway for a streamed
    # neural voice, and a locally installed one is the same voice without the suffix -
    # which is exactly the set the roster above knows about.
    stem = _stem(name)
    known = _VOICE_LANGUAGES.get(stem, "")
    natural = online or (engine_name != "winrt" and not legacy)

    resolved = known or locale.name()
    return VoiceInfo(
        key=f"{engine_name}/{locale.name()}/{name}",
        engine=engine_name,
        name=name,
        locale=resolved,
        language=_language_name(QLocale(resolved)) if resolved else "",
        gender=QVoice.genderName(voice.gender()) or "",
        natural=natural,
        legacy=legacy,
        multilingual=multilingual,
    )


def _stem(name: str) -> str:
    """"Microsoft AvaMultilingual Online" -> "ava": the part that names the person."""
    words = [w for w in re.split(r"[\s_-]+", name)
             if w.lower() not in ("microsoft", _ONLINE_SUFFIX, _LEGACY_SUFFIX)]
    if not words:
        return ""
    stem = words[0]
    if stem.lower().endswith(_MULTILINGUAL):
        stem = stem[: -len(_MULTILINGUAL)]
    return stem.lower()


def default_voice() -> VoiceInfo | None:
    """What to use before the commander picks anything.

    An Italian voice reading "13512 light years" says it in Italian, so the default
    has to follow the wording rather than the system locale. :attr:`VoiceInfo.rank`
    already sorts the best English voice to the front.
    """
    voices = available_voices()
    if not voices:
        return None
    for info in voices:
        if info.is_english:
            return info
    return voices[0]


def find_voice(key: str) -> VoiceInfo | None:
    """Resolve a stored key, tolerating a voice that has since been uninstalled."""
    if not key:
        return None
    voices = available_voices()
    for info in voices:
        if info.key == key:
            return info
    # The backend or its locale list may have shifted under us; the name is enough.
    wanted = key.rsplit("/", 1)[-1]
    for info in voices:
        if info.name == wanted:
            return info
    return None


def _language_name(locale: QLocale) -> str:
    language = QLocale.languageToString(locale.language())
    territory = QLocale.territoryToString(locale.territory())
    if territory and territory not in ("Default", "AnyTerritory"):
        return f"{language} ({territory})"
    return language


class SpeechEngine(QObject):
    """Queued speech through one backend, reconfigurable while running."""

    def __init__(self, settings, parent: QObject | None = None):
        super().__init__(parent)
        self._settings = settings
        self._tts = None
        self._engine_name = ""
        self._queue: deque[str] = deque()
        self._busy = False

        self._watchdog = QTimer(self)
        self._watchdog.setInterval(WATCHDOG_MS)
        self._watchdog.timeout.connect(self._on_watchdog)

        self.reload()

    # ---- configuration -------------------------------------------------------
    @property
    def available(self) -> bool:
        return self._tts is not None

    @property
    def engine_name(self) -> str:
        return self._engine_name

    def reload(self) -> None:
        """Re-read the settings: backend, voice and levels."""
        if QTextToSpeech is None:
            return

        info = find_voice(self._settings.voice) or default_voice()
        wanted_engine = info.engine if info else _preferred_engine()
        if self._tts is None or wanted_engine != self._engine_name:
            self._build(wanted_engine)
        if self._tts is None:
            return

        if info is not None and not self._select(info.name):
            log.info("voice %r is no longer installed", info.name)

        self._tts.setVolume(_clamp(self._settings.volume, 0.0, 1.0))
        self._tts.setRate(_clamp(self._settings.rate, -1.0, 1.0))
        self._tts.setPitch(_clamp(self._settings.pitch, -1.0, 1.0))

    def _select(self, name: str) -> bool:
        """Put the backend on the voice called ``name``, wherever it files it.

        Setting a locale is what decides which voices the backend will admit to
        having, and it resets the voice, so the two go together. The backend's own
        locale objects are used rather than one rebuilt from the stored string: it can
        offer the same locale name several times, one per group of voices, and only
        the object it handed out picks the right group.
        """
        for locale in self._tts.availableLocales():
            self._tts.setLocale(locale)
            for voice in self._tts.availableVoices():
                if voice.name() != name:
                    continue
                self._tts.setVoice(voice)
                # Some backends accept a voice from the wrong group and quietly keep
                # the one they had, which is how a chosen voice ends up never heard.
                if self._tts.voice().name() == name:
                    return True
        return False

    def _build(self, engine_name: str) -> None:
        self.stop()
        old, self._tts = self._tts, None
        if old is not None:
            old.stateChanged.disconnect(self._on_state)
            old.deleteLater()
        try:
            self._tts = QTextToSpeech(engine_name, self) if engine_name else QTextToSpeech(self)
        except Exception:                             # noqa: BLE001 - backend specific
            log.warning("could not start the %r speech engine", engine_name, exc_info=True)
            self._tts = None
            return
        self._engine_name = engine_name
        self._tts.stateChanged.connect(self._on_state)

    def current_voice_name(self) -> str:
        if self._tts is None:
            return ""
        try:
            return self._tts.voice().name()
        except Exception:                             # noqa: BLE001 - backend specific
            return ""

    # ---- speaking ------------------------------------------------------------
    def say(self, text: str, urgent: bool = False) -> bool:
        """Queue a line. An urgent one goes to the front, but does not talk over the
        line already being spoken - cutting a sentence in half loses both of them."""
        text = " ".join((text or "").split())
        if not text or not self._settings.enabled or self._tts is None:
            return False
        if urgent:
            self._queue.appendleft(text)
        else:
            self._queue.append(text)
        self._pump()
        return True

    def preview(self, text: str) -> bool:
        """Say something immediately, ignoring the master switch (for the Test button)."""
        text = " ".join((text or "").split())
        if not text or self._tts is None:
            return False
        self._queue.clear()
        self._tts.stop()
        self._busy = False
        self._queue.append(text)
        self._pump()
        return True

    def stop(self) -> None:
        self._queue.clear()
        self._busy = False
        self._watchdog.stop()
        if self._tts is not None:
            self._tts.stop()

    def _pump(self) -> None:
        if self._busy or not self._queue or self._tts is None:
            return
        text = self._queue.popleft()
        self._busy = True
        self._watchdog.start()
        try:
            self._tts.say(text)
        except Exception:                             # noqa: BLE001 - backend specific
            log.debug("speech failed for %r", text, exc_info=True)
            self._busy = False

    def _on_state(self, state) -> None:
        if state in (
            QTextToSpeech.State.Speaking,
            QTextToSpeech.State.Synthesizing,
            QTextToSpeech.State.Paused,
        ):
            return
        self._busy = False
        if self._queue:
            self._pump()
        else:
            self._watchdog.stop()

    def _on_watchdog(self) -> None:
        """Recover from a backend that accepted a line and then went quiet."""
        if self._tts is None:
            self._watchdog.stop()
            return
        if self._tts.state() == QTextToSpeech.State.Ready:
            self._busy = False
            self._pump()
        if not self._busy and not self._queue:
            self._watchdog.stop()


def _preferred_engine() -> str:
    """Last resort, for a machine that reports no voices at all.

    Normally the backend follows the chosen voice, and :func:`default_voice` has
    already picked the best one available.
    """
    if QTextToSpeech is None:
        return ""
    engines = [e for e in QTextToSpeech.availableEngines() if e not in _HIDDEN_ENGINES]
    if "sapi" in engines:
        return "sapi"
    return engines[0] if engines else ""


def _clamp(value, low: float, high: float) -> float:
    try:
        return max(low, min(high, float(value)))
    except (TypeError, ValueError):
        return 0.0
