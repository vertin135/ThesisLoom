import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { delimiter, dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));

function findPython() {
  const candidates = [];
  if (process.env.THESISLOOM_PYTHON) candidates.push(process.env.THESISLOOM_PYTHON);
  const rt = process.env.DSH_PRIMARY_RUNTIME;
  if (rt) {
    candidates.push(
      join(rt, 'dependencies', 'python', 'python.exe'),
      join(rt, 'python.exe'),
      join(rt, 'dependencies', 'python', 'bin', 'python3'),
      join(rt, 'bin', 'python3'),
    );
  }
  candidates.push('python', 'python3');
  for (const candidate of candidates) {
    if (candidate === 'python' || candidate === 'python3' || existsSync(candidate)) {
      return candidate;
    }
  }
  throw new Error('ThesisLoom: Python runtime not found');
}

const python = findPython();
const pythonRoot = join(here, 'python');
const child = spawn(python, ['-m', 'thesisloom.mcp'], {
  cwd: here,
  env: {
    ...process.env,
    ELECTRON_RUN_AS_NODE: '',
    PYTHONPATH: pythonRoot + (process.env.PYTHONPATH ? delimiter + process.env.PYTHONPATH : ''),
    PYTHONIOENCODING: 'utf-8',
  },
  stdio: ['inherit', 'inherit', 'inherit'],
});

child.on('error', (error) => {
  console.error('ThesisLoom MCP launcher failed:', error.message);
  process.exit(1);
});
child.on('exit', (code, signal) => {
  process.exit(code ?? (signal ? 1 : 0));
});
