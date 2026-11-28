"""Exercise parsers and math rendering after security dependency overrides."""
# cspell:ignore micromark mathHtml cacache minimatch textlintrc lastverified

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
CLI = REPO / 'node_modules/markdownlint-cli/markdownlint.js'


@unittest.skipUnless(shutil.which('node') and CLI.is_file(), 'Run npm ci first')
class DependencyToolsTest(unittest.TestCase):
    def test_markdownlint_parses_yaml_and_toml_and_keeps_reporting_errors(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for extension, content in (('yaml', 'default: true\n'),
                                       ('toml', 'default = true\n')):
                with self.subTest(config=extension):
                    config = root / f'config.{extension}'
                    config.write_text(content)
                    markdown = root / 'example.md'
                    valid = '# Example\n\n$$\nx^2 + y^2 = z^2\n$$\n'
                    # Exercise the renderer that depends on the overridden KaTeX.
                    renderer = (
                        "import {micromark} from 'micromark';"
                        "import {math, mathHtml} from 'micromark-extension-math';"
                        "import {readFileSync} from 'node:fs';"
                        "process.stdout.write(micromark(readFileSync(process.argv[1], 'utf8'),"
                        "{extensions:[math()], htmlExtensions:[mathHtml()]}));")
                    markdown.write_text(valid)
                    rendered = subprocess.run(
                        [shutil.which('node'), '--input-type=module', '-e', renderer, str(markdown)],
                        cwd=REPO, capture_output=True, text=True, timeout=30)
                    self.assertEqual(rendered.returncode, 0, rendered.stderr)
                    self.assertIn('class="katex"', rendered.stdout)
                    self.assertIn('<math', rendered.stdout)
                    for text, accepted in ((valid, True), (valid + '\n### Skipped level\n', False)):
                        markdown.write_text(text)
                        result = subprocess.run(
                            [shutil.which('node'), str(CLI), '--config', str(config), str(markdown)],
                            cwd=root, capture_output=True, text=True, timeout=30)
                        self.assertEqual(result.returncode == 0, accepted,
                                         result.stdout + result.stderr)
                        if not accepted:
                            self.assertIn('MD001', result.stderr)
                        self.assertEqual(markdown.read_text(), text)

    def test_glob_consumers_keep_matching_with_overridden_minimatch_and_glob(self):
        # 依存元は minimatch 10・glob 13 を要求するため、override した major で照合が変わらないことを確かめる。
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for folder in ('docs/sub', 'skip'):
                (root / folder).mkdir(parents=True)
                (root / folder / 'bad.md').write_text('# Example\n\n### 食べれる\n')
            (root / '.editorconfig').write_text(
                'root = true\n\n[docs/**.md]\nindent_style = tab\n\n[{a,b}.txt]\nindent_size = 7\n')
            (root / '.textlintrc.json').write_text('{"rules": {"no-dropping-the-ra": true}}')
            # 開発者のホームにある markdownlint の設定に結果が左右されないよう、規則を明示する。
            (root / 'markdownlint.json').write_text('{"default": true}')

            def run(*arguments, cwd=REPO):
                return subprocess.run([shutil.which('node'), *arguments], cwd=cwd,
                                      capture_output=True, text=True, timeout=60)

            with self.subTest(tool='markdownlint-cli'):
                result = run(str(CLI), '--config', 'markdownlint.json', '.', '--ignore', 'skip/**', cwd=root)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn('docs/sub/bad.md:3', result.stderr)
                self.assertNotIn('skip/bad.md', result.stderr)
            with self.subTest(tool='textlint'):
                result = run('node_modules/textlint/bin/textlint.js', '--config',
                             str(root / '.textlintrc.json'), str(root / 'docs/**/*.md'))
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn('no-dropping-the-ra', result.stdout)
                self.assertNotIn('skip', result.stdout)
            with self.subTest(tool='editorconfig'):
                script = (
                    "const {parse} = require('editorconfig');"
                    "Promise.all(['docs/sub/bad.md', 'a.txt', 'c.txt'].map("
                    "(file) => parse(`${process.argv[1]}/${file}`)))"
                    ".then((props) => console.log(JSON.stringify(props)));")
                result = run('-e', script, str(root))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(
                    result.stdout.strip(),
                    '[{"indent_style":"tab","indent_size":"tab"},{"indent_size":7,"tab_width":7},{}]')
            with self.subTest(tool='cacache'):
                script = (
                    "const cacache = require('cacache');"
                    "const {readdirSync} = require('node:fs');"
                    "const cache = `${process.argv[1]}/cache`;"
                    "(async () => {"
                    "await cacache.put(cache, 'key', 'data');"
                    "const {verifiedContent} = await cacache.verify(cache);"
                    "await cacache.rm.all(cache);"
                    "console.log(JSON.stringify([verifiedContent, readdirSync(cache)]));"
                    "})();")
                result = run('-e', script, str(root))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), '[1,["_lastverified"]]')


if __name__ == '__main__':
    unittest.main()
