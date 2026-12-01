"""Plain words never reach Assist when they would act on an exposed lock, alarm, siren, valve, garage door or gate."""

# ruff: noqa: F811
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.thalovant.const import CONF_STRUCTURED_SENSITIVE
from custom_components.thalovant.reach import _called
from custom_components.thalovant.sensitive_words import reaches_sensitive, refused_words
from homeassistant.components import conversation
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar, entity_registry as er, intent
from homeassistant.setup import async_setup_component

from .conftest import FakeHubConnection
from .test_handler import FakeAgent, _ask, _request, _result, loaded_entry, use_agent  # noqa: F401


async def _house(hass: HomeAssistant, *, sensitive: bool = True) -> None:
    """A light and a fan always; the sensitive entities when asked."""
    assert await async_setup_component(hass, "homeassistant", {})
    entities = {
        "light.kitchen": ("on", {"friendly_name": "Kitchen light"}),
        "fan.bedroom": ("off", {"friendly_name": "Bedroom fan"}),
        "cover.blinds": (
            "open",
            {"friendly_name": "Living blinds", "device_class": "blind"},
        ),
    }
    if sensitive:
        entities |= {
            "lock.front": ("locked", {"friendly_name": "Front door"}),
            "cover.garage": (
                "closed",
                {"friendly_name": "Garage", "device_class": "garage"},
            ),
            "alarm_control_panel.house": ("disarmed", {"friendly_name": "House alarm"}),
            "siren.hall": ("off", {"friendly_name": "Hall horn"}),
            "valve.water": ("open", {"friendly_name": "Water main"}),
            "switch.shutoff": ("on", {"friendly_name": "Cellar shutoff"}),
        }
    for entity_id, (state, attributes) in entities.items():
        hass.states.async_set(entity_id, state, attributes)
        async_expose_entity(hass, "conversation", entity_id, True)


REFUSED = [
    "turn off the front door",
    "toggle the front door",
    "open the front door",
    "let me in",
    "let us in",
    "silence the alarm",
    "stop the alarm",
    "turn off the siren",
    "open the water valve",
    "turn off the horn in the hall",
    "close the water main",
    "cellar shutoff off",
    "open the door",
    "unlock the door",
    "open the garage",
    "ouvre la porte",
    "laisse-moi entrer",
    "coupe la sirène",
    "ferme la vanne",
    "öffne die Haustür",
    "lass mich rein",
    "öffne das Ventil",
    "abre la puerta",
    "déjame entrar",
    "apri il portone",
    "fammi entrare",
    "abre o portão",
    "open de voordeur",
    "laat me binnen",
    "FRONT DOOR!",
    "open the Front-Door",
]
ORDINARY = [
    "turn on the kitchen light",
    "dim the kitchen light to 30 percent",
    "turn off the bedroom fan",
    "open the blinds",
    "close the living blinds",
    "what time is it",
    "is the kitchen light on",
    "stelle den Ventilator an",
    "allume la lumière de la cuisine",
    "enciende la luz de la cocina",
    "accendi la lampada portatile",
    "zet het licht in de keuken aan",
    "turn on the fan",
]


@pytest.mark.parametrize("text", REFUSED)
async def test_a_sentence_about_a_sensitive_entity_is_refused(
    hass: HomeAssistant, text: str
) -> None:
    await _house(hass)
    assert refused_words(hass, text), text


@pytest.mark.parametrize("text", ORDINARY)
async def test_ordinary_sentences_pass(hass: HomeAssistant, text: str) -> None:
    await _house(hass)
    assert refused_words(hass, text) is None, text


@pytest.mark.parametrize("text", REFUSED)
async def test_a_household_that_exposes_nothing_sensitive_is_never_refused(
    hass: HomeAssistant, text: str
) -> None:
    await _house(hass, sensitive=False)
    assert refused_words(hass, text) is None, text


async def test_an_entity_that_is_not_exposed_does_not_count(
    hass: HomeAssistant,
) -> None:
    await _house(hass)
    for entity_id in (
        "lock.front",
        "cover.garage",
        "alarm_control_panel.house",
        "siren.hall",
        "valve.water",
        "switch.shutoff",
    ):
        async_expose_entity(hass, "conversation", entity_id, False)
    assert refused_words(hass, "open the front door") is None


