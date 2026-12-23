from types import SimpleNamespace

import pytest

from ui.main_window import MainWindow


@pytest.mark.parametrize(
    ("team_a", "team_b", "expected"),
    [
        ("Felipe Chan", "Tung Name?", "Felipe Chan_Tung Name__2026-12-22"),
        ("A/B", 'C:D*E|"<>\\', "A_B_C_D_E______2026-12-22"),
        ("A\x01B", "C", "A_B_C_2026-12-22"),
        ("羽毛球", "Team 2", "羽毛球_Team 2_2026-12-22"),
        ("", "", "A_B_2026-12-22"),
    ],
)
def test_default_filename_is_safe(team_a, team_b, expected):
    window = SimpleNamespace(
        edt_team_a=SimpleNamespace(text=lambda: team_a),
        edt_team_b=SimpleNamespace(text=lambda: team_b),
        edt_match_date=SimpleNamespace(
            date=lambda: SimpleNamespace(toString=lambda fmt: "2026-12-22")
        ),
    )

    assert MainWindow.get_default_filename_stem(window) == expected
