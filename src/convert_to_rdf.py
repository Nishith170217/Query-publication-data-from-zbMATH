import bz2
import re
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

EX = "http://example.org/zb/"  # your namespace
XSD = "http://www.w3.org/2001/XMLSchema#"

P_HAS_AUTHOR = f"<{EX}hasAuthor>"
P_HAS_MSC = f"<{EX}hasMSC>"
P_HAS_KEYWORD = f"<{EX}hasKeyword>"
P_YEAR = f"<{EX}year>"
P_SUBCLASS = f"<{EX}subClassOf>"

def doc_uri(doc_id: str) -> str:
    return f"<https://zbmath.org/?q=an%3A{doc_id}>"

def author_uri(author_id: str) -> str:
    return f"<https://zbmath.org/authors/?q=ai%3A{author_id}>"

def msc_uri(code: str) -> str:
    return f"<https://zbmath.org/classification/?q=cc%3A{code}>"

def keyword_uri(keyword: str) -> str:
    # encode keyword for ut: query (spaces become +)
    k = urllib.parse.quote_plus(keyword)
    return f"<https://zbmath.org/?q=ut%3A{k}>"

def msc_parents(code: str):
    """
    Best-effort parent generation so that:
    20F10 -> 20F -> 20
    47B65 -> 47B -> 47
    """
    code = code.strip()
    parents = []
    # If code starts with 2 digits, take them as top-level
    m = re.match(r"^(\d{2})(.*)$", code)
    if not m:
        return parents
    top = m.group(1)
    if code != top:
        parents.append(top)

    # If third character is a letter, 47B65 -> 47B
    if len(code) >= 3 and code[:2].isdigit() and code[2].isalpha():
        mid = code[:3]
        if code != mid:
            parents.insert(0, mid)  # closer parent first

    # For codes like 20F10, mid is 20F
    if len(code) >= 3 and code[:2].isdigit() and code[2].isalpha():
        mid = code[:3]
        if mid not in parents and code != mid:
            parents.insert(0, mid)

    # Ensure ordering from immediate to broader:
    # e.g., [47B, 47] for 47B65
    # e.g., [20F, 20] for 20F10
    if parents and parents[0] == top and len(parents) > 1:
        parents = list(reversed(parents))
    return parents

def open_xml(path: Path):
    if path.suffixes[-2:] == [".xml", ".bz2"]:
        return bz2.open(path, "rb")
    return open(path, "rb")

def main():
    if len(sys.argv) != 3:
        print("Usage: python convert_to_rdf.py <input_xml_or_xml.bz2> <output_ttl>")
        sys.exit(1)

    in_path = Path(sys.argv[1])
    out_path = Path(sys.argv[2])
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # namespaces in the XML
    NS = {
        "oai": "http://www.openarchives.org/OAI/2.0/",
        "zb": "https://zbmath.org/zbmath/elements/1.0/",
    }

    # Stream parse: iterate over end of record elements
    with open_xml(in_path) as f, open(out_path, "w", encoding="utf-8") as out:
        out.write(f"@prefix ex: <{EX}> .\n")
        out.write(f"@prefix xsd: <{XSD}> .\n\n")

        context = ET.iterparse(f, events=("end",))
        count = 0

        for event, elem in context:
            # Each record ends at </record>
            if elem.tag.endswith("record"):
                # Find inside metadata the zbmath payload
                zbnode = elem.find(".//zb:document_id/..", NS)
                if zbnode is None:
                    elem.clear()
                    continue

                did_el = zbnode.find("zb:document_id", NS)
                year_el = zbnode.find("zb:publication_year", NS)

                if did_el is None or did_el.text is None:
                    elem.clear()
                    continue

                did = did_el.text.strip()
                D = doc_uri(did)

                # year
                if year_el is not None and year_el.text:
                    y = year_el.text.strip()
                    out.write(f"{D} {P_YEAR} \"{y}\"^^<http://www.w3.org/2001/XMLSchema#gYear> .\n")

                # authors
                for a in zbnode.findall("zb:author_ids/zb:author_id", NS):
                    if a.text:
                        A = author_uri(a.text.strip())
                        out.write(f"{D} {P_HAS_AUTHOR} {A} .\n")

                # classifications
                for c in zbnode.findall("zb:classifications/zb:classification", NS):
                    if c.text:
                        code = c.text.strip()
                        C = msc_uri(code)
                        out.write(f"{D} {P_HAS_MSC} {C} .\n")
                        # add subclass chain
                        parents = msc_parents(code)
                        prev = code
                        for p in parents:
                            out.write(f"{msc_uri(prev)} {P_SUBCLASS} {msc_uri(p)} .\n")
                            prev = p

                # keywords
                for k in zbnode.findall("zb:keywords/zb:keyword", NS):
                    if k.text:
                        K = keyword_uri(k.text.strip())
                        out.write(f"{D} {P_HAS_KEYWORD} {K} .\n")

                out.write("\n")
                count += 1
                if count % 10000 == 0:
                    print(f"Processed {count} records...")

                elem.clear()

        print(f"Done. Wrote RDF for {count} records to {out_path}")

if __name__ == "__main__":
    main()