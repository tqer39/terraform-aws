"""Exercise parsers and math rendering after security dependency overrides."""
# cspell:ignore micromark mathHtml cacache minimatch textlintrc lastverified yarnpkg APKINDEX busybox rimraf EXDEV pxjq hqmv rfgr cjwv execa

import io
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tarfile
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
CLI = REPO / 'node_modules/markdownlint-cli/markdownlint.js'


@unittest.skipUnless(shutil.which('node') and CLI.is_file(), 'Run npm ci first')
class DependencyToolsTest(unittest.TestCase):
    def test_css_select_keeps_selecting_with_overridden_css_what(self):
        # node-html-parser の同梱版だけでは外部 css-what の major 互換性を検証できない。
        version = json.loads((REPO / 'node_modules/css-what/package.json').read_text())['version']
        self.assertNotIn('-', version)
        self.assertGreaterEqual(tuple(map(int, version.split('.'))), (8, 1, 0))
        result = subprocess.run(
            [shutil.which('node'), str(REPO / 'tests/fixtures/css-select.cjs'), str(REPO)],
            cwd=REPO, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['a'], ['wheel', 'zip'])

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

    def test_glob_runtime_bundle_ships_fixed_minimatch(self):
        # glob の既定の入口は minimatch を同梱し、lockfile の minimatch を読まない。Dependabot も同梱版を検知しない。
        # escape() が `!` を逃がすのは minimatch 11.0.8 以降（GHSA-c859-jr93-m5j4 の修正）なので、
        # 同梱版が GHSA-cf2h-pxjq-68xw（11.0.7 で修正）と GHSA-hqmv-qgp3-jx75（11.0.8 で修正）の範囲外であることもわかる。
        script = (
            "const {createRequire} = require('node:module');"
            "console.log(JSON.stringify(process.argv.slice(1).map((name) =>"
            " createRequire(require.resolve(`${name}/package.json`))('glob').escape('!a#b'))));")
        consumers = ['textlint', 'renovate', 'cacache']
        result = subprocess.run([shutil.which('node'), '-e', script, *consumers], cwd=REPO,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), ['\\!a#b'] * len(consumers))

    def test_semver_is_fixed_release_of_ghsa_rfgr_cjwv_66j6(self):
        # GHSA-rfgr-cjwv-66j6（範囲の解析の ReDoS）は 7.8.6・6.3.2 で直った。時間の計測は CI の負荷で揺れるので、
        # lockfile と導入済みの版・integrity で確かめ、renovate から読む semver は通常の API の結果も確かめる。
        # renovate 44.223.0 は semver を 7.8.5 に固定するので、package.json の overrides で renovate 配下の
        # semver@7.8.5 を 7.8.6 にした。npm はキーと範囲が交わる依存すべてに override を当てるので、
        # renovate の子孫で ^7（7.8.5 を含む範囲）を要求する依存にも効き、renovate を上げても自動では外れない。
        # renovate を 44.226.3 以降に上げるときは、overrides の "renovate" を消して
        # npm install --package-lock-only --ignore-scripts で lockfile を作り直し、このテストと npm audit が通れば外せる。
        fixed = {7: (7, 8, 6), 6: (6, 3, 2)}
        locked = json.loads((REPO / 'package-lock.json').read_text())['packages']
        installed = json.loads((REPO / 'node_modules/.package-lock.json').read_text())['packages']
        paths = sorted(path for path in locked if path.split('node_modules/')[-1] == 'semver')
        self.assertIn('node_modules/semver', paths)
        for path in paths:
            with self.subTest(path=path):
                version = tuple(map(int, locked[path]['version'].split('.')))
                self.assertGreaterEqual(version, fixed[version[0]])
                self.assertEqual(installed[path]['version'], locked[path]['version'])
                self.assertEqual(installed[path]['integrity'], locked[path]['integrity'])
                package = json.loads((REPO / path / 'package.json').read_text())
                self.assertEqual(package['version'], locked[path]['version'])
        script = (
            "const {createRequire} = require('node:module');"
            "const {dirname, relative} = require('node:path');"
            "const prefix = 'v'.repeat(1000);"
            "console.log(JSON.stringify(process.argv.slice(1).map((chain) => {"
            "  let load = createRequire(require.resolve('renovate/package.json'));"
            "  for (const name of chain.split('>').filter(Boolean)) load = createRequire(load.resolve(name));"
            "  const semver = load('semver');"
            "  return [relative(process.cwd(), dirname(load.resolve('semver/package.json'))),"
            "          semver.validRange(`>= ${prefix}1`), semver.satisfies('1.2.3', `>= ${prefix}1`),"
            "          semver.validRange(prefix), semver.maxSatisfying(['1.2.3', '1.9.0', '2.0.0'], '^1.0.0')];"
            "})));")
        result = subprocess.run([shutil.which('node'), '-e', script, '', 'semver-stable'], cwd=REPO,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [
            ['node_modules/semver', '>=1.0.0', True, None, '1.9.0'],
            ['node_modules/semver-stable/node_modules/semver', '>=1.0.0', True, None, '1.9.0']])

    def test_mv_moves_directory_across_devices_with_overridden_rimraf(self):
        # mv 2.1.1 は rimraf ~2.4.0（glob 6 に依存）を要求する。glob を持たない rimraf 2.2.8 に override したので、
        # mv が rimraf を呼ぶ唯一の経路（別デバイスへのディレクトリ移動）が動き、
        # パス中の glob 文字を展開しないこと（mv が disableGlob で求める動作）を確かめる。
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ('s*c/sub/y', 's*c/x', 'src/keep'):
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text(name)
            script = (
                "const fs = require('node:fs');"
                "const {createRequire} = require('node:module');"
                "const {join} = require('node:path');"
                "const renovate = createRequire(require.resolve('renovate/package.json'));"
                "const mv = createRequire(renovate.resolve('bunyan'))('mv');"
                "const root = process.argv[1];"
                # rename の EXDEV で、mv はコピーしてから rimraf で移動元を消す経路に入る。
                "fs.rename = (from, to, callback) => process.nextTick(callback,"
                " Object.assign(new Error('EXDEV'), {code: 'EXDEV'}));"
                "mv(join(root, 's*c'), join(root, 'dst'), (error) => {"
                "  if (error) throw error;"
                "  console.log(JSON.stringify(fs.readdirSync(root, {recursive: true}).sort()));"
                "});")
            result = subprocess.run([shutil.which('node'), '-e', script, str(root)], cwd=REPO,
                                    capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), '["dst","dst/sub","dst/sub/y","dst/x","src","src/keep"]')

    def test_renovate_apk_datasource_extracts_with_overridden_tar(self):
        # tar 8 は API を作り直した版で、tar ^7 を要求する依存元の一部の経路は動かない。
        # Renovate が tar を直接使う唯一の箇所（apk datasource）を、配布物の本体ごとローカル配信で動かす。
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            index = (b'P:busybox\nV:1.36.1-r0\nU:https://busybox.net/\nt:1700000000\n\n'
                     b'P:other\nV:2.0.0-r1\n\n')
            with tarfile.open(root / 'APKINDEX.tar.gz', 'w:gz') as archive:
                for name, content in (('DESCRIPTION', b'desc'), ('APKINDEX', index),
                                      ('sub/APKINDEX.sig', b'x')):
                    info = tarfile.TarInfo(name)
                    info.size = len(content)
                    archive.addfile(info, io.BytesIO(content))
            script = (
                "const {createServer} = require('node:http');"
                "const {readFileSync} = require('node:fs');"
                "const {dirname, join} = require('node:path');"
                "const {pathToFileURL} = require('node:url');"
                "const root = process.argv[1];"
                "const dist = join(dirname(require.resolve('renovate/package.json')), 'dist');"
                "const load = (path) => import(pathToFileURL(join(dist, path)).href);"
                "const requests = [];"
                "const server = createServer((request, response) => {"
                "  requests.push(request.url);"
                "  if (request.url !== '/alpine/v3.19/main/x86_64/APKINDEX.tar.gz') {"
                "    response.statusCode = 404; response.end(); return; }"
                "  response.end(readFileSync(join(root, 'APKINDEX.tar.gz')));"
                "});"
                "server.listen(0, '127.0.0.1', async () => {"
                "  try {"
                "    const {GlobalConfig} = await load('config/global.js');"
                "    GlobalConfig.set({cacheDir: join(root, 'cache')});"
                "    const {ApkDatasource} = await load('modules/datasource/apk/index.js');"
                "    const registryUrl = `http://127.0.0.1:${server.address().port}/alpine"
                "?branch=v3.19&components=main&arch=x86_64`;"
                "    const result = await new ApkDatasource().getReleases({packageName: 'busybox', registryUrl});"
                "    console.log(JSON.stringify([requests, result?.releases, result?.homepage]));"
                "  } finally { server.close(); }"
                "});")
            result = subprocess.run([shutil.which('node'), '-e', script, str(root)], cwd=REPO,
                                    capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(
                result.stdout.strip(),
                '[["/alpine/v3.19/main/x86_64/APKINDEX.tar.gz"],'
                '[{"version":"1.36.1-r0","releaseTimestamp":"2023-11-14T22:13:20.000Z"}],'
                '"https://busybox.net/"]')

    def test_paths_broken_by_overridden_tar_are_not_reached_today(self):
        # tar 8 では @yarnpkg/core の tgzUtils と node-gyp の Node ヘッダー展開が動かない。
        # いまの依存と手順がどちらにも届かないことを、下の 3 点に限って確かめる。
        # 検出できない崩れ方: 実行時に組み立てた名前での読み込み、@yarnpkg/core の内部からの tgzUtils の利用、
        # ここで見ていないファイルや手作業での install スクリプトの実行。将来の依存の変更で、
        # 壊れる経路に届くようになる可能性は否定できない。
        with self.subTest(check='tar を要求する依存元'):
            # 依存元が増えたら、その使い方が tar 8 で動くかを確かめ直す。
            packages = json.loads((REPO / 'package-lock.json').read_text())['packages']

            def dependents(name):
                return {path for path, package in packages.items()
                        if name in {**package.get('dependencies', {}),
                                    **package.get('optionalDependencies', {}),
                                    **package.get('peerDependencies', {})}}

            self.assertEqual(dependents('tar'), {'node_modules/renovate', 'node_modules/@yarnpkg/core',
                                                 'node_modules/node-gyp'})
            self.assertEqual(dependents('@yarnpkg/core'), {'node_modules/renovate'})
            self.assertEqual(dependents('node-gyp'), {'node_modules/re2'})
        with self.subTest(check='Renovate からの @yarnpkg/core の読み込み'):
            # 静的 import・動的 import・require のどれでも、名前を文字列で書いた読み込みを拾う。
            specifier = re.compile(r'''(["'`])@yarnpkg/core(?:/[^"'`]*)?\1''')
            allowed = 'import { miscUtils, structUtils } from "@yarnpkg/core";'
            dist = REPO / 'node_modules/renovate/dist'
            found = {}
            for path in dist.rglob('*.js'):
                text = path.read_text()
                self.assertNotIn('tgzUtils', text, path)
                count = len(specifier.findall(text))
                if count:
                    found[str(path.relative_to(dist))] = (count, text.count(allowed))
            self.assertEqual(found, {'modules/manager/npm/extract/yarn.js': (1, 1)})
        with self.subTest(check='install スクリプトを実行しない設定'):
            # node-gyp は re2 の install スクリプトからしか動かない。オプションの文字列ではなく、
            # npm 自身が解釈した ignore-scripts の値を確かめる（--ignore-scripts=false などを通さない）。
            sources = [path for path in (REPO / 'mise.toml', REPO / 'lefthook.yml',
                                         *sorted((REPO / 'scripts').iterdir()),
                                         *sorted((REPO / '.github').rglob('*.y*ml'))) if path.is_file()]
            command = re.compile(r'''\bnpm\s+(?:ci|install|i|rebuild)\b([^"'\n;&|]*)''')
            arguments = set()
            for path in sources:
                text = path.read_text(errors='ignore')
                self.assertNotRegex(text, r'(?i)npm_config_ignore_scripts', path)
                arguments.update(match.strip() for match in command.findall(text))
            self.assertTrue(arguments)
            for argument in sorted(arguments):
                with self.subTest(arguments=argument):
                    result = subprocess.run(
                        [shutil.which('npm'), 'config', 'get', 'ignore-scripts', *shlex.split(argument)],
                        cwd=REPO, capture_output=True, text=True, timeout=60)
                    self.assertEqual(result.stdout.strip(), 'true', result.stderr)

if __name__ == '__main__':
    unittest.main()
