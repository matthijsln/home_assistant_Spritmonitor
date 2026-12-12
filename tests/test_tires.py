"""Tests for the tire set sensors, fed by the (unpublished) tires.json endpoint."""
from datetime import date

import pytest

from custom_components.spritmonitor import sensor as s
from custom_components.spritmonitor.const import API_TIRES_URL_TPL, DOMAIN

from .conftest import VEHICLE_ID, make_entry, mock_api, sensor_state, setup_entry

TIRES_URL = API_TIRES_URL_TPL.format(vehicle_id=VEHICLE_ID)

# As the API answers: a mounted set carries the current date as its remove_date.
SUMMER = {
    "id": 2, "type": "summertires", "install_date": "10.04.2026", "remove_date": "12.12.2026",
    "distance": "12927", "axle": "both", "name": "Michelin Pilot Sport 4S",
    "note": "VA: 225/40 R19\r\nHA: 255/35 R19",
}
WINTER = {
    "id": 1, "type": "wintertires", "install_date": "20.10.2025", "remove_date": "10.04.2026",
    "distance": "4100", "axle": "both", "name": "Pirelli Sottozero 3", "note": "",
}
TODAY = date(2026, 12, 12)


def data(tires, today=TODAY):
    return {"tires": tires, "tires_date": today}


def test_mounted_set_is_the_one_removed_today():
    assert s.get_mounted_tire_sets(data([WINTER, SUMMER])) == [SUMMER]
    assert s.current_tires_name(data([WINTER, SUMMER])) == "Michelin Pilot Sport 4S"
    assert s.current_tire_season(data([WINTER, SUMMER])) == "summertires"
    assert s.current_tire_distance(data([WINTER, SUMMER])) == 12927.0


def test_a_day_later_nothing_is_mounted():
    # Fetched the next day, a remove_date of yesterday means the set came off
    assert s.get_mounted_tire_sets(data([WINTER, SUMMER], date(2026, 12, 13))) == []
    assert s.current_tires_name(data([WINTER, SUMMER], date(2026, 12, 13))) is None


def test_changed_today_keeps_the_newest_set():
    winter_on = {**WINTER, "id": 3, "install_date": "12.12.2026", "remove_date": "12.12.2026", "distance": "0"}
    assert s.get_mounted_tire_sets(data([WINTER, SUMMER, winter_on])) == [winter_on]
    assert s.current_tire_season(data([WINTER, SUMMER, winter_on])) == "wintertires"


def test_sets_per_axle():
    front = {**SUMMER, "id": 4, "axle": "front", "name": "Front"}
    rear = {**SUMMER, "id": 5, "axle": "rear", "name": "Rear", "install_date": "01.05.2026"}
    assert s.get_mounted_tire_sets(data([front, rear])) == [rear, front]
    assert s.current_tires_name(data([front, rear])) == "Front / Rear"
    # Split from one set, both axles keep its name: shown once
    assert s.current_tires_name(data([{**front, "name": "PS4S"}, {**rear, "name": "PS4S"}])) == "PS4S"


def test_one_axle_re_shod_on_the_day_of_a_change():
    """Old winter set back on, with new tires on the rear axle, all entered the same day.

    Spritmonitor splits the earlier both-axle set into a front and a rear entry when a set is
    added for one axle; on the day itself every one of them carries today as its remove_date.
    """
    day = date(2026, 12, 13)
    summer = {**SUMMER, "remove_date": "13.12.2026"}
    old_front = {**WINTER, "id": 10, "install_date": "13.12.2026", "remove_date": "13.12.2026", "axle": "front", "distance": "0"}
    old_rear = {**WINTER, "id": 11, "install_date": "13.12.2026", "remove_date": "13.12.2026", "axle": "rear", "distance": "0"}
    new_rear = {**WINTER, "id": 12, "install_date": "13.12.2026", "remove_date": "13.12.2026", "axle": "rear",
                "distance": "0", "name": "New rear"}
    for order in ([summer, old_front, old_rear, new_rear], [new_rear, old_rear, old_front, summer]):
        assert s.get_mounted_tire_sets(data(order, day)) == [new_rear, old_front]
    assert s.current_tire_season(data([summer, old_front, old_rear, new_rear], day)) == "wintertires"
    # The next day the split-off rear entry and the summer set have dropped off
    later = date(2026, 12, 14)
    old_rear["remove_date"] = summer["remove_date"] = "13.12.2026"
    old_front["remove_date"] = new_rear["remove_date"] = "14.12.2026"
    assert s.get_mounted_tire_sets(data([summer, old_front, old_rear, new_rear], later)) == [new_rear, old_front]


