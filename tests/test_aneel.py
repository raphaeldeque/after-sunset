"""Number parsing for ANEEL files. The June prototype corrupted '.'-decimal coordinates."""

import math

import pytest

from pipeline.sources.aneel import parse_number


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("1.234,56", 1234.56),
        ("1234,56", 1234.56),
        ("-9,123456", -9.123456),
        ("-9.123456", -9.123456),  # the June bug turned this into -9123456
        ("-40.55", -40.55),
        ("1.234.567", 1234567.0),
        ("5000", 5000.0),
        (" 12,5 ", 12.5),
    ],
)
def test_parse_number(raw, expected):
    assert parse_number(raw) == pytest.approx(expected)


@pytest.mark.parametrize("raw", ["", None, "n/a", "-"])
def test_parse_number_missing(raw):
    assert math.isnan(parse_number(raw))


def test_siga_reads_utf8_names(tmp_path):
    from pipeline.sources.aneel import solar_plants

    header = (
        "SigTipoGeracao;DscFaseUsina;MdaPotenciaFiscalizadaKw;MdaPotenciaOutorgadaKw;NumCoordNEmpreendimento;"
        "NumCoordEEmpreendimento;DatEntradaOperacao;SigUFPrincipal;NomEmpreendimento"
    )
    rows = [
        "UFV;Operação;30000;30000;-9,4;-40,5;2022-01-10;PE;Usina São José",
        "UFV;Construção não iniciada;50000;50000;-9,5;-40,6;;PE;Projeto Nazaré",
        "EOL;Operação;20000;20000;-5,1;-36,2;2020-01-01;RN;Parque Eólico",
    ]
    f = tmp_path / "siga.csv"
    f.write_text("\n".join([header, *rows]), encoding="utf-8")
    out = solar_plants(f)
    assert list(out["name"]) == ["Usina São José"]  # solar, in operation, accents intact
    assert out["mw"].iloc[0] == 30.0
