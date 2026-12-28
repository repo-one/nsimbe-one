// The frontend has no @types/node. Tests read the frozen bar from disk at run time (barFixture.ts); this is the only Node
// function they use, and the working directory of the test run.
declare module 'node:fs' {
  export function readFileSync(path: string, encoding: 'utf-8'): string
}
declare const process: { cwd(): string }