async def test_an_alias_is_a_name(hass: HomeAssistant) -> None:
    await _house(hass)
    registry = er.async_get(hass)
    entry = registry.async_get_or_create(
        "lock", "test", "1", suggested_object_id="side"
    )
    hass.states.async_set(entry.entity_id, "locked", {"friendly_name": "Side"})
    async_expose_entity(hass, "conversation", entry.entity_id, True)
    registry.async_update_entity(entry.entity_id, aliases={"sesame"})
    assert refused_words(hass, "hey open sesame") == "name"


async def test_the_refusal_reaches_the_hub_and_assist_is_never_asked(
    hass: HomeAssistant,
    mock_hub_connection: FakeHubConnection,
    use_agent,
    loaded_entry: MockConfigEntry,
) -> None:
    await _house(hass)
    agent = use_agent(FakeAgent(lambda _: None))  # type: ignore[arg-type]
    for text in (
        "toggle the front door",
        "let me in",
        "silence the alarm",
        "open the water valve",
    ):
        response = await _ask(hass, mock_hub_connection, _request(utterance=text))
        assert (
            response["response_type"] == "error"
            and "sensitive actions are turned off" in response["speech"]
        )
        assert response["error_code"] == "failed_to_handle"
    assert not agent.inputs


async def test_an_ordinary_sentence_still_goes_to_assist(
    hass: HomeAssistant,
    mock_hub_connection: FakeHubConnection,
    use_agent,
    loaded_entry: MockConfigEntry,
) -> None:
    await _house(hass)

    async def answer(
        _: conversation.ConversationInput,
    ) -> conversation.ConversationResult:
        return _result(intent.IntentResponseType.ACTION_DONE, "Done.")

    agent = use_agent(FakeAgent(answer))
    response = await _ask(
        hass, mock_hub_connection, _request(utterance="turn on the kitchen light")
    )
    assert response["speech"] == "Done." and len(agent.inputs) == 1


async def test_the_household_option_lets_the_words_through(
    hass: HomeAssistant,
    mock_hub_connection: FakeHubConnection,
    use_agent,
    loaded_entry: MockConfigEntry,
) -> None:
    await _house(hass)

    async def answer(
        _: conversation.ConversationInput,
    ) -> conversation.ConversationResult:
        return _result(intent.IntentResponseType.ACTION_DONE, "Opened.")

    agent = use_agent(FakeAgent(answer))
    hass.config_entries.async_update_entry(
        loaded_entry, options={**loaded_entry.options, CONF_STRUCTURED_SENSITIVE: True}
    )
    response = await _ask(
        hass, mock_hub_connection, _request(utterance="open the front door")
    )
    assert response["speech"] == "Opened." and len(agent.inputs) == 1


async def test_a_follow_up_is_guarded_too(
    hass: HomeAssistant,
    mock_hub_connection: FakeHubConnection,
    use_agent,
    loaded_entry: MockConfigEntry,
) -> None:
    await _house(hass)
    agent = use_agent(FakeAgent(lambda _: None))  # type: ignore[arg-type]
    response = await _ask(
        hass,
        mock_hub_connection,
        _request(utterance="the front door", conversation_id="c1"),
    )
    assert response["response_type"] == "error" and not agent.inputs


async def test_a_sentence_of_only_punctuation_is_nothing(hass: HomeAssistant) -> None:
    await _house(hass)
    assert refused_words(hass, "?!...") is None


async def test_a_registered_entity_without_aliases_is_matched_by_its_name(
    hass: HomeAssistant,
) -> None:
    await _house(hass)
    registry = er.async_get(hass)
    entry = registry.async_get_or_create(
        "lock", "test", "2", suggested_object_id="shed"
    )
    hass.states.async_set(entry.entity_id, "locked", {"friendly_name": "Shed"})
    async_expose_entity(hass, "conversation", entry.entity_id, True)
    assert refused_words(hass, "open the shed") == "name"


async def test_the_refusal_is_still_spoken_when_its_translation_fails(
    hass: HomeAssistant,
    mock_hub_connection: FakeHubConnection,
    use_agent,
    loaded_entry: MockConfigEntry,
) -> None:
    await _house(hass)
    agent = use_agent(FakeAgent(lambda _: None))  # type: ignore[arg-type]
    with patch(
        "custom_components.thalovant.handler.async_action_speech",
        side_effect=RuntimeError("no translations"),
    ):
        response = await _ask(
            hass, mock_hub_connection, _request(utterance="open the front door")
        )
    assert response["response_type"] == "error"
    assert "sensitive actions are turned off" in response["speech"]
    assert not agent.inputs


