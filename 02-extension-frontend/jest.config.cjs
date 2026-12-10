/** Jest: pruebas unitarias/DOM (CP-NF-02). Las pruebas E2E (CP-SYS-01) las ejecuta Playwright. */
module.exports = {
  testEnvironment: 'jsdom',
  roots: ['<rootDir>/tests/unit'],
  testMatch: ['**/*.test.ts', '**/*.test.tsx'],
  transform: {
    '^.+\\.tsx?$': ['ts-jest', { tsconfig: '<rootDir>/tests/tsconfig.json' }],
  },
  verbose: true,
};