def test_missing_remove_date_counts_as_mounted():
    assert s.get_mounted_tire_sets(data([{**SUMMER, "remove_date": ""}])) == [{**SUMMER, "remove_date": ""}]


def test_future_install_date_is_not_mounted():
    assert s.get_mounted_tire_sets(data([{**SUMMER, "install_date": "01.01.2027"}])) == []


@pytest.mark.parametrize("value", [None, "", "abc"])
def test_bad_distance(value):
    assert s.current_tire_distance(data([{**SUMMER, "distance": value}])) is None


def test_unknown_season_is_none():
    assert s.current_tire_season(data([{**SUMMER, "type": "racingslicks"}])) is None


def test_attributes():
    attrs = s.tire_attributes(data([WINTER, SUMMER]))
    assert attrs["season"] == "summertires"
    assert attrs["install_date"] == "2026-04-10"
    assert attrs["axle"] == "both"
    assert attrs["note"] == "VA: 225/40 R19\r\nHA: 255/35 R19"
    assert [m["name"] for m in attrs["mounted"]] == ["Michelin Pilot Sport 4S"]
    assert attrs["mounted"][0]["install_odometer"] is None  # no fuel entries in this data
    assert [t["name"] for t in attrs["sets"]] == ["Michelin Pilot Sport 4S", "Pirelli Sottozero 3"]
    assert attrs["sets"][1] == {
        "name": "Pirelli Sottozero 3", "season": "wintertires", "axle": "both",
        "install_date": "2025-10-20", "remove_date": "2026-04-10", "distance": 4100.0, "note": None,
        "dot": None, "manufactured": None, "age_years": None, "mounted": False,
    }
    assert [t["name"] for t in attrs["unmounted"]] == ["Pirelli Sottozero 3"]
    assert attrs["sets"][0]["mounted"] is True
    assert s.tire_attributes({"tires": None}) is None


def test_install_odometer_from_the_newest_entry_on_the_set():
    entries = {
        "gas_refuelings": [
            {"id": 7, "date": "26.11.2026", "odometer": 149742, "tankid": 1},
            {"id": 6, "date": "01.11.2026", "odometer": 149000, "tankid": 1},
            {"id": 5, "date": "01.03.2026", "odometer": 136000, "tankid": 1},  # before the set went on
        ],
        "electric_charges": [{"id": 8, "date": "13.12.2026", "odometer": 150500, "tankid": 2}],  # after it came off
    }
    assert s.current_tires_install_odometer({**data([WINTER, SUMMER]), **entries}) == 149742 - 12927
    # A charge while the set is on counts too, and entries without an odometer are skipped
    entries["electric_charges"] = [{"id": 9, "date": "12.12.2026", "odometer": 149800}, {"id": 10, "date": "12.12.2026"}]
    assert s.current_tires_install_odometer({**data([WINTER, SUMMER]), **entries}) == 149800 - 12927


def test_install_odometer_per_axle():
    front = {**SUMMER, "id": 4, "axle": "front", "name": "Front", "distance": "12927"}
    rear = {**SUMMER, "id": 5, "axle": "rear", "name": "Rear", "install_date": "01.05.2026", "distance": "9000"}
    entries = {"gas_refuelings": [{"id": 7, "date": "26.11.2026", "odometer": 149742}]}
    mounted = s.tire_attributes({**data([front, rear]), **entries})["mounted"]
    assert [(m["axle"], m["install_odometer"]) for m in mounted] == [("front", 149742 - 12927), ("rear", 149742 - 9000)]