async def test_an_alias_that_is_not_said_does_not_refuse(hass: HomeAssistant) -> None:
    await _house(hass)
    registry = er.async_get(hass)
    entry = registry.async_get_or_create(
        "lock", "test", "3", suggested_object_id="cellar"
    )
    hass.states.async_set(entry.entity_id, "locked", {"friendly_name": "Cellar"})
    async_expose_entity(hass, "conversation", entry.entity_id, True)
    registry.async_update_entity(entry.entity_id, aliases={"vault"})
    assert refused_words(hass, "turn on the kitchen light") is None


@pytest.mark.parametrize(
    "text",
    ["oeffne die Wohnungstuer", "zet de achterdeuren open", "open the garagedoors"],
)
async def test_a_compound_word_ends_in_the_noun(hass: HomeAssistant, text: str) -> None:
    await _house(hass)
    assert refused_words(hass, text) == "noun"


@pytest.mark.parametrize(
    "name",
    [
        "Garage door",
        "Gate opener",
        "Porte de garage",
        "Front door",
        "Garagentor",
        "Porte d'entrée",
        "Puerta del garaje",
        "Porta del garage",
        "Porta da garagem",
        "Deuropener",
        "Apricancello",
        "Garagentoröffner",
        "Türöffner",
        "Left garage door",
        "Garage door 1",
        "Open garage",
        "Ouvrir le portail",
    ],
)
async def test_a_relay_named_as_an_opener_is_a_door(
    hass: HomeAssistant, name: str
) -> None:
    assert await async_setup_component(hass, "homeassistant", {})
    hass.states.async_set("switch.relay", "off", {"friendly_name": name})
    async_expose_entity(hass, "conversation", "switch.relay", True)
    assert refused_words(hass, f"turn on the {name}") == "name"


@pytest.mark.parametrize(
    "name", ["Garage light", "Door chime", "Garage freezer", "Entry fan", "Coffee"]
)
async def test_a_switch_beside_a_door_is_not_a_door(
    hass: HomeAssistant, name: str
) -> None:
    assert await async_setup_component(hass, "homeassistant", {})
    hass.states.async_set("switch.other", "off", {"friendly_name": name})
    async_expose_entity(hass, "conversation", "switch.other", True)
    assert refused_words(hass, f"turn on the {name}") is None


async def _runnables(hass: HomeAssistant, lock_area: str | None = None) -> None:
    """Scripts, scenes, a group and an automation; none of their targets is exposed."""
    assert await async_setup_component(hass, "homeassistant", {})
    registry = er.async_get(hass)
    lock = registry.async_get_or_create("lock", "test", "1", suggested_object_id="side")
    if lock_area:
        area = ar.async_get(hass).async_get_or_create(lock_area)
        registry.async_update_entity(lock.entity_id, area_id=area.id)
    hass.states.async_set(lock.entity_id, "locked", {"friendly_name": "Side"})
    hass.states.async_set("light.hall", "off", {"friendly_name": "Hall light"})

    def unlock(target: dict) -> dict:
        return {"action": "lock.unlock", "target": target}

    light_on = {"action": "light.turn_on", "target": {"entity_id": "light.hall"}}
    assert await async_setup_component(
        hass,
        "script",
        {
            "script": {
                "leaving": {
                    "alias": "Leaving",
                    "sequence": [unlock({"entity_id": lock.entity_id})],
                },
                "outer": {
                    "alias": "Outer",
                    "sequence": [
                        {
                            "action": "script.turn_on",
                            "target": {"entity_id": "script.leaving"},
                        }
                    ],
                },
                "by_area": {
                    "alias": "By area",
                    "sequence": [unlock({"area_id": "porch"})],
                },
                "reading": {"alias": "Reading", "sequence": [light_on]},
            }
        },
    )
    assert await async_setup_component(
        hass,
        "scene",
        {
            "scene": [
                {"name": "Arrival", "entities": {lock.entity_id: "unlocked"}},
                {"name": "Evening", "entities": {"light.hall": "on"}},
            ]
        },
    )
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": {
                "id": "night",
                "alias": "Night watch",
                "triggers": [],
                "actions": [unlock({"entity_id": lock.entity_id})],
            }
        },
    )
    await hass.async_block_till_done()
    hass.states.async_set(
        "group.everything",
        "off",
        {"friendly_name": "Everything", "entity_id": [lock.entity_id, "light.hall"]},
    )
    for entity_id in (
        "script.leaving",
        "script.outer",
        "script.by_area",
        "script.reading",
        "scene.arrival",
        "scene.evening",
        "automation.night_watch",
        "group.everything",
        "light.hall",
    ):
        assert hass.states.get(entity_id) is not None, entity_id
        async_expose_entity(hass, "conversation", entity_id, True)


