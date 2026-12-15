// 同梱版に隠れた外部依存の破損も検出するため、css-select を直接実行する。
const assert = require('node:assert/strict');
const { createRequire } = require('node:module');
const { resolve } = require('node:path');
const local = createRequire(resolve(process.argv[2], 'package.json'));
const { selectAll } = local('css-select');
function element(name, attribs, children = []) {
  const node = { type: 'tag', name, attribs, children };
  children.forEach((child, i) => {
    child.parent = node;
    child.prev = children[i - 1] || null;
    child.next = children[i + 1] || null;
  });
  return node;
}
const table = element('table', { class: 'release-list', id: 'table' }, [
  element('tr', { id: 'row' }, [
    element('td', { id: 'version' }), element('td', { id: 'date' }),
  ]),
]);
const nodes = [table, element('a', { id: 'wheel', href: 'demo.whl' }),
  element('a', { id: 'zip', href: 'demo.zip', 'data-yanked': 'reason' })];
const root = { type: 'root', children: nodes };
nodes.forEach((node, i) => {
  node.parent = root;
  node.prev = nodes[i - 1] || null;
  node.next = nodes[i + 1] || null;
});
const expected = {
  '.release-list': ['table'], tr: ['row'], td: ['version', 'date'],
  a: ['wheel', 'zip'], '.release-list tr > td': ['version', 'date'],
  'a[data-yanked]': ['zip'], 'a:not([data-yanked])': ['wheel'],
  'td:nth-child(2)': ['date'], 'a[href$=".zip"]': ['zip'], '.missing': [],
  'table:has(tr > td)': ['table'], 'a:is([href$=".zip"], #wheel)': ['wheel', 'zip'],
  'a:not(:is([data-yanked]))': ['wheel'], 'a:link': ['wheel', 'zip'],
  '#\\77 heel': ['wheel'],
};
const actual = Object.fromEntries(Object.keys(expected).map((selector) =>
  [selector, selectAll(selector, root).map((node) => node.attribs.id)]));
assert.deepEqual(actual, expected);
assert.throws(() => selectAll('[', root));
console.log(JSON.stringify(actual));
