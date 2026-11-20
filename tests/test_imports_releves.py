import pytest

import imports_releves



# ---------------------------------------------------------------------------
# N7 (audit nouvel utilisateur du 11-11-2026) : « 01/10/2026,12,571 » -- la
# virgule sert de séparateur ET de décimale -- donnait 12 kWh sans un mot.
# ---------------------------------------------------------------------------

def test_virgule_separateur_et_decimale_est_signalee_enphase():
    notes: list = []
    res = imports_releves.parse_enphase_texte(
        "Date,Production (kWh)\n01/10/2026,12,571\n", notes)
    assert res == {"01/10/2026": "12"}          # on ne devine pas...
    assert any("12,571" in n and "point-virgule" in n for n in notes)  # ...on le dit


def test_virgule_separateur_et_decimale_est_refusee_enedis():
    with pytest.raises(ValueError, match="12,571"):
        imports_releves.parse_enedis_csv_texte(
            "Date,Injection quotidienne (kWh)\n01/10/2026,12,571\n"
            "02/10/2026,8,250\n", [])


def test_fichier_virgule_normal_sans_remarque():
    notes: list = []
    imports_releves.parse_enphase_texte(
        "Date,Production (kWh)\n01/10/2026,12.5\n", notes)
    assert not any("point-virgule" in n for n in notes)