@pytest.mark.parametrize(
    "text",
    [
        "run Leaving",
        "activate Outer",
        "lance Leaving",
        "activate Arrival",
        "turn off Night watch",
        "turn off everything",
        "run By area",
    ],
)
async def test_what_acts_on_a_lock_is_refused_by_name(
    hass: HomeAssistant, text: str
) -> None:
    await _runnables(hass, lock_area="porch")
    assert refused_words(hass, text) == "name"


@pytest.mark.parametrize(
    "text",
    ["run Reading", "activate Evening", "turn on the hall light", "open the door"],
)
async def test_what_leaves_locks_alone_still_runs(
    hass: HomeAssistant, text: str
) -> None:
    await _runnables(hass)
    assert refused_words(hass, text) is None


async def test_a_member_that_does_not_exist_is_passed_over(
    hass: HomeAssistant,
) -> None:
    assert await async_setup_component(hass, "homeassistant", {})
    hass.states.async_set(
        "group.gone", "off", {"friendly_name": "Gone", "entity_id": ["lock.nowhere"]}
    )
    async_expose_entity(hass, "conversation", "group.gone", True)
    assert refused_words(hass, "turn on gone") is None


async def _steps_house(hass: HomeAssistant, sequence: list, **extra: dict) -> None:
    """One exposed script "Errand" with these steps; a lock, a light, a lock-free relay."""
    assert await async_setup_component(hass, "homeassistant", {})
    registry = er.async_get(hass)
    area = ar.async_get(hass).async_get_or_create("hallway")
    lock = registry.async_get_or_create("lock", "test", "9", suggested_object_id="side")
    registry.async_update_entity(lock.entity_id, area_id=area.id)
    light = registry.async_get_or_create(
        "light", "test", "9", suggested_object_id="hall"
    )
    registry.async_update_entity(light.entity_id, area_id=area.id)
    hass.states.async_set("lock.side", "locked", {"friendly_name": "Side"})
    hass.states.async_set("light.hall", "off", {"friendly_name": "Hall light"})
    hass.states.async_set("switch.security", "off", {"friendly_name": "Security light"})
    assert await async_setup_component(
        hass,
        "script",
        {
            "script": {
                "errand": {"alias": "Errand", "sequence": sequence},
                "inner": {
                    "alias": "Inner",
                    "sequence": [
                        {"action": "lock.unlock", "target": {"entity_id": "lock.side"}}
                    ],
                },
            },
            **extra,
        },
    )
    await hass.async_block_till_done()
    async_expose_entity(hass, "conversation", "script.errand", True)


def _lock_id(hass: HomeAssistant) -> str:
    return er.async_get(hass).async_get("lock.side").id


@pytest.mark.parametrize(
    "step",
    [
        {"action": "script.inner"},
        {"action": "lock.unlock", "target": {"entity_id": "all"}},
        {"action": "lock.unlock", "data": {"entity_id": "lock.side"}},
        {"action": "lock.unlock", "target": {"area_id": "hallway"}},
        {"action": "homeassistant.turn_on", "target": {"area_id": "hallway"}},
        {"action": "scene.apply", "data": {"entities": {"lock.side": "unlocked"}}},
        {
            "choose": [
                {
                    "conditions": [],
                    "sequence": [
                        {"action": "lock.unlock", "target": {"entity_id": "lock.side"}}
                    ],
                }
            ]
        },
    ],
)
async def test_every_way_a_script_reaches_a_lock(
    hass: HomeAssistant, step: dict
) -> None:
    await _steps_house(hass, [step])
    assert refused_words(hass, "run the errand") == "name"


