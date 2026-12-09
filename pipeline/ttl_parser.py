"""Minimal, dependency-free Turtle reader for the ISO 14224 TTL files.

Supports what the supplied files use: @prefix, IRIs, prefixed names, 'a',
string literals (incl. triple-quoted) with @lang / ^^datatype, ';' ',' '.',
blank-node property lists [ ... ] and collections ( ... ).
Returns a list of (subject, predicate, object) triples. Objects are either a
str (IRI / prefixed-name expanded), a Literal, a BNode id or a python list.
rdflib can replace this module 1:1 if you prefer a full RDF stack.
"""
import re
from dataclasses import dataclass

@dataclass(frozen=True)
class Literal:
    value: str
    lang: str = ""
    datatype: str = ""

TOKEN = re.compile(r'''
    (?P<ws>\s+)
  | (?P<comment>\#[^\n]*)
  | (?P<iri><[^>\s]*>)
  | (?P<lit3>"""(?:.|\n)*?""")
  | (?P<lit>"(?:\\.|[^"\\])*")
  | (?P<lang>@[A-Za-z][A-Za-z0-9-]*)
  | (?P<dt>\^\^)
  | (?P<punct>[;,.\[\]()])
  | (?P<pname>[A-Za-z0-9_\-]*:[A-Za-z0-9_\-.]*[A-Za-z0-9_\-]|[A-Za-z0-9_\-]*:)
  | (?P<word>[A-Za-z_][A-Za-z0-9_\-]*)
''', re.X)

def tokenize(text):
    pos, out = 0, []
    while pos < len(text):
        m = TOKEN.match(text, pos)
        if not m:
            raise SyntaxError(f"Cannot tokenize near: {text[pos:pos+60]!r}")
        kind = m.lastgroup
        if kind not in ("ws", "comment"):
            out.append((kind, m.group()))
        pos = m.end()
    return out

def parse(text):
    toks = tokenize(text)
    prefixes, triples = {}, []
    i = 0
    bn = [0]

    def expand(tok):
        kind, val = tok
        if kind == "iri":
            return val[1:-1]
        if kind == "pname":
            p, local = val.split(":", 1)
            return prefixes.get(p, p + ":") + local
        if kind == "word" and val == "a":
            return "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
        raise SyntaxError(f"Unexpected token {tok}")

    def obj():
        nonlocal i
        kind, val = toks[i]
        if kind in ("lit", "lit3"):
            s = val[3:-3] if kind == "lit3" else bytes(val[1:-1], "utf-8").decode("unicode_escape")
            i += 1
            lang = dt = ""
            if i < len(toks) and toks[i][0] == "lang":
                lang = toks[i][1][1:]; i += 1
            elif i < len(toks) and toks[i][0] == "dt":
                i += 1; dt = expand(toks[i]); i += 1
            return Literal(s, lang, dt)
        if val == "[":
            i += 1
            bn[0] += 1
            node = f"_:b{bn[0]}"
            if toks[i][1] != "]":
                pred_list(node)
            assert toks[i][1] == "]", toks[i]
            i += 1
            return node
        if val == "(":
            i += 1
            items = []
            while toks[i][1] != ")":
                items.append(obj())
            i += 1
            return items
        i += 1
        return expand((kind, val))

    def pred_list(subj):
        nonlocal i
        while True:
            pred = expand(toks[i]); i += 1
            while True:
                triples.append((subj, pred, obj()))
                if toks[i][1] == ",":
                    i += 1; continue
                break
            if toks[i][1] == ";":
                while i < len(toks) and toks[i][1] == ";":
                    i += 1
                if toks[i][1] in (".", "]"):
                    return
                continue
            return

    while i < len(toks):
        kind, val = toks[i]
        if kind == "lang" and val == "@prefix":
            p = toks[i + 1][1].rstrip(":")
            prefixes[p] = toks[i + 2][1][1:-1]
            i += 4  # @prefix p: <iri> .
            continue
        subj = obj()
        pred_list(subj)
        assert toks[i][1] == ".", f"Expected '.', got {toks[i]}"
        i += 1
    return triples, prefixes
