'use strict';
const common = require('../common');
if (!common.hasCrypto)
  common.skip('missing crypto');

// With --use-openssl-ca and --tls-crl-check, a server certificate that is not
// listed in the CRL stored in SSL_CERT_DIR is still accepted.

const fixtures = require('../common/fixtures');
const { spawnSyncAndAssert } = require('../common/child_process');

spawnSyncAndAssert(process.execPath, [
  '--use-openssl-ca',
  '--tls-crl-check=leaf',
  fixtures.path('tls-crl-check-client.js'),
  'agent5',
], {
  env: {
    ...process.env,
    SSL_CERT_DIR: fixtures.path('keys', 'openssl-ca-dir-crl'),
  },
}, {
  stdout: 'ok',
  trim: true,
});
