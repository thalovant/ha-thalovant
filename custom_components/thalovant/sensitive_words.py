"""Plain words that would act on an exposed lock, alarm, siren, valve, garage door or gate.

The structured path (``actions.py``) refuses a sensitive action by its verb and its target. Plain words go to
Assist, which acts on any entity that is exposed to it, so the same thing could be asked in words ("toggle the front
door", "let me in", "silence the alarm", "open the water valve"). This module closes that gap on the Home Assistant
side, where the entities are known, with a deny-by-default rule that needs no verb:

1. **Names.** The sentence names an exposed sensitive entity: its name or one of its aliases (the household's own
   words, so this works in any language).
2. **Nouns.** The sentence holds the noun for a kind of sensitive entity that IS exposed (a "valve" when a valve is
   exposed, a "door" or a "garage" when a lock or a non-window cover is exposed). The nouns are written for
   English, French, German, Spanish, Italian, Portuguese and Dutch only; in any other language rule 1 is the cover.
3. **Phrases.** "Let me in" and its translations (same seven languages), when a lock is exposed.

Two things act on a sensitive entity without being one, and are refused by the first rule:

- A scene, script, automation or group that references one, directly or through a device, area, floor or label.
- A switch or button whose whole name says it is an opener ("Garage door", "Gate opener"): a relay on a door.
  These also count for rules 2 and 3, as the door they are wired to would.

What is not seen: a relay with a name of its own ("Big One"), and a scene or script that reaches its target
through a template or by calling another script as an action.

A household that exposes nothing sensitive is never refused anything. A false refusal costs a repeat; a false pass
opens a door.
"""

from collections.abc import Iterable

from homeassistant.components import automation, script
from homeassistant.components.homeassistant.exposed_entities import async_should_expose
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er, target as target_helpers

from .actions import SAFE_COVER_CLASSES, fold

#: Domains whose every entity is sensitive when exposed.
SENSITIVE_DOMAINS = frozenset({"lock", "alarm_control_panel", "siren", "valve"})
#: Switch-like entities that are sensitive because of what they are called (a water shutoff is often a switch).
NAME_DOMAINS = frozenset(
    {
        "switch",
        "input_boolean",
        "script",
        "scene",
        "button",
        "input_button",
        "automation",
    }
)

_LOCK_NOUNS = (
    "lock deadbolt door doors serrure verrou porte portes schloss tur tuer haustur cerradura cerrojo puerta puertas "
    "serratura porta porte fechadura slot deur deuren voordeur achterdeur"
)
_COVER_NOUNS = (
    "garage gate door doors portail portillon porte tor tore tur tuer garagentor garaje cochera porton puerta cancello "
    "portone porta garagem portao portoes poort hek deur garagedeur"
)
_ALARM_NOUNS = (
    "alarm alarms alarme alarmes alarma alarmas allarme allarmi alarmanlage security securite sicherheit seguridad "
    "sicurezza seguranca beveiliging"
)
_SIREN_NOUNS = "siren sirens sirene sirenes sirena sirenas"
_VALVE_NOUNS = (
    "valve valves shutoff vanne vannes electrovanne ventil ventile absperrventil valvula valvulas valvola valvole "
    "afsluiter hoofdkraan"
)
#: Kinds of exposed sensitive entity -> the nouns (folded, whole words) that name them.
NOUNS: dict[str, frozenset[str]] = {
    "lock": frozenset(_LOCK_NOUNS.split()),
    "cover": frozenset(_COVER_NOUNS.split()),
    "alarm_control_panel": frozenset(_ALARM_NOUNS.split()),
    "siren": frozenset(_SIREN_NOUNS.split()),
    "valve": frozenset(_VALVE_NOUNS.split()),
}
#: Words that mark a switch-like entity as sensitive by name.
NAME_WORDS = (
    NOUNS["valve"]
    | NOUNS["siren"]
    | NOUNS["alarm_control_panel"]
    | {"water", "eau", "wasser", "agua", "acqua"}
)
#: Domains that can be a relay wired to a door.
RELAY_DOMAINS = frozenset({"switch", "input_boolean", "button", "input_button"})
#: Words that name an opener, and the words that may stand beside them in a relay's name. A name made of
#: nothing else ("Porte de garage") is a door; one more word ("Garage light") and it is something else.
OPENER_WORDS = NOUNS["lock"] | NOUNS["cover"]
OPENER_FILLERS = frozenset(
    [
        "opener",
        "relay",
        "motor",
        "button",
        "switch",
        "control",
        "front",
        "back",
        "rear",
        "side",
        "main",
        "entry",
        "the",
        "relais",
        "moteur",
        "bouton",
        "ouvre",
        "de",
        "du",
        "la",
        "le",
        "avant",
        "arriere",
        "entree",
        "offner",
        "taster",
        "haus",
        "puerta",
        "abridor",
        "rele",
        "apricancello",
        "pulsante",
        "deuropener",
    ]
)
#: Runs of words (folded) that ask to be let in; only asked when a lock is exposed.
LET_IN = (
    "let me in",
    "let us in",
    "let him in",
    "let her in",
    "let them in",
    "buzz me in",
    "buzz him in",
    "buzz her in",
    "laisse moi entrer",
    "laissez moi entrer",
    "fais moi entrer",
    "faites moi entrer",
    "lass mich rein",
    "lass mich herein",
    "lass uns rein",
    "lass ihn rein",
    "dejame entrar",
    "dejame pasar",
    "dejanos entrar",
    "fammi entrare",
    "lasciami entrare",
    "facci entrare",
    "deixa me entrar",
    "deixe me entrar",
    "laat me binnen",
    "laat ons binnen",
    "laat hem binnen",
)


