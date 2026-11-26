'use strict';
const common = require('../common');
if (!common.hasCrypto)
  common.skip('missing crypto');

// Without --tls-crl-check, a CRL stored in SSL_CERT_DIR is not consulted and a
// revoked server certificate is accepted. This pins the opt-in behavior.

const fixtures = require('../common/fixtures');
const { spawnSyncAndAssert } = require('../common/child_process');

spawnSyncAndAssert(process.execPath, [
  '--use-openssl-ca',
  fixtures.path('tls-crl-check-client.js'),
  'agent3',
], {
  env: {
    ...process.env,
    SSL_CERT_DIR: fixtures.path('keys', 'openssl-ca-dir-crl'),
  },
}, {
  stdout: 'ok',
  trim: true,
});
