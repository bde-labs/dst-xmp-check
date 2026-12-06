"""Load and inspect XMP without resolving external resources."""
import re
import xml.etree.ElementTree as ET
from xml.parsers import expat
from dataclasses import dataclass
from typing import Optional, TypedDict
from .vocabulary import BASE, ACTIVE, RETIRED, C2PA_ONLY, AI_TERMS, AI_CREATOR_EMPTY

RDF = 'http://www.w3.org/1999/02/22-rdf-syntax-ns#'
XML_NS = 'http://www.w3.org/XML/1998/namespace'
EXT = 'http://iptc.org/std/Iptc4xmpExt/2008-02-29/'
DC = 'http://purl.org/dc/elements/1.1/'
FIELDS = ('AISystemUsed', 'AISystemVersionUsed', 'AIPromptInformation', 'AIPromptWriterName')
LIMIT = 1_048_576
TERMS = {term.lower(): term for term in (*ACTIVE, *RETIRED)}

@dataclass
class Occurrence:
    value: str
    simple: bool


class Finding(TypedDict):
    file: str
    check_id: str
    severity: str
    message: str
    found: Optional[str]
    expected: str


def split_name(name: str) -> tuple[str, str]:
    if name.startswith('{'):
        namespace, local_name = name[1:].split('}', 1)
        return namespace, local_name
    return '', name


def is_simple_element(child: ET.Element) -> bool:
    if len(child) > 0:
        return False
    for key in child.attrib:
        ns, local = split_name(key)
        if ns == XML_NS or (ns, local) == (RDF, 'ID'):
            continue
        return False
    return True


class _DtdNotAllowed(Exception):
    pass


def _parse_xml_without_dtd(text: str) -> ET.Element:
    def reject_dtd(*_args: object) -> None:
        raise _DtdNotAllowed()

    guard = expat.ParserCreate(namespace_separator='}')
    guard.StartDoctypeDeclHandler = reject_dtd
    guard.EntityDeclHandler = reject_dtd
    guard.UnparsedEntityDeclHandler = reject_dtd
    guard.NotationDeclHandler = reject_dtd
    guard.ExternalEntityRefHandler = reject_dtd
    try:
        guard.Parse(text, True)
    except _DtdNotAllowed as exc:
        raise ValueError('DTD or entity declaration is not allowed') from exc
    except expat.ExpatError as exc:
        raise ValueError('invalid XML: ' + str(exc)) from exc
    try:
        return ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError('invalid XML: ' + str(exc)) from exc


