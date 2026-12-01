"""What a scene, script, automation or group would act on.

Only what it does is read: the action steps of a script or automation, never a trigger or a condition (a porch
light that comes on when the door unlocks does not touch the lock), and the members of a scene or group. A step
reaches only entities of its service's domain, so "lights off" in a hallway leaves the hallway's lock out.

Not seen: a template or a variable as a target, a blueprint's inputs that are templates, a device-specific scene
that lists no members, and a custom service that opens something on its own.
"""

from collections.abc import Callable, Iterator, Mapping
from typing import Any

from homeassistant.components import automation
from homeassistant.components.script.const import DOMAIN as SCRIPT_DOMAIN
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er, target as target_helpers

#: Domains that stand for other things: followed, never judged by themselves.
FOLLOWED_DOMAINS = frozenset({"scene", "script", "automation", "group"})
#: Service domains that act on whatever they are given.
_ANY_DOMAIN = frozenset({"homeassistant", "scene", "group"})
#: Where a scene or a group keeps its members (ZHA and MQTT groups use the second).
_MEMBER_ATTRIBUTES = ("entity_id", "group_entities")
_TARGET_KEYS = ("entity_id", "device_id", "area_id", "floor_id", "label_id")


def members(state: State) -> set[str]:
    """The entities a scene or a group lists."""
    found: set[str] = set()
    for attribute in _MEMBER_ATTRIBUTES:
        value = state.attributes.get(attribute)
        if isinstance(value, (list, tuple)):
            found.update(item for item in value if isinstance(item, str))
    return found


def _steps(node: Any) -> Iterator[Mapping[str, Any]]:
    """Every mapping under `node`, so a step inside choose, if, repeat or parallel is found."""
    if isinstance(node, Mapping):
        yield node
        for value in node.values():
            yield from _steps(value)
    elif isinstance(node, (list, tuple)):
        for item in node:
            yield from _steps(item)


def _strings(value: Any) -> list[str]:
    """A literal target as a list; a template is left out."""
    values = value if isinstance(value, (list, tuple)) else [value]
    return [
        part.strip()
        for item in values
        if isinstance(item, str) and "{" not in item
        for part in item.split(",")
        if part.strip()
    ]


def _expand(hass: HomeAssistant, targets: Mapping[str, list[str]]) -> set[str]:
    """The entities of the devices, areas, floors and labels of a step."""
    selected = target_helpers.async_extract_referenced_entity_ids(
        hass, target_helpers.TargetSelection(dict(targets)), expand_group=False
    )
    return selected.referenced | selected.indirectly_referenced


def _called(hass: HomeAssistant, step: Mapping[str, Any]) -> set[str]:
    """What one step acts on."""
    # a condition or a trigger inside a sequence only reads, though it can look like a device action
    if {"condition", "trigger", "platform"} & step.keys():
        return set()
    found: set[str] = set()
    registry = er.async_get(hass)
    if isinstance(scene := step.get("scene"), str):
        found.add(scene)
    if isinstance(step.get("device_id"), str) and "type" in step:  # a device action
        found.update(
            er.async_resolve_entity_id(registry, item) or item
            for item in _strings(step.get("entity_id"))
        )
    service = step.get("action", step.get("service"))
    if not isinstance(service, str) or "." not in service:
        return found
    domain, name = service.split(".", 1)
    if domain == "script" and name not in ("turn_on", "turn_off", "toggle", "reload"):
        # a script called as an action: the service keeps the script's key when its entity is renamed
        found.add(registry.async_get_entity_id("script", "script", name) or service)
    sources = [step, step.get("target"), step.get("data"), step.get("data_template")]
    targets: dict[str, list[str]] = {}
    for source in sources:
        if not isinstance(source, Mapping):
            continue
        for key in _TARGET_KEYS:
            if values := _strings(source.get(key, [])):
                targets.setdefault(key, []).extend(values)
        if isinstance(entities := source.get("entities"), Mapping):  # scene.apply
            found.update(entities)
    named = targets.pop("entity_id", [])
    if "all" in named:
        named = [state.entity_id for state in hass.states.async_all(domain)]
    reached = {er.async_resolve_entity_id(registry, item) or item for item in named}
    if domain not in _ANY_DOMAIN:
        reached = {
            item
            for item in reached
            if item.split(".", 1)[0] in {domain} | FOLLOWED_DOMAINS
        }
    if targets:
        # what an area holds counts only if the service can act on it: "lights off" does not run the scripts
        # filed in the room, and only homeassistant.* acts on everything
        expanded = _expand(hass, targets)
        if domain != "homeassistant":
            expanded = {item for item in expanded if item.split(".", 1)[0] == domain}
        reached |= expanded
    if name == "turn_off":
        # turning a script or an automation off does not run it
        reached = {
            item
            for item in reached
            if item.split(".", 1)[0] not in ("script", "automation")
        }
    return found | reached


def _actions(hass: HomeAssistant, state: State) -> set[str]:
    """What a script's or an automation's steps act on."""
    component = hass.data.get(
        SCRIPT_DOMAIN if state.domain == "script" else automation.DATA_COMPONENT
    )
    entity = component.get_entity(state.entity_id) if component else None
    config = getattr(entity, "raw_config", None) or {}
    found: set[str] = set()
    for key in ("sequence", "actions", "action"):
        for step in _steps(config.get(key)):
            found |= _called(hass, step)
    return found


def referenced(hass: HomeAssistant, state: State) -> set[str]:
    """The entities `state` acts on, one level down."""
    if state.domain in ("script", "automation"):
        return _actions(hass, state)
    return members(state)


def reaches(
    hass: HomeAssistant, state: State, is_door: Callable[[State], bool]
) -> bool:
    """Whether anything `state` acts on, however many steps down, satisfies `is_door`."""
    seen = {state.entity_id}
    pending = [state]
    while pending:
        for entity_id in referenced(hass, pending.pop()) - seen:
            seen.add(entity_id)
            if (member := hass.states.get(entity_id)) is None:
                continue
            if is_door(member):
                return True
            pending.append(member)
    return False
