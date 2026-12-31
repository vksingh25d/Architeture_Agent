import { describe, expect, it } from 'vitest';
import { MAX_MB, validateFile } from '../pages/SubmitArchitecturePage';

const file = (name: string, size: number) => new File([new Uint8Array(size)], name);

describe('client-side upload validation', () => {
  it('accepts supported diagram formats', () => {
    for (const n of ['a.png', 'b.JPG', 'c.pdf', 'd.svg', 'e.drawio', 'f.xml', 'g.vsdx']) expect(validateFile(file(n, 10))).toBeNull();
  });
  it('rejects unsupported extensions, empty and oversized files', () => {
    expect(validateFile(file('x.exe', 10))).toMatch(/not supported/);
    expect(validateFile(file('x.png', 0))).toMatch(/empty/);
    expect(validateFile(file('x.png', MAX_MB * 1024 * 1024 + 1))).toMatch(/larger than/);
  });
});