def lint_bytes(data: bytes, file: str = '-') -> list[Finding]:
    if len(data) > LIMIT:
        raise ValueError('input exceeds 1 MiB')
    try:
        text = data.decode('utf-8').removeprefix('\ufeff')
    except UnicodeDecodeError as exc:
        raise ValueError('input is not UTF-8') from exc
    if not text.strip():
        raise ValueError('empty input')
    root = _parse_xml_without_dtd(text)
    if root.tag == '{%s}RDF' % RDF:
        rdf_nodes = [root]
    elif root.tag == '{adobe:ns:meta/}xmpmeta':
        rdf_nodes = root.findall('{%s}RDF' % RDF)
    else:
        raise ValueError('invalid XMP root element')
    values: dict[str, list[Occurrence]] = {name: [] for name in ('DigitalSourceType', *FIELDS)}
    wrong: list[tuple[str, str]] = []
    creator = False
    for rdf in rdf_nodes:
        for desc in rdf.findall('{%s}Description' % RDF):
            def collect(ns: str, name: str, occurrence: Occurrence) -> None:
                if name not in values:
                    return
                if ns == EXT:
                    values[name].append(occurrence)
                elif ns.lower().rstrip('/') in ('http://iptc.org/std/iptc4xmpext/2008-02-29', 'https://iptc.org/std/iptc4xmpext/2008-02-29'):
                    wrong.append((name, ns))
            for key, value in sorted(desc.attrib.items(), key=lambda item: (split_name(item[0])[1], split_name(item[0])[0])):
                ns, name = split_name(key)
                collect(ns, name, Occurrence(value, True))
            for child in desc:
                ns, name = split_name(child.tag)
                collect(ns, name, Occurrence(child.text or '', is_simple_element(child)))
                if (ns, name) == (DC, 'creator') and any((li.text or '').strip() for li in child.iter('{%s}li' % RDF)):
                    creator = True
    findings: list[Finding] = []
    def add(check: str, severity: str, message: str, found: Optional[str], expected: str) -> None:
        findings.append({'file': file, 'check_id': check, 'severity': severity, 'message': f'{message} (found {found!r}; expected {expected})', 'found': found, 'expected': expected})
    for name, ns in wrong:
        add('namespace', 'error', name + ' wrong namespace address', ns, EXT)
    dst = values['DigitalSourceType']
    if not dst and not any(name == 'DigitalSourceType' for name, _ in wrong):
        add('namespace', 'info', 'no Digital Source Type (the field is optional)', 'absent', 'zero or one DigitalSourceType')
    if len(dst) > 1:
        add('dst-value', 'error', 'DigitalSourceType cardinality is 0..1', str(len(dst)), 'zero or one value')
    def exact(value: str) -> None:
        if value in C2PA_ONLY:
            add('dst-value', 'warning', 'C2PA-specific value, not in the IPTC vocabulary', value, 'an IPTC URI under ' + BASE)
        elif value.startswith(BASE) and value[len(BASE):] in RETIRED:
            term = value[len(BASE):]
            replacement = RETIRED[term]
            expected = BASE + {'minorHumanEdits': 'humanEdits', 'digitalArt': 'digitalCreation'}.get(term, 'trainedAlgorithmicMedia or ' + BASE + 'algorithmicMedia')
            add('dst-value', 'error', 'retired: ' + replacement, value, expected)
    for occ in dst:
        raw = occ.value
        if not occ.simple:
            add('dst-value', 'warning', 'not a simple URI value; not checked', raw, 'a simple URI value')
            continue
        val = raw.strip()
        if val in C2PA_ONLY or val in {BASE + t for t in (*ACTIVE, *RETIRED)}:
            if val != raw:
                add('dst-value', 'warning', 'whitespace around value', raw, val)
            exact(val)
            continue
        term_text = None
        kinds = []
        if val.lower() in TERMS:
            term_text = val
            kinds.append('bare term')
        elif val.lower().startswith('digsrctype:') and val[len('digsrctype:'):].lower() in TERMS:
            term_text = val[len('digsrctype:'):]
            kinds.append('shorthand')
        else:
            match = re.fullmatch(r'(https?)://cv\.iptc\.org/newscodes/digitalsourcetype/([^/]+)(/?)', val, re.IGNORECASE)
            if match and match.group(2).lower() in TERMS:
                term_text = match.group(2)
                if match.group(1).lower() == 'https':
                    kinds.append('https scheme')
                if match.group(3):
                    kinds.append('trailing slash')
                if val[:match.start(2)].lower() != val[:match.start(2)] or val[:match.start(2)][len(match.group(1)):] != BASE[len('http'):]:
                    kinds.append('wrong capitals')
        if term_text is not None:
            term = TERMS[term_text.lower()]
            if term_text != term and 'wrong capitals' not in kinds:
                kinds.append('wrong capitals')
            if not kinds:
                kinds.append('wrong capitals')
            message = ', '.join(kinds)
            if term in RETIRED:
                message += '; retired: ' + RETIRED[term]
            add('dst-value', 'error', message, raw, BASE + term)
        elif val.startswith(BASE) and len(val) > len(BASE):
            add('dst-value', 'error', 'unknown term', raw, 'an IPTC URI under ' + BASE)
        else:
            add('dst-value', 'error', 'not in the vocabulary', raw, 'an IPTC URI under ' + BASE)
    for field in FIELDS:
        occurrences = values[field]
        if len(occurrences) > 1:
            add('ai-fields', 'error', field + ' must be one plain text value', str(len(occurrences)), 'zero or one plain text value')
        for occ in occurrences:
            if not occ.simple:
                add('ai-fields', 'error', field + ' must be one plain text value', occ.value, 'a plain text value')
            elif not occ.value.strip():
                add('ai-fields', 'warning', field + ' empty AI field', occ.value, 'non-empty plain text')
    valid = None
    if len(dst) == 1 and dst[0].simple and dst[0].value.strip() in {BASE + t for t in ACTIVE}:
        valid = dst[0].value.strip()[len(BASE):]
    system = values['AISystemUsed']
    has_system = len(system) == 1 and system[0].simple and bool(system[0].value.strip())
    any_ai = any(values[f] for f in FIELDS)
    if any_ai and valid is None:
        add('ai-fields', 'warning', 'AI fields without a Digital Source Type', 'AI fields present', 'one active DigitalSourceType')
    elif any_ai and valid not in AI_TERMS:
        add('ai-fields', 'warning', 'AI fields with a non-AI source type (check)', valid, 'an AI source type')
    if valid in AI_TERMS and not has_system:
        add('ai-fields', 'info', 'AI system not recorded (optional)', 'absent or invalid', 'optional AISystemUsed')
    if values['AISystemVersionUsed'] and not has_system:
        add('ai-fields', 'warning', 'AISystemVersionUsed without AISystemUsed', 'version present', 'one non-empty AISystemUsed')
    if valid in AI_CREATOR_EMPTY and creator:
        add('ai-fields', 'info', 'IPTC recommends leaving Creator empty for AI-generated images (a recommendation, not a rule)', 'non-empty creator', 'empty creator recommended')
    return findings
