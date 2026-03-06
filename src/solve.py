import html
import sys
import xml.etree.ElementTree as ET
import requests

EX = "http://example.org/zb/"
P_HAS_AUTHOR = f"<{EX}hasAuthor>"
P_HAS_MSC = f"<{EX}hasMSC>"
P_YEAR = f"<{EX}year>"
P_SUBCLASS = f"<{EX}subClassOf>"

# Use localhost (your Blazegraph is on the same machine)
BLAZEGRAPH_ENDPOINT = "http://localhost:9999/blazegraph/namespace/kb/sparql"

def sparql(query: str):
    r = requests.get(
        BLAZEGRAPH_ENDPOINT,
        params={"query": query},
        headers={"Accept": "application/sparql-results+json"},
        timeout=900,
    )
    r.raise_for_status()
    return r.json()

def msc_prefix(uri: str) -> str:
    # uri is like https://zbmath.org/classification/?q=cc%3A03B
    return uri  # already a prefix for subclasses

def msc_doc_count(target_uri: str) -> int:
    pref = msc_prefix(target_uri)
    q = f"""
SELECT (COUNT(DISTINCT ?doc) AS ?n) WHERE {{
  ?doc <http://example.org/zb/hasMSC> ?c .
  FILTER( STRSTARTS(STR(?c), "{pref}") )
}}
"""
    res = sparql(q)
    return int(res["results"]["bindings"][0]["n"]["value"])

def bindings_uris(res_json, var):
    out = []
    for b in res_json.get("results", {}).get("bindings", []):
        if var in b:
            out.append(b[var]["value"])
    return out

def q_coauthors(author_uri: str) -> str:
    return f"""
SELECT DISTINCT ?co WHERE {{
  ?doc {P_HAS_AUTHOR} <{author_uri}> .
  ?doc {P_HAS_AUTHOR} ?co .
  FILTER(?co != <{author_uri}>)
}}
"""

def q_msc_intersection(class_uris):
    # Use VALUES and GROUP BY to avoid multiple EXISTS joins
    values = " ".join(f'"{u}"' for u in class_uris)  # prefixes as strings
    k = len(class_uris)

    return f"""
SELECT ?doc WHERE {{
  VALUES ?pref {{ {values} }}
  ?doc <http://example.org/zb/hasMSC> ?c .
  FILTER( STRSTARTS(STR(?c), ?pref) )
}}
GROUP BY ?doc
HAVING (COUNT(DISTINCT ?pref) = {k})
"""


def q_ancestor_collab(year: str) -> str:
    return f"""
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
SELECT DISTINCT ?doc WHERE {{
  # year match (datatype-independent)
  ?doc {P_YEAR} ?y .
  FILTER(STR(?y) = "{year}")

  # two different coauthors
  ?doc {P_HAS_AUTHOR} ?a .
  ?doc {P_HAS_AUTHOR} ?b .
  FILTER(?a != ?b)

  # Wikidata persons mapped via full zbMATH author URI
  ?wa wdt:P1556 ?a .
  ?wb wdt:P1556 ?b .

  # advisor -> student transitive closure
  FILTER( EXISTS {{ ?wa (wdt:P185)+ ?wb }} || EXISTS {{ ?wb (wdt:P185)+ ?wa }} )
}}


"""

def solve(problems_xml: str, out_xml: str):
    tree = ET.parse(problems_xml)
    root = tree.getroot()

    sol_root = ET.Element("Solutions")

    for prob in root.findall(".//Problem"):
        pid = prob.get("id")
        ptype = prob.get("type")
        sol = ET.SubElement(sol_root, "Solution", {"id": pid})

        if ptype == "coauthors":
            author = prob.findtext("Author").strip()
            query = q_coauthors(author)
            ET.SubElement(sol, "Query").text = query

            res = sparql(query)
            for uri in bindings_uris(res, "co"):
                ET.SubElement(sol, "Author").text = uri

        elif ptype == "msc-intersection":
            classes = [c.text.strip() for c in prob.findall("Classification")]
            query = q_msc_intersection(classes)
            ET.SubElement(sol, "Query").text = query

            res = sparql(query)
            for uri in bindings_uris(res, "doc"):
                ET.SubElement(sol, "Paper").text = uri

        elif ptype == "ancestor-collab":
            year = prob.findtext("Year").strip()
            query = q_ancestor_collab(year)
            ET.SubElement(sol, "Query").text = query

            res = sparql(query)
            for uri in bindings_uris(res, "doc"):
                ET.SubElement(sol, "Paper").text = uri
        else:
            raise ValueError(f"Unknown problem type: {ptype}")

    ET.ElementTree(sol_root).write(out_xml, encoding="utf-8", xml_declaration=True)
    print(f"Wrote {out_xml}")

def count_docs_for_msc(cu: str) -> int:
    q = f"""
SELECT (COUNT(DISTINCT ?doc) AS ?n) WHERE {{
  ?doc <http://example.org/zb/hasMSC> ?c .
  FILTER( ?c = <{cu}> || EXISTS {{ ?c (<http://example.org/zb/subClassOf>)* <{cu}> }} )
}}
"""
    res = sparql(q)
    n = res["results"]["bindings"][0]["n"]["value"]
    return int(n)

if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python src/solve.py <problems-*.xml> <out/solutions-*.xml>")
        sys.exit(1)
    solve(sys.argv[1], sys.argv[2])