def test_install_odometer_needs_an_entry_and_a_distance():
    assert s.current_tires_install_odometer(data([SUMMER])) is None
    entries = {"gas_refuelings": [{"id": 1, "date": "26.11.2026", "odometer": 149742}]}
    assert s.current_tires_install_odometer({**data([{**SUMMER, "distance": ""}]), **entries}) is None
    assert s.current_tires_install_odometer({**data([], TODAY), **entries}) is None


async def test_tire_sensors(hass, aioclient_mock, freezer):
    freezer.move_to("2026-12-12 10:00:00+01:00")
    mock_api(aioclient_mock, extra={TIRES_URL: [WINTER, SUMMER]})
    assert await setup_entry(hass, make_entry())

    assert sensor_state(hass, "current_tires").state == "Michelin Pilot Sport 4S"
    season = sensor_state(hass, "current_tire_season")
    assert season.state == "summertires"
    assert season.attributes["options"] == ["summertires", "wintertires", "allyeartires"]
    distance = sensor_state(hass, "current_tire_distance")
    assert distance.state == "12927.0"
    assert distance.attributes["unit_of_measurement"] == "km"
    # Newest sample fueling (10.03.2026, odometer 1300) is before the set went on
    assert sensor_state(hass, "current_tires_install_odometer").state == "unknown"


async def test_tires_are_optional(hass, aioclient_mock):
    mock_api(aioclient_mock)
    aioclient_mock.get(TIRES_URL, status=404)
    entry = make_entry()
    assert await setup_entry(hass, entry)
    assert hass.data[DOMAIN][entry.entry_id].data["tires"] is None
    assert sensor_state(hass, "current_tires").state == "unknown"
    assert sensor_state(hass, "current_tire_season").state == "unknown"


# --- Fuel entries tagged with the tire type: how Spritmonitor itself tells which set is on ---

def fuelings(*rows):
    """(date, odometer, tire tag) rows as fuel entries."""
    return {"gas_refuelings": [
        {"id": i, "date": d, "odometer": o, "attributes": f"{tag},normal" if tag else ""}
        for i, (d, o, tag) in enumerate(rows, 1)
    ]}


SUMMER_2027 = {**SUMMER, "remove_date": "01.06.2027", "distance": "14100"}  # 12927 last year + 1173
WINTER_2026 = {**WINTER, "id": 3, "install_date": "13.12.2026", "remove_date": "10.04.2027", "distance": "6000"}


def test_tagged_entries_pick_the_type_on_the_car():
    # Back on summer tires next spring: both sets were "in use" up to now by their dates
    history = fuelings(
        ("26.11.2026", 149742, "summertires"), ("02.01.2027", 151500, "wintertires"),
        ("10.04.2027", 155742, "wintertires"), ("01.05.2027", 156300, "summertires"),
        ("01.06.2027", 156915, "summertires"),
    )
    d = {**data([SUMMER_2027, WINTER_2026], date(2027, 6, 1)), **history}
    assert s.mounted_tire_type(d) == "summertires"
    assert s.get_mounted_tire_sets(d) == [SUMMER_2027]
    # Total over both summers counts from a virtual start: 156915 - 14100
    assert s.current_tires_install_odometer(d) == 156915 - 14100
    # This season runs from the last winter-tagged entry, after which the change came
    assert s.tire_season_start_odometer(d) == 155742
    assert s.tire_attributes(d)["mounted_from"] == "fuel_entries"


def test_untagged_entries_are_not_counted_for_a_set():
    history = fuelings(("01.06.2027", 156915, "summertires"), ("05.06.2027", 157100, ""))
    d = {**data([SUMMER_2027], date(2027, 6, 5)), **history}
    assert s.current_tires_install_odometer(d) == 156915 - 14100


def test_first_season_starts_at_the_fitting():
    # No entry with another tire type: the season is the set's whole life so far
    history = fuelings(("01.06.2026", 140000, "summertires"), ("26.11.2026", 149742, "summertires"))
    d = {**data([SUMMER]), **history}
    assert s.tire_season_start_odometer(d) == s.current_tires_install_odometer(d) == 149742 - 12927


