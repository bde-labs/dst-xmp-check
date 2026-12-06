import json
import os
import pathlib
import re
import subprocess
import tempfile
import unittest
from dst_xmp_check.linter import lint_bytes, LIMIT
from dst_xmp_check.vocabulary import BASE, ACTIVE, RETIRED, C2PA_ONLY

ROOT = pathlib.Path(__file__).resolve().parent.parent
EXT = 'http://iptc.org/std/Iptc4xmpExt/2008-02-29/'
ATTRIBUTION = 'IPTC NewsCodes Digital Source Type, © IPTC, CC BY 4.0, https://cv.iptc.org/newscodes/digitalsourcetype (release 2024-10-23)'


def packet(content='', attrs='', ns=EXT):
    return (f'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns:ex="{ns}" xmlns:dc="http://purl.org/dc/elements/1.1/"><rdf:Description {attrs}>{content}</rdf:Description></rdf:RDF>').encode()


def field(name, value):
    return f'<ex:{name}>{value}</ex:{name}>'


def dst(value):
    return field('DigitalSourceType', value)


def cli(*args, data=None):
    return subprocess.run(['python3', '-B', '-m', 'dst_xmp_check', *args], input=data, capture_output=True, cwd=ROOT)


def messages(data):
    return '\n'.join(f['message'] for f in lint_bytes(data))


_SKIP_DIRS = frozenset({
    '.git',
    '.github',
    '.mypy_cache',
    '.pytest_cache',
    '.ruff_cache',
    '.venv',
    '__pycache__',
    'build',
    'dist',
})


def _iter_project_files(root):
    # Skip VCS, repository admin metadata (.github), and build/cache dirs while keeping tracked dotfiles.
    for current, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            name for name in sorted(dirnames)
            if name not in _SKIP_DIRS and not name.endswith('.egg-info')
        ]
        current_path = pathlib.Path(current)
        for name in sorted(filenames):
            path = current_path / name
            if path.is_file():
                yield path


