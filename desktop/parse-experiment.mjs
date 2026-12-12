import {readFileSync} from 'node:fs';
import {isAlias, isMap, isScalar, isSeq, parseDocument} from 'yaml';

// The controller supplies bounded UTF-8 on stdin. Never echo parser diagnostics or input.
try {
  const doc = parseDocument(readFileSync(0, 'utf8'), {strict: true, uniqueKeys: true, prettyErrors: false});
  if (doc.errors.length || doc.warnings.length || !isMap(doc.contents)) throw new Error();
  let count = 0;
  function check(node, depth = 0) {
    if (!node || node.tag || node.anchor || isAlias(node) || depth > 8 || ++count > 256) throw new Error();
    if (isMap(node)) {
      for (const {key, value} of node.items) {
        if (!isScalar(key) || typeof key.value !== 'string' || !/^[a-z][a-z_]*$/.test(key.value)) throw new Error();
        check(key, depth + 1);
        check(value, depth + 1);
      }
    } else if (isSeq(node)) {
      for (const item of node.items) check(item, depth + 1);
    } else if (!isScalar(node) || (typeof node.value === 'number' && !Number.isSafeInteger(node.value))) {
      throw new Error();
    }
  }
  check(doc.contents);
  process.stdout.write(JSON.stringify(doc.toJS({maxAliasCount: 0})));
} catch {
  process.exitCode = 1;
}