def test_split_axles_each_have_their_total_and_season():
    # Tomorrow: old winter tires on the front, new winter tires on the rear
    front = {**WINTER, "id": 10, "install_date": "13.12.2026", "remove_date": "20.01.2027", "axle": "front", "distance": "2500"}
    rear = {**WINTER, "id": 12, "install_date": "13.12.2026", "remove_date": "20.01.2027", "axle": "rear",
            "distance": "2500", "name": "New rear"}
    history = fuelings(
        ("26.11.2026", 149742, "summertires"), ("02.01.2027", 151000, "wintertires"),
        ("20.01.2027", 152242, "wintertires"),
    )
    d = {**data([SUMMER, front, rear], date(2027, 1, 20)), **history}
    mounted = s.tire_attributes(d)["mounted"]
    assert [(m["axle"], m["install_odometer"], m["season_start_odometer"]) for m in mounted] == [
        ("front", 152242 - 2500, 152242 - 2500), ("rear", 152242 - 2500, 152242 - 2500),
    ]
    # The fitting (149742) is after the last summer entry, so the season starts there too
    assert s.tire_season_start_odometer(d) == 149742


def test_axle_re_shod_mid_season_starts_its_own_season():
    old = {**WINTER, "id": 10, "install_date": "13.12.2026", "axle": "both", "distance": "4000", "remove_date": "01.03.2027"}
    new_rear = {**WINTER, "id": 12, "install_date": "01.02.2027", "axle": "rear", "distance": "1000",
                "name": "New rear", "remove_date": "01.03.2027"}
    history = fuelings(("26.11.2026", 149742, "summertires"), ("01.03.2027", 153742, "wintertires"))
    d = {**data([old, new_rear], date(2027, 3, 1)), **history}
    by_axle = {m["axle"]: m for m in s.tire_attributes(d)["mounted"]}
    assert by_axle["rear"]["season_start_odometer"] == 153742 - 1000
    assert by_axle["both"]["season_start_odometer"] == 149742


# --- Age from the DOT code in the note ---

@pytest.mark.parametrize(
    ("note", "codes"),
    [
        ("VA: 225/40 R19 93Y DOT 0826\r\nHA: 255/35 R19 96Y DOT 0826", ["0826"]),
        ("front DOT 3421, rear DOT 0823", ["3421", "0823"]),
        ("Front: DOT 3421\nRear: dot EX2X 9J 0823", ["3421", "0823"]),
        ("DOT 5926", []),  # no week 59
        ("bought used, age unknown", []),
        (None, []),
    ],
)
def test_dot_codes(note, codes):
    assert s.tire_dot_codes(note) == codes


def test_age_is_the_oldest_dot():
    winter = {**WINTER, "note": "Front: DOT 3421\nRear: DOT 0823"}
    info = s.tire_attributes(data([winter, SUMMER]))["unmounted"][0]
    assert info["dot"] == ["3421", "0823"]
    assert info["manufactured"] == "2021-08-23"  # Monday of week 34 of 2021, the older of the two
    assert info["age_years"] == 5.3


def test_unmounted_sets_after_a_split_and_a_change():
    # Summer split per axle, then winter on: both summer entries are off the car with their totals
    front = {**SUMMER, "id": 4, "axle": "front", "note": "225/40 R19 93Y DOT 0826"}
    rear = {**SUMMER, "id": 5, "axle": "rear", "note": "255/35 R19 96Y DOT 0826"}
    winter = {**WINTER, "id": 6, "install_date": "13.12.2026", "remove_date": "20.01.2027", "note": "DOT 3421"}
    history = fuelings(("26.11.2026", 149742, "summertires"), ("20.01.2027", 151000, "wintertires"))
    attrs = s.tire_attributes({**data([rear, front, winter], date(2027, 1, 20)), **history})
    assert [(t["axle"], t["season"]) for t in attrs["mounted"]] == [("both", "wintertires")]
    assert [(t["axle"], t["distance"], t["dot"]) for t in attrs["unmounted"]] == [
        ("front", 12927.0, ["0826"]), ("rear", 12927.0, ["0826"]),
    ]