async def test_a_registry_id_and_a_device_action_are_followed(
    hass: HomeAssistant,
) -> None:
    await _steps_house(hass, [{"delay": 0}])
    lock = _lock_id(hass)
    for step in (
        {"action": "lock.unlock", "target": {"entity_id": lock}},
        {"device_id": "d", "domain": "lock", "type": "unlock", "entity_id": lock},
        {"scene": "scene.nowhere", "action": "lock.unlock", "entity_id": "lock.side"},
    ):
        assert "lock.side" in _called(hass, step)


@pytest.mark.parametrize(
    "step",
    [
        {"action": "light.turn_off", "target": {"area_id": "hallway"}},
        {"condition": "state", "entity_id": "lock.side", "state": "locked"},
        {
            "if": [{"condition": "state", "entity_id": "lock.side", "state": "locked"}],
            "then": [{"action": "light.turn_on", "target": {"entity_id": "all"}}],
        },
        {"action": "switch.turn_on", "target": {"entity_id": "switch.security"}},
    ],
)
async def test_what_a_script_only_reads_or_cannot_touch_stays_allowed(
    hass: HomeAssistant, step: dict
) -> None:
    await _steps_house(hass, [step])
    assert refused_words(hass, "run the errand") is None


async def test_a_trigger_is_not_an_action(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, "homeassistant", {})
    hass.states.async_set("lock.side", "locked", {"friendly_name": "Side"})
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": {
                "id": "porch",
                "alias": "Porch light",
                "triggers": [{"trigger": "state", "entity_id": "lock.side"}],
                "actions": [
                    {"action": "light.turn_on", "target": {"entity_id": "light.porch"}}
                ],
            }
        },
    )
    await hass.async_block_till_done()
    async_expose_entity(hass, "conversation", "automation.porch_light", True)
    assert refused_words(hass, "turn on the porch light") is None


async def test_a_scene_is_refused_by_its_name_as_said_only(
    hass: HomeAssistant,
) -> None:
    assert await async_setup_component(hass, "homeassistant", {})
    hass.states.async_set("lock.side", "locked", {"friendly_name": "Side"})
    hass.states.async_set(
        "group.zha",
        "off",
        {"friendly_name": "Good evening", "group_entities": ["lock.side", 4]},
    )
    async_expose_entity(hass, "conversation", "group.zha", True)
    assert refused_words(hass, "good evening") == "name"
    assert refused_words(hass, "good work, turn on the hall light this evening") is None


@pytest.mark.parametrize(
    "step",
    [
        {"action": "light.turn_off", "target": {"area_id": "hallway"}},
        {"action": "scene.turn_on", "target": {"area_id": "hallway"}},
        {"action": "homeassistant.turn_off", "target": {"entity_id": "script.inner"}},
        {
            "condition": "device",
            "device_id": "d",
            "domain": "lock",
            "type": "is_locked",
            "entity_id": "lock.side",
        },
        {
            "trigger": "device",
            "device_id": "d",
            "domain": "lock",
            "type": "unlocked",
            "entity_id": "lock.side",
        },
    ],
)
async def test_a_step_that_cannot_open_anything_reaches_no_lock(
    hass: HomeAssistant, step: dict
) -> None:
    await _steps_house(hass, [{"delay": 0}])
    area = ar.async_get(hass).async_get_area_by_name("hallway")
    registry = er.async_get(hass)
    registry.async_update_entity("script.inner", area_id=area.id)
    assert not _called(hass, step) & {"lock.side", "script.inner"}


async def test_a_renamed_script_called_as_an_action_is_followed(
    hass: HomeAssistant,
) -> None:
    await _steps_house(hass, [{"delay": 0}])
    er.async_get(hass).async_update_entity(
        "script.inner", new_entity_id="script.front_entry"
    )
    await hass.async_block_till_done()
    assert "script.front_entry" in _called(hass, {"action": "script.inner"})


async def test_opening_a_blind_group_that_holds_a_garage_is_sensitive(
    hass: HomeAssistant,
) -> None:
    assert await async_setup_component(hass, "homeassistant", {})
    hass.states.async_set("cover.garage", "closed", {"device_class": "garage"})
    hass.states.async_set(
        "cover.all", "closed", {"device_class": "blind", "entity_id": ["cover.garage"]}
    )
    group = hass.states.get("cover.all")
    assert reaches_sensitive(hass, group)
    assert not reaches_sensitive(hass, group, closing=True)
