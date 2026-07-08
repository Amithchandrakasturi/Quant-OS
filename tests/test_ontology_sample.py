from pathlib import Path

from quant_os.ontology import validate_ontology


def test_v0_1_ontology_validates() -> None:
    report = validate_ontology(Path("ontology/v0.1"))
    assert report.ok, "\n".join(report.lines())