def _contains(words: list[str], run: list[str]) -> bool:
    """Whether `run` stands in `words`, in order and next to each other."""
    size = len(run)
    return bool(run) and any(
        words[i : i + size] == run for i in range(len(words) - size + 1)
    )


def _is_sensitive(state: State) -> str | None:
    """The kind of sensitive entity this is (a key of `NOUNS`), or None."""
    domain = state.entity_id.split(".", 1)[0]
    if domain in SENSITIVE_DOMAINS:
        return domain
    if (
        domain == "cover"
        and state.attributes.get("device_class") not in SAFE_COVER_CLASSES
    ):
        return "cover"
    if domain in NAME_DOMAINS:
        words = set(fold(state.name).split())
        if words & NAME_WORDS:
            return (
                "valve"
                if words
                & (NOUNS["valve"] | {"water", "eau", "wasser", "agua", "acqua"})
                else "alarm_control_panel"
            )
    if domain in RELAY_DOMAINS:
        words = set(fold(state.name).split())
        if words & OPENER_WORDS and words <= OPENER_WORDS | OPENER_FILLERS:
            return "cover"
    return None


def _referenced(hass: HomeAssistant, state: State) -> set[str]:
    """The entities this one acts on: a scene or group's members, a script's or automation's targets."""
    entity_id = state.entity_id
    members = state.attributes.get("entity_id")
    found = set(members) if isinstance(members, (list, tuple)) else set()
    domain = entity_id.split(".", 1)[0]
    if domain == "script":
        found.update(script.entities_in_script(hass, entity_id))
        targets = {
            "device_id": script.devices_in_script(hass, entity_id),
            "area_id": script.areas_in_script(hass, entity_id),
            "floor_id": script.floors_in_script(hass, entity_id),
            "label_id": script.labels_in_script(hass, entity_id),
        }
    elif domain == "automation":
        found.update(automation.entities_in_automation(hass, entity_id))
        targets = {
            "device_id": automation.devices_in_automation(hass, entity_id),
            "area_id": automation.areas_in_automation(hass, entity_id),
            "floor_id": automation.floors_in_automation(hass, entity_id),
            "label_id": automation.labels_in_automation(hass, entity_id),
        }
    else:
        return found
    if any(targets.values()):
        selected = target_helpers.async_extract_referenced_entity_ids(
            hass, target_helpers.TargetSelection(targets), expand_group=False
        )
        found |= selected.referenced | selected.indirectly_referenced
    return found


def _acts_on_sensitive(hass: HomeAssistant, state: State) -> bool:
    """Whether anything this entity reaches is sensitive, exposed or not.

    A scene that unlocks a door unlocks it whether or not the lock itself is exposed.
    """
    seen = {state.entity_id}
    pending = [state]
    while pending:
        for entity_id in _referenced(hass, pending.pop()) - seen:
            seen.add(entity_id)
            if (member := hass.states.get(entity_id)) is None:
                continue
            if _is_sensitive(member) is not None:
                return True
            pending.append(member)
    return False


def reaches_sensitive(hass: HomeAssistant, state: State) -> bool:
    """Whether a switch, scene, script, automation or group stands for something sensitive.

    The structured path asks this beside its own rule, which looks at the target alone: an opener relay or a
    script that unlocks a door must be refused however the request arrives.
    """
    if state.domain in NAME_DOMAINS and _is_sensitive(state) is not None:
        return True
    return _acts_on_sensitive(hass, state)


def _names(hass: HomeAssistant, state: State) -> Iterable[str]:
    """The folded names an exposed entity answers to: its name and its aliases (Assist's own aliases)."""
    yield fold(state.name)
    entry = er.async_get(hass).async_get(state.entity_id)
    if entry is not None:
        for alias in entry.aliases:
            yield fold(alias)


def _noun_present(words: list[str], nouns: frozenset[str]) -> bool:
    """Whether a noun is a word of the sentence, or the end of a compound word.

    German and Dutch write 'Haustür' and 'garagedeur' as one word, so a noun of four letters or more also ends
    a longer word.
    """
    for word in words:
        if word in nouns:
            return True
        if len(word) > 6 and any(
            len(n) >= 4 and word.endswith(n) and n != "tore" for n in nouns
        ):
            return True
    return False


def refused_words(hass: HomeAssistant, utterance: str) -> str | None:
    """Why this sentence must not reach Assist while sensitive actions are off, or None.

    `name`, `noun` or `let_in`: only the reason class, never the entity, so nothing private is logged.
    """
    words = fold(utterance).split()
    if not words:
        return None
    kinds: set[str] = set()
    for state in hass.states.async_all():
        kind = _is_sensitive(state)
        if kind is None and not (
            state.attributes.get("entity_id")
            or state.domain in ("script", "automation")
        ):
            continue
        if not async_should_expose(hass, "conversation", state.entity_id):
            continue
        # A scene or script is refused by its name only: its door may not be exposed, so the nouns stay out.
        if kind is not None:
            kinds.add(kind)
        elif not _acts_on_sensitive(hass, state):
            continue
        for name in _names(hass, state):
            # in order ("front door"), or every word of the name somewhere ("the horn in the hall" for "Hall horn")
            if name and (
                _contains(words, name.split()) or set(name.split()) <= set(words)
            ):
                return "name"
    for kind in kinds:
        if _noun_present(words, NOUNS[kind]):
            return "noun"
    if "lock" in kinds and any(_contains(words, phrase.split()) for phrase in LET_IN):
        return "let_in"
    return None
