"""Create a fictional PDF for the signed-in release demo."""

import argparse
from pathlib import Path

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject


def fictional_contract(path: Path) -> None:
    writer = PdfWriter()
    font = writer._add_object(DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
        NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
    }))
    for lines in [
        ["Convention fictive Atlas / Cèdre", "Page de garde du dossier de démonstration.",
         "Les noms et conditions de cette convention sont fictifs."],
        ["Article 6 - Résiliation", "Pour résilier le contrat, le préavis obligatoire est de 37 jours calendaires.",
         "Le préavis commence à la réception de la notification écrite."],
    ]:
        page = writer.add_blank_page(width=612, height=792)
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
        })
        stream = DecodedStreamObject()
        stream.set_data("\n".join(f"BT /F1 14 Tf 48 {728-i*28} Td ({line}) Tj ET"
                                  for i, line in enumerate(lines)).encode("cp1252"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    with path.open("xb") as output:
        writer.write(output)



if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="New PDF output path")
    fictional_contract(parser.parse_args().path)
