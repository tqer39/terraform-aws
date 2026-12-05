"""Exercise parsers and math rendering after security dependency overrides."""
# cspell:ignore micromark mathHtml cacache minimatch textlintrc lastverified yarnpkg APKINDEX busybox

import io
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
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

    def test_renovate_keeps_extracting_with_overridden_tar(self):
        # tar 8 は API を作り直した版で、tar ^7 を要求する依存元の一部の経路は動かない。
        # Renovate が実際に通る経路（apk datasource の extract）だけが 8 系で動くことを確かめる。
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'cache').mkdir()
            with tarfile.open(root / 'APKINDEX.tar.gz', 'w:gz') as archive:
                for name, content in (('DESCRIPTION', b'desc'), ('APKINDEX', b'P:busybox\nV:1.36.1-r0\n\n'),
                                      ('sub/other', b'x')):
                    info = tarfile.TarInfo(name)
                    info.size = len(content)
                    archive.addfile(info, io.BytesIO(content))
            # Renovate と同じ解決経路の tar を、apk datasource と同じ引数で呼ぶ。
            script = (
                "const {createRequire} = require('node:module');"
                "const {readdirSync, readFileSync} = require('node:fs');"
                "const {basename} = require('node:path');"
                "const tar = createRequire(require.resolve('renovate/package.json'))('tar');"
                "const root = process.argv[1];"
                "tar.extract({file: `${root}/APKINDEX.tar.gz`, cwd: `${root}/cache`,"
                " filter: (path) => basename(path) === 'APKINDEX'})"
                ".then(() => console.log(JSON.stringify([readdirSync(`${root}/cache`, {recursive: true}),"
                " readFileSync(`${root}/cache/APKINDEX`, 'utf8')])));")
            result = subprocess.run([shutil.which('node'), '-e', script, str(root)], cwd=REPO,
                                    capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), '[["APKINDEX"],"P:busybox\\nV:1.36.1-r0\\n\\n"]')

    def test_paths_broken_by_overridden_tar_stay_unused(self):
        # tar 8 では @yarnpkg/core の tgzUtils と node-gyp の Node ヘッダー展開が動かない。
        # このリポジトリがどちらも通らない前提が崩れたら、override を見直せるように失敗させる。
        renovate = REPO / 'node_modules/renovate/dist'
        imports = set()
        for path in renovate.rglob('*.js'):
            text = path.read_text()
            if '@yarnpkg/core' in text:
                imports.update(re.findall(r'import\s*([^;]*?)\s*from\s*"@yarnpkg/core"', text))
        self.assertEqual(imports, {'{ miscUtils, structUtils }'})
        # node-gyp は re2 の install スクリプトからしか動かないので、スクリプトを実行しない設定を保つ。
        sources = [REPO / 'mise.toml', *sorted((REPO / '.github').rglob('*.y*ml'))]
        installs = [(path, line.strip()) for path in sources for line in path.read_text().splitlines()
                    if re.search(r'\bnpm\s+(ci|install|i)\b', line)]
        self.assertTrue(installs)
        for path, line in installs:
            with self.subTest(file=str(path.relative_to(REPO))):
                self.assertIn('--ignore-scripts', line)


if __name__ == '__main__':
    unittest.main()
