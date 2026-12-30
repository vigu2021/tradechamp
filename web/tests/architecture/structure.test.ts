// @vitest-environment node
import { readdirSync, readFileSync, statSync } from "node:fs";
import { posix } from "node:path";
import { describe, expect, it } from "vitest";

const WEB_FOLDER = posix.join(import.meta.dirname, "../..");
const THIS_FILE = "tests/architecture/structure.test.ts";
const NOT_OUR_CODE =
  /^(?:node_modules|\.next|lib\/api\/generated|playwright-report|test-results|next-env\.d\.ts)(?:\/|$)/;
const TEST_CODE = /^(?:tests|e2e)\//;

const IMPORTED_PATH =
  /\b(?:from|import|require)\s*\(?\s*(?:\/\*.*?\*\/\s*)?["'`]([^"'`]+)["'`]/g;
const LINE_THAT_IS_A_COMMENT = /^\s*(?:\/\/|\/?\*).*$/gm;
const FETCH_ON_THE_GLOBAL_OBJECT =
  /\b(?:window|globalThis|global|self)\s*(?:\??\.\s*fetch\b|(?:\?\.)?\[\s*["'`]fetch)|\bfetch\b[^{}]*\}\s*=\s*(?:window|globalThis|global|self)\b/;
const PROTECTED_PAGE = /^app\/\(protected\)\/(?:.*\/)?page\.[jt]sx?$/;
const CHECKS_LOGIN_FIRST =
  /export default async function \w*\([^)]*\)\s*\{\s*(?:const \w+ = )?await requireUser\(\);/;
const SWITCHED_OFF_CHECK =
  /biome-ignore|@ts-(?:ignore|expect-error|nocheck)|eslint-disable/;

const SKIPPED_TEST =
  /\b(?:it|test|describe|suite)(?:\.\w+)*\.(?:skip|skipIf|runIf|todo|fails|fail|fixme)\b|\b(?:xit|xtest|xdescribe)\b/;

const everyFile = readdirSync(WEB_FOLDER)
  .filter((name) => !NOT_OUR_CODE.test(name))
  .flatMap(filesAt)
  .filter((path) => /\.[mc]?[jt]sx?$/.test(path) && path !== THIS_FILE)
  .filter((path) => !NOT_OUR_CODE.test(path));
const sourceFiles = everyFile.filter((path) => !TEST_CODE.test(path));

/** The structure rules in `web/CLAUDE.md`. Files are found by searching, so a new feature is covered by itself. */
describe("the code follows the structure rules", () => {
  it.each(sourceFiles)("%s", (path) => {
    expect(brokenRules(path, read(path))).toEqual([]);
  });

  it("has a loading.tsx beside each protected page, or the dev server warns that the page may load slowly", () => {
    expect(
      everyFile.filter(
        (path) =>
          PROTECTED_PAGE.test(path) &&
          !everyFile.includes(posix.join(posix.dirname(path), "loading.tsx")),
      ),
    ).toEqual([]);
  });

  it("switches no check off", () => {
    expect(
      everyFile.filter((path) => SWITCHED_OFF_CHECK.test(read(path))),
    ).toEqual([]);
  });

  it("skips no test", () => {
    expect(everyFile.filter((path) => SKIPPED_TEST.test(read(path)))).toEqual(
      [],
    );
  });

  it("names every unit test tests/**/*.test.ts, the only ones Vitest runs", () => {
    expect(
      everyFile.filter(
        (path) =>
          /\.(?:test|spec)\.\w+$/.test(path) &&
          !/^(?:tests\/.*\.test\.tsx?|e2e\/.*)$/.test(path),
      ),
    ).toEqual([]);
  });
});

describe("each rule catches a break", () => {
  it.each([
    'it.skip("logs in", () => {});',
    'it.todo("logs in");',
    'describe.skip("login", () => {});',
    'it.concurrent.skip("logs in", () => {});',
    'test.fixme("logs in", () => {});',
  ])("a skipped test: %s", (source) => {
    expect(SKIPPED_TEST.test(source)).toBe(true);
  });

  it.each([
    ["features/signals/api.ts", 'import { logIn } from "@/features/auth/api";'],
    ["features/signals/api.ts", 'import { logIn } from "../auth/api";'],
    ["features/signals/api.ts", 'import type { User } from "../auth/types";'],
    ["features/signals/api.ts", 'import "@/features/auth/api";'],
    ["features/signals/api.ts", 'export { logIn } from "@/features/auth/api";'],
    ["features/signals/api.ts", 'const auth = import("@/features/auth/api");'],
    [
      "features/signals/api.ts",
      'import {\n  logIn,\n  logOut,\n} from "@/features/auth/api";',
    ],
    [
      "features/signals/components/list.tsx",
      'import { logIn } from "../../auth/api";',
    ],
    ["components/card.tsx", 'import { logIn } from "@/features/auth/api";'],
    ["lib/money.ts", 'import { logIn } from "../features/auth/api";'],
    [
      "features/signals/api.ts",
      'import { requestJson } from "@/lib/api/request";',
    ],
    ["features/signals/api.ts", 'window.fetch("/api/signals");'],
    ["features/signals/api.ts", 'globalThis["fetch"]("/api/signals");'],
    ["features/signals/api.ts", "const { fetch } = window;"],
    ["features/signals/api.ts", 'global.fetch("/api/signals");'],
    ["features/signals/api.ts", 'const auth = require("@/features/auth/api");'],
    [
      "features/signals/api.ts",
      'import(/* webpackPrefetch: true */ "@/features/auth/api");',
    ],
    ["features/signals/api.ts", 'import { Providers } from "@/app/providers";'],
    ["utils/money.ts", 'import { logIn } from "@/features/auth/api";'],
    [
      "app/(protected)/signals/page.tsx",
      "export default function SignalsPage() {\n  return <SignalList />;\n}",
    ],
    [
      "app/(protected)/signals/page.tsx",
      "export default async function SignalsPage() {\n  // await requireUser();\n  return <SignalList />;\n}",
    ],
    [
      "app/(protected)/signals/page.tsx",
      "export default async function SignalsPage() {\n  requireUser();\n  return <SignalList />;\n}",
    ],
    [
      "app/(protected)/signals/page.tsx",
      "export default async function SignalsPage() {\n  const signals = await listSignals();\n  await requireUser();\n  return <SignalList signals={signals} />;\n}",
    ],
    [
      "app/(protected)/signals/page.tsx",
      "export default function SignalsPage() {\n  return <Signals />;\n}\n\nasync function Signals() {\n  await requireUser();\n}",
    ],
  ])("%s: %s", (path, source) => {
    expect(brokenRules(path, source)).toHaveLength(1);
  });
});

it.each([
  [
    "features/signals/hooks.ts",
    'import { list } from "@/features/signals/api";',
  ],
  ["features/signals/hooks.ts", 'import { list } from "./api";'],
  [
    "features/signals/api.ts",
    'import { apiFetch } from "@/lib/api/browser-fetch";',
  ],
  [
    "app/page.tsx",
    'import { LoginForm } from "@/features/auth/components/login-form";',
  ],
  [
    "lib/api/browser-fetch.ts",
    'import { requestJson } from "@/lib/api/request";',
  ],
  ["proxy.ts", 'import { isLoggedIn } from "@/features/auth/session";'],
  ["features/signals/api.ts", 'import { newId } from "@/lib/api/request-id";'],
  ["features/signals/api.ts", "// Unlike window.fetch, this one times out."],
  [
    "app/(protected)/signals/page.tsx",
    "export default async function SignalsPage() {\n  await requireUser();\n  return <SignalList />;\n}",
  ],
  [
    "app/(protected)/signals/[id]/page.tsx",
    'export default async function SignalPage({ params }: PageProps<"/signals/[id]">) {\n  const user = await requireUser();\n  return <Signal user={user} />;\n}',
  ],
  [
    "app/(public)/prices/page.tsx",
    "export default function PricesPage() {\n  return <Prices />;\n}",
  ],
])("allows %s: %s", (path, source) => {
  expect(brokenRules(path, source)).toEqual([]);
});

function brokenRules(path: string, sourceWithComments: string): string[] {
  const source = sourceWithComments.replace(LINE_THAT_IS_A_COMMENT, "");
  const importProblems = importedFiles(path, source)
    .filter((imported) => !mayImport(path, imported))
    .map((imported) => `may not import ${imported}`);
  const fetchProblems = FETCH_ON_THE_GLOBAL_OBJECT.test(source)
    ? ["calls fetch directly"]
    : [];
  const loginProblems =
    PROTECTED_PAGE.test(path) && !CHECKS_LOGIN_FIRST.test(source)
      ? ["must start with `await requireUser()`"]
      : [];
  return [...importProblems, ...fetchProblems, ...loginProblems];
}

function mayImport(path: string, imported: string): boolean {
  if (/^lib\/api\/request(?:\.ts)?$/.test(imported)) {
    return path.startsWith("lib/api/");
  }

  // Pages, and files at the root such as `proxy.ts`, put features together.
  const composesFeatures = path.startsWith("app/") || !path.includes("/");
  if (composesFeatures || !/^(?:app|features)\//.test(imported)) {
    return true;
  }
  return (
    path.startsWith("features/") &&
    featureOf(path) === featureOf(imported) &&
    imported.startsWith("features/")
  );
}

function featureOf(path: string): string | undefined {
  return path.split("/")[1];
}

/** The project files a file imports, from the web folder: `../auth/api` in `features/signals/` is `features/auth/api`. */
function importedFiles(path: string, source: string): string[] {
  return [...source.matchAll(IMPORTED_PATH)].map(([, imported = ""]) => {
    if (imported.startsWith("@/")) {
      return posix.normalize(imported.slice(2));
    }
    return imported.startsWith(".")
      ? posix.join(posix.dirname(path), imported)
      : imported;
  });
}

function filesAt(name: string): string[] {
  const fullPath = posix.join(WEB_FOLDER, name);
  if (!statSync(fullPath).isDirectory()) {
    return [name];
  }
  return readdirSync(fullPath, { recursive: true, encoding: "utf8" }).map(
    (path) => posix.join(name, path),
  );
}

function read(path: string): string {
  return readFileSync(posix.join(WEB_FOLDER, path), "utf8");
}