class Tests(unittest.TestCase):
    def assert_finding(self, data, check_id, severity, message):
        matches = [f for f in lint_bytes(data) if message in f['message']]
        self.assertTrue(matches, message)
        for finding in matches:
            self.assertEqual((finding['check_id'], finding['severity']), (check_id, severity))
        return matches

    def test_vocabulary_counts_and_integrity(self):
        self.assertEqual((len(ACTIVE), len(RETIRED), len(ACTIVE | RETIRED.keys())), (17, 3, 20))
        uris = {BASE + t for t in ACTIVE | RETIRED.keys()}
        self.assertTrue(all(u.startswith(BASE) for u in uris))
        self.assertFalse(uris & C2PA_ONLY)
        for name in ('README.md', 'dst_xmp_check/vocabulary.py'):
            self.assertIn(ATTRIBUTION, (ROOT / name).read_text())
        for term in ACTIVE:
            self.assertFalse(any(f['check_id'] == 'dst-value' for f in lint_bytes(packet(dst(BASE + term)))))

    def test_valid_sample_passes_cleanly(self):
        result = cli('samples/valid.xmp')
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'', b''))

    def test_valid_serialization_forms(self):
        data = packet(attrs=f'ex:DigitalSourceType="{BASE}digitalCapture"')
        for form in (data, b'\xef\xbb\xbf' + data, b'<?xpacket begin=""?>' + data + b'<?xpacket end="w"?>'):
            self.assertEqual(lint_bytes(form), [])

    def test_declaration_like_text_in_cdata_and_comments_is_allowed(self):
        cdata_prompt = (
            dst(BASE + 'trainedAlgorithmicMedia')
            + field('AISystemUsed', 'Example Model')
            + field('AIPromptInformation', '<![CDATA[An illustration of <!DOCTYPE html> and <!ENTITY x "y">]]>')
        )
        self.assertEqual(lint_bytes(packet(cdata_prompt)), [])
        commented = (
            b'<!-- Example <!DOCTYPE html> and <!ENTITY x "y"> -->'
            + packet(dst(BASE + 'trainedAlgorithmicMedia') + field('AISystemUsed', 'Example Model'))
        )
        self.assertEqual(lint_bytes(commented), [])
        for dtd in (
            b'<!DOCTYPE x><x/>',
            b'<!DOCTYPE x [<!ENTITY a "x">]><x/>',
            b'<!DOCTYPE x SYSTEM "http://example.invalid/x.dtd"><x/>',
        ):
            with self.assertRaisesRegex(ValueError, 'DTD or entity declaration is not allowed'):
                lint_bytes(dtd)

    def test_retired_terms_all_three(self):
        expected_wording = {
            'minorHumanEdits': ('Use humanEdits instead',),
            'digitalArt': ('Use digitalCreation instead',),
            'softwareImage': ('Use more specific terms instead', 'Use trainedAlgorithmicMedia or algorithmicMedia instead'),
        }
        for term, expected in expected_wording.items():
            result = lint_bytes(packet(dst(BASE + term)))
            self.assertEqual((result[0]['check_id'], result[0]['severity']), ('dst-value', 'error'))
            for wording in expected:
                self.assertIn(wording, result[0]['message'])

    def test_near_misses_all_five_kinds(self):
        term = 'trainedAlgorithmicMedia'
        for value, kinds in ((term, ['bare term']), ('digsrctype:' + term, ['shorthand']), (BASE.replace('http:', 'https:') + term, ['https scheme']), (BASE + term + '/', ['trailing slash']), (BASE + 'TrainedAlgorithmicMedia', ['wrong capitals']), (BASE.replace('http:', 'https:') + 'TrainedAlgorithmicMedia/', ['https scheme', 'trailing slash', 'wrong capitals'])):
            result = lint_bytes(packet(dst(value)))[0]
            self.assertEqual((result['check_id'], result['severity']), ('dst-value', 'error'))
            for kind in kinds:
                self.assertIn(kind, result['message'])
            self.assertEqual(result['expected'], BASE + term)

    def test_whitespace_around_exact_value(self):
        result = cli('-', data=packet(dst('\n  ' + BASE + 'trainedAlgorithmicMedia\n') + field('AISystemUsed', 'model')))
        self.assertEqual(result.returncode, 0)
        self.assertEqual(len(result.stdout.splitlines()), 1)
        self.assertIn(b'dst-value warning: whitespace around value', result.stdout)

    def test_unknown_and_not_in_vocabulary(self):
        for value, expected in ((BASE + 'aiGenerated', 'unknown term'), ('urn:example:x', 'not in the vocabulary'), (BASE, 'not in the vocabulary'), ('', 'not in the vocabulary'), ('http://c2pa.org/digitalsourcetype/Empty', 'not in the vocabulary')):
            self.assert_finding(packet(dst(value)), 'dst-value', 'error', expected)

    def test_c2pa_only_values(self):
        for value in C2PA_ONLY:
            result = lint_bytes(packet(dst(value)))
            self.assertEqual((len(result), result[0]['check_id'], result[0]['severity']), (1, 'dst-value', 'warning'))
            self.assertIn('C2PA-specific value, not in the IPTC vocabulary', result[0]['message'])
            cli_result = cli('-', data=packet(dst(value)))
            self.assertEqual(cli_result.returncode, 0)
            self.assertIn(b'dst-value warning: C2PA-specific value, not in the IPTC vocabulary', cli_result.stdout)

    def test_dst_cardinality_and_non_simple_shapes(self):
        element = dst(BASE + 'digitalCapture')
        for data in (packet(element * 2), packet(element, f'ex:DigitalSourceType="{BASE}digitalCapture"')):
            self.assert_finding(data, 'dst-value', 'error', 'cardinality is 0..1')
        for element in (
            dst('<rdf:Bag/>'),
            '<ex:DigitalSourceType rdf:resource="urn:x"/>',
            '<ex:DigitalSourceType rdf:parseType="Resource"/>',
            '<ex:DigitalSourceType rdf:nodeID="n1"/>',
        ):
            self.assert_finding(packet(element), 'dst-value', 'warning', 'not a simple URI value; not checked')

    def test_ai_fields_missing_and_non_ai_source_type(self):
        ai = field('AIPromptInformation', 'test')
        self.assert_finding(packet(dst(BASE + 'digitalCapture') + ai), 'ai-fields', 'warning', 'AI fields with a non-AI source type (check)')
        self.assert_finding(packet(ai), 'namespace', 'info', 'no Digital Source Type (the field is optional)')
        self.assert_finding(packet(ai), 'ai-fields', 'warning', 'AI fields without a Digital Source Type')

    def test_ai_fields_system_version_and_optional_info(self):
        data = packet(dst(BASE + 'trainedAlgorithmicMedia') + field('AISystemVersionUsed', '3'))
        self.assert_finding(data, 'ai-fields', 'info', 'AI system not recorded (optional)')
        self.assert_finding(data, 'ai-fields', 'warning', 'AISystemVersionUsed without AISystemUsed')

    def test_ai_fields_shape_cardinality_and_empty(self):
        for element in (
            field('AISystemUsed', 'x') * 2,
            field('AISystemUsed', '<rdf:Bag/>'),
            '<ex:AISystemUsed rdf:resource="urn:x"/>',
            '<ex:AISystemUsed rdf:parseType="Resource"/>',
            '<ex:AISystemUsed rdf:parseType="Collection"/>',
            '<ex:AISystemUsed rdf:parseType="Literal"/>',
            '<ex:AISystemUsed rdf:nodeID="n1"/>',
            '<ex:AISystemUsed dc:title="x"/>',
        ):
            self.assert_finding(packet(element), 'ai-fields', 'error', 'must be one plain text value')
        cli_result = cli('-', data=packet(dst(BASE + 'trainedAlgorithmicMedia') + '<ex:AISystemUsed rdf:parseType="Resource"/>'))
        self.assertEqual(cli_result.returncode, 1)
        self.assertIn(b'ai-fields error: AISystemUsed must be one plain text value', cli_result.stdout)
        for valid_el in (
            '<ex:AISystemUsed xml:lang="en">Example Model</ex:AISystemUsed>',
            '<ex:AISystemUsed rdf:ID="id1">Example Model</ex:AISystemUsed>',
        ):
            self.assertEqual(lint_bytes(packet(dst(BASE + 'trainedAlgorithmicMedia') + valid_el)), [])
        self.assert_finding(packet(field('AISystemUsed', '  ')), 'ai-fields', 'warning', 'empty AI field')

    def test_ai_fields_dc_creator_recommendation(self):
        creator = '<dc:creator><rdf:Seq><rdf:li>Test Person</rdf:li></rdf:Seq></dc:creator>'
        for term in ('trainedAlgorithmicMedia', 'compositeSynthetic'):
            self.assertEqual(len(self.assert_finding(packet(dst(BASE + term) + creator), 'ai-fields', 'info', 'IPTC recommends leaving Creator empty for AI-generated images (a recommendation, not a rule)')), 1)
        self.assertNotIn('IPTC recommends leaving Creator empty', messages(packet(dst(BASE + 'compositeWithTrainedAlgorithmicMedia') + creator)))
        self.assertNotIn('IPTC recommends leaving Creator empty', messages(packet(dst(BASE + 'trainedAlgorithmicMedia') + creator.replace('Test Person', ' '))))

    def test_namespace_wrong_addresses_and_missing_dst(self):
        for ns in (EXT.rstrip('/'), EXT.replace('http:', 'https:'), EXT.lower()):
            data = packet(dst('x') + field('AISystemUsed', 'x'), ns=ns)
            findings = self.assert_finding(data, 'namespace', 'error', 'wrong namespace address')
            self.assertEqual(len(findings), 2)
            self.assertTrue(all(f['expected'] == EXT for f in findings))
            self.assertNotIn('no Digital Source Type', messages(data))
        self.assert_finding(packet(), 'namespace', 'info', 'no Digital Source Type (the field is optional)')

    def test_invalid_inputs_exit_2(self):
        for data in (b'not xml', b'<!DOCTYPE x [<!ENTITY a "x">]><x/>', b'<html/>', b'', b' \n', b'\xef\xbb\xbf', b'\xff', b' ' * (LIMIT + 1)):
            with self.assertRaises(ValueError):
                lint_bytes(data)
            result = cli('-', data=data)
            self.assertEqual(result.returncode, 2)
            self.assertTrue(result.stderr)
            self.assertFalse(result.stdout)
        data = packet(dst(BASE + 'digitalCapture'))
        self.assertEqual(lint_bytes(data + b' ' * (LIMIT - len(data))), [])
        result = cli('samples/missing.xmp')
        self.assertEqual(result.returncode, 2)
        self.assertTrue(result.stderr)
        self.assertFalse(result.stdout)

    def test_cli_options_json_and_multifile_precedence(self):
        for args in ((), ('--bogus',)):
            self.assertEqual(cli(*args).returncode, 2)
        result = cli('--json', 'samples/valid.xmp', 'samples/warnings.xmp', 'samples/errors.xmp')
        self.assertEqual(result.returncode, 1)
        obj = json.loads(result.stdout)
        self.assertEqual(obj['summary'], {'files': 3, 'errors': 1, 'warnings': 1, 'infos': 0})
        self.assertEqual(set(obj['files'][1]['findings'][0]), {'file', 'check_id', 'severity', 'message', 'found', 'expected'})
        for name, code in (('warnings', 0), ('errors', 1), ('missing', 2)):
            result = cli('samples/valid.xmp', 'samples/' + name + '.xmp')
            self.assertEqual(result.returncode, code)
            if code == 2:
                self.assertFalse(result.stdout)

    def test_readme_disclaimers_and_public_export_hygiene(self):
        readme = (ROOT / 'README.md').read_text(encoding='utf-8').lower()
        for text in ('synthetic', 'not legal advice', 'not an ai detector', 'does not prove how an image was made'):
            self.assertIn(text, readme)
        forbidden = ('big' + 'degenenergy', '@superficial' + 'SI', 'software' + '-factory', 'codex' + '-local', 'rusty' + '-prod-codex', 'indexer' + '-v3', '/home/' + 'factory')
        for path in _iter_project_files(ROOT):
            text = path.read_text(encoding='utf-8')
            for marker in forbidden:
                self.assertNotIn(marker, text)
            self.assertIsNone(re.search(r'(?<![\w&])#\d+', text))
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / '.git').mkdir()
            (root / '.git' / 'index').write_bytes(b'\x00\xb5\xff')
            (root / '.github').mkdir()
            (root / '.github' / 'CODEOWNERS').write_text('* @example\n', encoding='utf-8')
            (root / '.gitignore').write_text('__pycache__/\n', encoding='utf-8')
            (root / 'sample.txt').write_text('ok\n', encoding='utf-8')
            self.assertEqual(
                list(_iter_project_files(root)),
                [root / '.gitignore', root / 'sample.txt'],
            )


if __name__ == '__main__':
    unittest.main()
