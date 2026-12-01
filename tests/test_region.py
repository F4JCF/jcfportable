"""Bandes autorisées selon la région IARU de l'opérateur."""
from jcfportable import bands, commands


def test_region_limits():
    assert bands.band_in_region(7150, 1) == "40m"
    assert bands.band_in_region(7250, 1) is None
    assert bands.band_in_region(7250, 2) == "40m"
    assert bands.band_in_region(3850, 1) is None and bands.band_in_region(3850, 3) == "80m"
    assert bands.band_in_region(70200, 1) == "4m" and bands.band_in_region(70200, 2) is None
    assert bands.band_in_region(145500, 1) == "2m" and bands.band_in_region(147000, 1) is None
    assert "4m" not in bands.bands_for_region(2)
    assert "hors de la bande 40m en Région 1" in bands.out_of_region_message(7250, 1)
    assert "n'est pas attribuée" in bands.out_of_region_message(70200, 2)


def test_region_detection():
    assert bands.region_for_dxcc({"cont": "EU", "name": "France"}) == 1
    assert bands.region_for_dxcc({"cont": "NA", "name": "United States"}) == 2
    assert bands.region_for_dxcc({"cont": "AS", "name": "Asiatic Russia"}) == 1
    assert bands.region_for_dxcc({"cont": "AS", "name": "Japan"}) == 3
    assert bands.region_for_latlon(43.6, 7.0) == 1
    assert bands.region_for_latlon(40.0, -75.0) == 2
    assert bands.region_for_latlon(-33.0, 151.0) == 3


def test_commands_respect_region():
    p = commands.parse
    assert p("7.150", None, 1).kind == "freq"
    c = p("7.250", None, 1)
    assert c.kind == "error" and "Région 1" in c.message
    assert p("7.250", None, 2).kind == "freq"
    assert p("4m", None, 2).kind == "error"
    assert p("4m", None, 1).kind == "band"
    assert p(".250", 7150, 1).kind == "error"     # 7.150 -> 7.250 refusé en Région 1
    assert p("14.400", None, 1).kind == "error"
    assert p("14.400") is None or p("14.400").kind != "freq"   # sans région : pas une fréquence
    assert p("F4JCF", None, 1) is None
