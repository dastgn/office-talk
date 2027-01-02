from datetime import date

import pytest

from app.age import COUNTRY_CODES, age_on, is_old_enough, minimum_age

TODAY = date(2027, 1, 2)


@pytest.mark.parametrize(
    ("date_of_birth", "country", "allowed"),
    [
        (date(2011, 1, 2), "GB", True),  # 16 today
        (date(2011, 1, 3), "GB", False),  # 16 tomorrow
        (date(2011, 1, 2), "FR", True),
        (date(2011, 1, 2), "US", False),
        (date(2009, 1, 2), "US", True),  # 18 today
        (date(2009, 1, 3), "US", False),  # 18 tomorrow
        (date(2030, 1, 1), "GB", False),  # Not born yet
    ],
)
def test_age_limit(date_of_birth: date, country: str, allowed: bool) -> None:
    assert is_old_enough(date_of_birth, country, TODAY) is allowed


def test_leap_day_birthday_counts_from_1_march() -> None:
    born = date(2008, 2, 29)

    assert age_on(born, date(2026, 2, 28)) == 17
    assert age_on(born, date(2026, 3, 1)) == 18


@pytest.mark.parametrize("country", ["us", "UK", "USA", "ZZ", "", " US"])
def test_unknown_country_is_refused(country: str) -> None:
    with pytest.raises(ValueError, match="Unknown country"):
        minimum_age(country)


@pytest.mark.parametrize("territory", ["PR", "GU", "VI", "AS", "MP", "UM"])
def test_us_territories_are_18_plus(territory: str) -> None:
    assert is_old_enough(date(2009, 1, 2), territory, TODAY)  # 18 today
    assert not is_old_enough(date(2009, 1, 3), territory, TODAY)  # 18 tomorrow


def test_everywhere_else_is_16_plus() -> None:
    assert len(COUNTRY_CODES) == 249
    over_16 = {code for code in COUNTRY_CODES if minimum_age(code) != 16}
    assert over_16 == {"US", "PR", "GU", "VI", "AS", "MP", "UM"}
