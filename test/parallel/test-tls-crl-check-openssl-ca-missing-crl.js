'use strict';
const common = require('../common');
if (!common.hasCrypto)
  common.skip('missing crypto');

// --tls-crl-check fails closed: when SSL_CERT_DIR has the issuer but no CRL
// for it, verification fails instead of silently skipping the check.

const fixtures = require('../common/fixtures');
const { spawnSyncAndExit } = require('../common/child_process');

spawnSyncAndExit(process.execPath, [
  '--use-openssl-ca',
  '--tls-crl-check=leaf',
  fixtures.path('tls-crl-check-client.js'),
  'agent5',
], {
  env: {
    ...process.env,
    SSL_CERT_DIR: fixtures.path('keys', 'openssl-ca-dir-no-crl'),
  },
}, {
  status: 1,
  signal: null,
  stdout: 'UNABLE_TO_GET_CRL',
  trim: true,
});
