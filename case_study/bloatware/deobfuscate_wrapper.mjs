import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const BASE_DIR = path.dirname(fileURLToPath(import.meta.url));
const CHAL_PATH = path.join(BASE_DIR, "chal.js");
const OUT_DIR = path.join(BASE_DIR, "out");
fs.mkdirSync(OUT_DIR, { recursive: true });

const raw = fs.readFileSync(CHAL_PATH, "utf8");

// Strip only the giant conds=[...] array body so the obfuscator.io wrapper fits in ~2 KB.
const condStart = raw.indexOf("conds=[") + "conds=[".length;
const condEnd = raw.indexOf("];return conds");
if (condStart < "conds=[".length || condEnd === -1) {
  throw new Error("Could not locate conds=[...] boundary in chal.js");
}
const wrapperRaw =
  raw.slice(0, condStart) +
  "/* 1950 MBA conditions omitted */" +
  raw.slice(condEnd);

const rawWrapperPath = path.join(OUT_DIR, "chal_wrapper_raw.js");
fs.writeFileSync(rawWrapperPath, wrapperRaw, "utf8");

// Execute only the rotated string-table helpers in an isolated VM context.
const ctx = vm.createContext({});
const strArrayEnd = wrapperRaw.indexOf("const readline=");
const decoderIdx = wrapperRaw.indexOf("function _0x1461");
const rlIdx = wrapperRaw.indexOf("rl[");
if (strArrayEnd === -1 || decoderIdx === -1 || rlIdx === -1) {
  throw new Error("Unexpected obfuscator.io wrapper layout");
}
const stringInitCode =
  wrapperRaw.slice(0, strArrayEnd) + "\n" + wrapperRaw.slice(decoderIdx, rlIdx);
vm.runInContext(stringInitCode, ctx);

// Replace _0x42ff8b(0x...) / _0x49fa57(0x...) / _0x12d5eb(0x...) / _0x1461(0x...) lookup calls
// and restore bracketed property accesses ['prop'] into readable dot notation where valid.
let decoded = wrapperRaw.replace(
  /\b(?:_0x42ff8b|_0x49fa57|_0x12d5eb|_0x1461)\((0x[0-9a-fA-F]+)\)/g,
  (_, hexArg) => JSON.stringify(ctx._0x1461(parseInt(hexArg, 16)))
);
decoded = decoded.replace(/\["([A-Za-z_$][A-Za-z0-9_$]*)"\]/g, ".$1");
decoded = decoded.replace(/;(\s*)/g, ";\n");
decoded = decoded.replace(/\{/g, "{\n  ");

const deobfPath = path.join(OUT_DIR, "chal_wrapper_deobf.js");
fs.writeFileSync(deobfPath, decoded, "utf8");

// Verify the NFE self-referential checksum directly on the unmodified original chal.js.
const origCut = raw.indexOf("rl[_0x42ff8b");
const verifyCtx = vm.createContext({
  require: () => ({ createInterface: () => ({ question: () => {}, close: () => {} }) }),
  process: { stdin: null, stdout: null },
  console,
});
vm.runInContext(
  raw.slice(0, origCut) + "\nvar probeArr = []; check_flag(probeArr);",
  verifyCtx
);

const innerStart = raw.indexOf("_0x2a129d=>{");
const innerEnd = raw.indexOf(";}(0x27847c9d)");
const outerStart = raw.indexOf("function check_flag(");
const outerEnd = raw.indexOf("(0x27847c9d)");
const xorSeed = 0x27847c9d;

const charSum = (str) => {
  let acc = 0;
  for (let i = 0; i < str.length; i++) acc += str.charCodeAt(i);
  return acc;
};

const innerSrc = raw.slice(innerStart, innerEnd);
const outerNfeSrc = raw.slice(outerStart, outerEnd);
const innerSum = charSum(innerSrc);
const outerSum = charSum(outerNfeSrc);

console.log("=== Bloatware Wrapper Deobfuscation & NFE Checksum ===");
console.log(`Node.js runtime       : ${process.version}`);
console.log(`Original chal.js size : ${raw.length.toLocaleString("en-US")} bytes`);
console.log(`Wrapper saved (raw)   : ${rawWrapperPath}`);
console.log(`Wrapper saved (deobf) : ${deobfPath}`);
console.log(`Runtime arr[1949] xor : ${verifyCtx.probeArr[0]} (empty probe index 0)`);
console.log(
  `Outer NFE check_flag  : len=${outerNfeSrc.length}, charSum=${outerSum}, ^ 0x27847c9d = ${
    outerSum ^ xorSeed
  }`
);
console.log(
  `Inner arrow function  : len=${innerSrc.length}, charSum=${innerSum}, ^ 0x27847c9d = ${
    innerSum ^ xorSeed
  }`
);

const coreStart = decoded.indexOf("let check_flag");
console.log("\n--- Decoded check_flag wrapper snippet ---");
console.log(decoded.slice(coreStart, coreStart + 650).trim());

if (verifyCtx.probeArr[0] !== 431 || (outerSum ^ xorSeed) !== 431) {
  throw new Error("Checksum verification failed: expected 431");
}
