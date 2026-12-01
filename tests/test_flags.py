from jcfportable.flags import flag_code, flag_file
from jcfportable.updater_core import is_newer


def test_flags():
    assert flag_code("France") == "fr"
    assert flag_code("Fed. Rep. of Germany") == "de"
    assert flag_code("Faroe Is.") == "fo"
    assert flag_file("Spain").name == "es.png"
    assert flag_code("") is None


def test_versions():
    assert is_newer("0.7.0", "0.6.9")
    assert not is_newer("0.7.0", "0.7.0")
