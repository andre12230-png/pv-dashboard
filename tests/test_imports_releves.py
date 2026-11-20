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


# ---------------------------------------------------------------------------
# N18 (audit du 11-11-2026) : un ancien classeur .xls (binaire) donnait « Type
# de données introuvable : l'en-tête ne mentionne ni injection… », qui parle
# d'autre chose que du format.
# ---------------------------------------------------------------------------

_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600


@pytest.mark.parametrize("nom", ["releve.xls", "releve.XLS", "releve.xlsb",
                                 "releve.ods"])
def test_ancien_classeur_refuse_en_clair_reseau(tmp_path, nom):
    p = tmp_path / nom
    p.write_bytes(_OLE)
    with pytest.raises(ValueError, match=r"\.xlsx") as exc:
        imports_releves.parse_enedis_fichier(str(p), [])
    assert "n'est pas lu" in str(exc.value)
    assert "injection" not in str(exc.value).lower()


def test_ancien_classeur_refuse_en_clair_production(tmp_path):
    p = tmp_path / "rapport.xls"
    p.write_bytes(_OLE)
    with pytest.raises(ValueError, match=r"\.xlsx"):
        imports_releves.parse_enphase_fichier(str(p), [])


def test_fichier_texte_nomme_xls_reste_lu(tmp_path):
    # Certains portails nomment « .xls » un simple CSV : on ne le refuse pas.
    p = tmp_path / "export.xls"
    p.write_text("Date;Production (kWh)\n01/10/2026;12,5\n", encoding="utf-8")
    res = imports_releves.parse_enphase_fichier(str(p), [])
    assert res == {"Prod_Jour": {"01/10/2026": "12,5"}}
